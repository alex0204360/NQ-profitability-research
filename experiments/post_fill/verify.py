"""Reparse the source files without the replay adapters or execution engine."""
import argparse
import json
import re
from pathlib import Path
import pandas as pd
from .sources import ROOT, PANELS


def opens(panel, market):
    if panel == 'transfer':
        html = (ROOT/'reservoir_lab/response_evidence/results/discovery/replay.html').read_text()
        payload = json.loads(re.search(r'<script id="replay-data" type="application/json">(.*?)</script>',html,re.S)[1])
        return {(d['date'],b[0]):b[1] for d in payload['sessions'] for b in d['bars']}
    external = panel=='development'
    df = pd.read_csv(market/('MNQ.csv' if external else panel+'.csv'))
    if not external:
        symbol = 'MNQ'+panel[-2:].upper()
        df = df[df.symbol==symbol]
    stamp = pd.to_datetime(df.datetime if external else df.timestamp,utc=True).dt.tz_convert('America/New_York')
    return dict(zip(zip(stamp.dt.strftime('%Y-%m-%d'),stamp.dt.hour*60+stamp.dt.minute),df.open))


def verify(market,out):
    ledger = pd.read_csv(out/'trades.csv')
    parent = []
    for panel in PANELS:
        price = opens(panel,market)
        for t in ledger[ledger.panel==panel].itertuples():
            entry=t.signal_minute+1+t.delay
            a,b=[price[t.date,m] for m in (entry,entry+18)]
            assert (t.entry_price,t.exit_price,t.gross,t.pnl)==(a,b,2*(b-a),2*(b-a)-9)
        archive=ROOT/f'auction_memory/results/downside-{panel}/trades.csv.gz'
        if not archive.exists():
            continue
        data=pd.read_csv(archive).query("rule=='shorts'")
        for (date,signal),group in data.groupby(['date','signal_minute']):
            a,b=group.sort_values('delay').itertuples()
            e0,e1=[price[date,t.entry_minute] for t in (a,b)]
            x0,x1=[price[date,t.exit_minute] for t in (a,b)]
            assert (2*(e0-x0),2*(e1-x1))==(a.gross,b.gross)
            parent.append(dict(panel=panel,date=date,signal=signal,base_net=a.gross-9,
                               deadline=a.exit_minute-a.entry_minute==24,
                               entry_minute_effect=2*(e1-e0),
                               exit_minute_effect=2*(x0-price[date,a.exit_minute+1]),
                               exit_retiming_effect=2*(price[date,a.exit_minute+1]-x1),
                               delayed_net=b.gross-9))
    pd.DataFrame(parent).to_csv(out/'parent_exit_audit.csv',index=False)
    print(f'Verified {len(ledger)} candidate/control fills pairs and {len(parent)} paired parent events')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('market',type=Path)
    p.add_argument('out',type=Path)
    a=p.parse_args()
    verify(a.market,a.out)
