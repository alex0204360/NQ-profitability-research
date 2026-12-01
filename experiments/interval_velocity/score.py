"""Apply fixed signals with the ancestor's session-aware MNQ simulator."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from experiments.auction_memory.engine import simulate
from .velocity import states


def score(frame, directory, generator=states):
    order = ['date','minute','open','high','low','close','volume']
    frame = frame[order].reset_index(drop=True)
    bars = frame.to_dict('records')
    activations = pd.concat([generator(day) for _, day in frame.groupby('date', sort=False)])
    grid = frame[['date','minute']].merge(activations, on=['date','minute'], how='left', validate='one_to_one')
    state = grid.state.fillna(0).astype(int)
    previous = state.groupby(grid.date).shift().fillna(0)
    pulse = state.where(state.ne(previous), 0)
    endpoint = grid.endpoint.fillna(0).astype(int)
    grid['pulse'] = pulse
    directory.mkdir(parents=True, exist_ok=True)
    grid.to_csv(directory/'activations.csv.gz', index=False)
    eligible = grid.minute.between(590,942)
    live = pulse.ne(0) & eligible
    summary = {'sessions': int(frame.date.nunique()), 'pulses': int(live.sum()),
               'positive_pulses': int((live & pulse.gt(0)).sum()),
               'endpoint_differs': int((live & pulse.ne(endpoint)).sum()),
               'feasible_fraction': float((grid.loc[eligible, 'lower'] <= grid.loc[eligible, 'upper']).mean()),
               'state_occupied_fraction': float(state[eligible].ne(0).mean()), 'runs': {}}
    trades, days = [], []
    for label, signals in {'neuron':pulse, 'endpoint':endpoint.where(pulse.ne(0), 0),
                            'inverted':-pulse}.items():
        for delay in (0, 1):
            for cost in (3, 6, 9):
                run = simulate(bars, signals.to_list(), delay, cost)
                daily = pd.DataFrame(run['daily'])
                executed = pd.DataFrame(run['trades'])
                summary['runs'][f'{label}_d{delay}_c{cost}'] = {
                    **run['summary'], 'active_dates': int(daily.n.gt(0).sum()),
                    'net_less_top3_dates': float(daily.pnl.sum() - daily.pnl.nlargest(3).sum())}
                if cost == 9:
                    trades.append(executed.assign(rule=label, delay=delay))
                    days.append(daily.assign(rule=label, delay=delay))
    pd.concat(trades, ignore_index=True).to_csv(directory/'trades_9.csv.gz', index=False)
    pd.concat(days, ignore_index=True).to_csv(directory/'days_9.csv.gz', index=False)
    (directory/'summary.json').write_text(json.dumps(summary, indent=2)+'\n')
    print(json.dumps({k:v for k,v in summary.items() if k!='runs'}))
    for label in ('neuron','endpoint','inverted'):
        print(label, [summary['runs'][f'{label}_d{d}_c9'] for d in (0,1)])


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    score(pd.read_csv(args.source), args.directory)
