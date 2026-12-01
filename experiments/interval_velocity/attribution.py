"""Reconcile the delay loss on common, displaced and additional decisions."""
import argparse
import json
from pathlib import Path
import numpy as np
import pandas as pd
from .memory import block_interval


def analyze(directory):
    trades = pd.read_csv(directory/'trades_9.csv.gz').query("rule == 'dense'")
    days = pd.read_csv(directory/'days_9.csv.gz').query("rule == 'dense'")
    keys = ['date','signal_minute','side']
    a,b = (trades.loc[trades.delay.eq(d)].set_index(keys) for d in (0,1))
    common = a.index.intersection(b.index)
    x,y = a.loc[common],b.loc[common]
    side = common.get_level_values('side').to_numpy()
    entry_effect = -2*side*(y.entry_price-x.entry_price)
    exit_effect = 2*side*(y.exit_price-x.exit_price)
    omitted = -a.loc[a.index.difference(common),'pnl'].sum()
    added = b.loc[b.index.difference(common),'pnl'].sum()
    difference = b.pnl.sum()-a.pnl.sum()
    assert np.array_equal((entry_effect+exit_effect).to_numpy(),(y.pnl-x.pnl).to_numpy())
    assert difference == entry_effect.sum()+exit_effect.sum()+omitted+added
    daily = days.pivot(index='date',columns='delay',values='pnl')
    return {
        'matched_signals':len(common),'only_next':len(a)-len(common),'only_delayed':len(b)-len(common),
        'net_delayed_minus_next':difference,'matched_entry_effect':entry_effect.sum(),
        'matched_exit_effect':exit_effect.sum(),'omitted_effect':omitted,'additional_effect':added,
        'mean_matched_worse_schedule_reserve':(y.pnl-x.pnl).abs().mean()/2,
        'mean_daily_net_95':{str(d):block_interval(daily[d]) for d in (0,1)},
        'mean_daily_delayed_minus_next_95':block_interval(daily[1]-daily[0]),
        'breakeven_round_trip_cost':{str(d):group.gross.mean() for d,group in trades.groupby('delay')}}


if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('directory',type=Path)
    args=p.parse_args()
    result=analyze(args.directory)
    print(json.dumps(result,indent=2))
    (args.directory/'delay_attribution.json').write_text(json.dumps(result,indent=2)+'\n')
