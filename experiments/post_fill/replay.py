"""Replay the registered long and control and audit modeled fills from panel bars."""
import argparse
import gzip
import json
from itertools import groupby
from pathlib import Path

import numpy as np
import pandas as pd
from experiments.auction_memory.engine import simulate
from experiments.escape_survival.study import Decision as SixClose
from .sources import PANELS, bars


class Decision(SixClose):
    def step(self, bar):
        event = super().step(bar)
        if event:
            event.update(close=bar['close'], buy=bar['close'] >= event['center'])
        return event


def prepare(tape, panel, states):
    brain = Decision()
    events = []
    for date, group in groupby(tape, key=lambda b: b['date']):
        session = list(group)
        for bar in session:
            event = brain.step(bar)
            if event:
                events.append(dict(panel=panel, **event))
        brain.escape.scale.finish(session)
        scale = brain.escape.scale
        states.append(dict(panel=panel,date=date,days=scale.days, minute=scale.minute.copy(),
                           span=[[m,d,v] for (m,d),v in sorted(scale.span.items())]))
    return events


def intervals(days):
    rng = np.random.default_rng(1130)
    samples = np.zeros((10000,2))
    for _,group in days.groupby('panel'):
        n = len(group)
        starts = rng.integers(n,size=(10000,(n+4)//5))
        idx = ((starts[:,:,None]+np.arange(5))%n).reshape(10000,-1)[:,:n]
        samples += group[['candidate','advantage']].to_numpy()[idx].sum(axis=1)
    return np.percentile(samples/len(days),[2.5,97.5],axis=0).T.tolist()


def run(market, out):
    out.mkdir(exist_ok=True,parents=True)
    tapes, signals, states, events, trades, days, stats = {}, {}, [], [], [], [], []
    for panel in PANELS:
        tape = tapes[panel] = bars(panel, market)
        ev = prepare(tape,panel,states)
        events.extend(ev)
        orders = {(e['date'],e['decision']):e for e in ev}
        for rule in ('candidate','control'):
            signals[panel,rule] = [int(bool(e) and (rule=='control' or e['buy']))
                                   for b in tape for e in [orders.get((b['date'],b['minute']))]]
    chronology = sorted(PANELS,key=lambda k:tapes[k][0]['date'])
    combined = [b for k in chronology for b in tapes[k]]
    for panel in (*PANELS,'pooled'):
        tape = combined if panel=='pooled' else tapes[panel]
        for delay in (0,1):
            for rule in ('candidate','control'):
                pulses = ([s for k in chronology for s in signals[k,rule]]
                          if panel=='pooled' else signals[panel,rule])
                res = simulate(tape,pulses,delay,9,signal_window=(600,922),hold_minutes=18)
                tag = dict(panel=panel,delay=delay,rule=rule)
                stats.append(dict(**tag,**res['summary']))
                if panel!='pooled':
                    trades.extend(dict(**tag,**t) for t in res['trades'])
                    days.extend(dict(**tag,**d) for d in res['daily'][5:])
    daily = pd.DataFrame(days)
    td = pd.DataFrame(trades)
    ed = pd.DataFrame(events)
    # Independent event-level reconstruction. Enumerate orders from decisions and
    # index the original minutes directly, without the simulator's pending book.
    indexed = {(p,b['date'],b['minute']):b for p in PANELS for b in tapes[p]}
    for (rule,delay),book in td.groupby(['rule','delay']):
        expected = ed if rule=='control' else ed[ed.buy]
        keys = ['panel','date','decision']
        audit = expected.merge(book.rename(columns={'signal_minute':'decision'}),on=keys,
                               how='outer',validate='1:1',indicator=True)
        assert audit['_merge'].eq('both').all()
        for t in audit.itertuples():
            m = t.signal + 7 + delay
            buy,sell = [indexed[t.panel,t.date,j]['open'] for j in (m,m+18)]
            assert (t.entry_minute,t.exit_minute,t.side,t.entry_price,t.exit_price,t.gross,t.pnl)==(
                m,m+18,1,buy,sell,2*(sell-buy),2*(sell-buy)-9)
    totals = td.groupby(['panel','rule','delay','date']).pnl.sum()
    assert totals.reindex(daily.set_index(totals.index.names).index,fill_value=0).tolist()==daily.pnl.tolist()
    summary = pd.DataFrame(stats)
    for i,row in summary.iterrows():
        frame = daily[daily.delay==row.delay]
        if row.panel!='pooled':
            frame = frame[frame.panel==row.panel]
        pairs = frame.pivot(index=['panel','date'],columns='rule',values='pnl').reset_index()
        pairs['advantage'] = pairs.candidate-pairs.control
        vals = pairs[row.rule]
        absolute,paired = intervals(pairs)
        top = pairs.nlargest(3,row.rule)
        fields = dict(days=len(vals),active=(frame[frame.rule==row.rule].n>0).sum(),
                      without_best_three=vals.sum()-top[row.rule].sum(),
                      top_dates=' '.join(top.date),top_net=top[row.rule].sum())
        if row.rule=='candidate':
            fields.update(skipped_savings=pairs.advantage.sum(),absolute_lo=absolute[0],
                          absolute_hi=absolute[1],paired_lo=paired[0],paired_hi=paired[1])
        for k,v in fields.items():summary.loc[i,k]=v
    for name,df in [('decisions',ed),('trades',td),('daily',daily),('score',summary)]:
        df.to_csv(out/(name+'.csv'),index=False)
    with gzip.open(out/'weights.json.gz','wt') as f:
        json.dump(states,f,separators=(',',':'))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('market',type=Path)
    parser.add_argument('out',type=Path)
    args=parser.parse_args()
    run(args.market,args.out)
