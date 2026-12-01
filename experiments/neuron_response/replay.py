"""Run both decisions on each admitted date. Record signal features and fill-to-fill cash."""
import argparse
from pathlib import Path
import pandas as pd
from experiments.post_fill.sources import PANELS, bars
from .decision import Decision, response
from .attribution import attribute


def replay(tape, companion):
    brain = Decision(companion)
    held = target = 0
    trades = []
    for b in tape:
        if held != target:
            if held:
                trade.update(exit=b['minute'], exit_price=b['open'],
                             gross=2*held*(b['open']-trade['entry_price']))
                trades.append(trade)
            if target:
                trade = dict(date=b['date'], signal=b['minute']-1, origin=brain.origin,
                             side=target, entry=b['minute'], entry_price=b['open'],
                             **response(brain.session))
            held = target
        target = brain.step(b)
    assert held == target == 0
    return pd.DataFrame(trades)


def study(market, out, design):
    out.mkdir(exist_ok=True, parents=True)
    frames = []
    for panel in PANELS:
        tape = bars(panel, market)
        for name, enabled in [('original', False), ('neuron', design)]:
            ledger = replay(tape, enabled)
            if panel in ('transfer','development','z3','z4') and not enabled:
                path = Path(__file__).resolve().parents[1] / f'auction_memory/results/downside-{panel}/trades.csv.gz'
                ref = pd.read_csv(path).query("rule=='shorts' and delay==0")
                fields = ['date','side','signal_minute','entry_minute','exit_minute','gross']
                actual = ledger.rename(columns=dict(signal='signal_minute',entry='entry_minute',exit='exit_minute'))
                pd.testing.assert_frame_equal(actual[fields], ref[fields].reset_index(drop=True),check_dtype=False)
            frames.append(ledger.assign(policy=name,panel=panel))
    df = pd.concat(frames)
    df.to_csv(out/'trades.csv',index=False)
    pairs = attribute(df)
    pairs.to_csv(out/'attribution.csv', index=False)
    daily_delta = pairs.groupby('date').delta.sum()
    print(df.groupby(['panel','policy']).gross.agg(['size','sum']))
    print(pairs.groupby('type').delta.agg(['size','sum']))
    print('Delta excluding best three incremental dates:', daily_delta.sum()-daily_delta.nlargest(3).sum())


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('market',type=Path)
    p.add_argument('out',type=Path)
    p.add_argument('--design', choices=['absorption','failed_rally','extend'], default='extend')
    a = p.parse_args()
    study(a.market,a.out,a.design)
