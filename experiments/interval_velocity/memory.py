"""Causal cross-date path memory, with a friction sensor and signed readout."""
import argparse
from itertools import product
import json
from math import erf, pi, sqrt
from pathlib import Path

import numpy as np
import pandas as pd
from experiments.auction_memory.engine import _sessions, simulate

SLOTS = np.arange(29, 366, 12)
COSTS = (3, 6, 9)
STEPS = np.arange(1, 13)
CONTROLS = ('clock', 'diffusion', 'recent')


def encode(day):
    """Each feature is computable at the corresponding completed signal bar."""
    ranges = day.high.to_numpy() - day.low.to_numpy()
    closes = day.close.to_numpy()
    level = np.maximum(0.25, np.stack([ranges[s-23:s+1] for s in SLOTS]).mean(axis=1))
    stencil = SLOTS[:, None] + np.array([-18, -12, -6, 0])
    signature = np.diff(closes[stencil], axis=1) / (sqrt(6) * level[:, None])
    return level, signature


def paths(opens, delay):
    entry = SLOTS + 1 + delay
    return opens[entry[:, None] + STEPS] - opens[entry, None]


def recent_paths(opens, slot):
    # Both paths end at or before the current bar's open.
    entry = slot + np.array([-24, -12])
    return opens[entry[:, None] + STEPS] - opens[entry, None]


def block_interval(delta, draws=5000):
    series = np.array(delta, float)
    n = len(series)
    rng = np.random.default_rng(61201)
    start = rng.integers(n, size=(draws, (n+4)//5))
    ix = ((start[..., None] + np.arange(5)) % n).reshape(draws, -1)[:, :n]
    return np.quantile(series[ix].mean(axis=1), [0.025, 0.975]).tolist()


def mirror_votes(query, keys, scaled_terminal):
    pos = np.exp(-0.5 * ((query - keys)**2).sum(axis=-1))
    neg = np.exp(-0.5 * ((query + keys)**2).sum(axis=-1))
    return ((pos-neg)*scaled_terminal).sum(axis=1) / np.maximum((pos+neg).sum(axis=1), 1e-100)


def replay(frame, economic=True):
    _sessions(frame.to_dict('records'))
    bank = []
    rows, pulses = [], []
    for date, day in frame.groupby('date', sort=False):
        level, signature = encode(day)
        opens = day.open.to_numpy()
        labels = np.stack([paths(opens, delay) for delay in (0, 1)])
        if len(bank) >= 10:
            levels, keys, donor_paths = [np.stack(items) for items in zip(*bank)]
            for index, slot in enumerate(SLOTS):
                near = slice(max(0,index-1), min(index+2,len(SLOTS)))
                gain = (level[index]/levels[:, near])**0.75
                observed = donor_paths[:, :, near, :]
                scaled = observed * gain[:, None, :, None]
                if economic:
                    votes = mirror_votes(signature[index], keys[:, near, :], scaled[:, 0, :, -1])
                    estimate = votes.mean()
                    margin = abs(estimate) - 1.96*votes.std(ddof=1)/sqrt(len(votes))
                    side = int(np.sign(estimate)) if margin > 4.5 else 0
                    endpoint = np.sign(day.close.iloc[slot] - day.close.iloc[slot-18])
                    pulses.append((date, 570+slot, estimate, margin, side, int(endpoint)))
                recent = recent_paths(opens, slot)
                for delay, cost in product((0,1), COSTS):
                    threshold = cost/2
                    sigma = level[index]/sqrt(8/pi)
                    diffusion = np.mean([erf(threshold / (sqrt(2*k)*sigma)) for k in STEPS])
                    rows.append((date, 570+slot, delay, cost, level[index],
                                 np.mean(abs(labels[delay,index]) <= threshold),
                                 np.mean(abs(scaled[:,delay]) <= threshold),
                                 np.mean(abs(observed[:,delay]) <= threshold),
                                 diffusion, np.mean(abs(recent) <= threshold)))
        # Labels become available to the bank at session end only.
        bank.append((level, signature, labels))
        bank = bank[-20:]
    forecasts = pd.DataFrame(rows, columns=['date','minute','delay','cost','scale','actual',
                                             'sensor', *CONTROLS])
    actions = pd.DataFrame(pulses, columns=['date','minute','estimate','margin','side','endpoint'])
    return forecasts, actions


def evaluate(frame, directory, economic=True):
    forecasts, actions = replay(frame, economic=economic)
    if forecasts.empty:
        raise ValueError('at least eleven complete sessions required')
    directory.mkdir(parents=True, exist_ok=True)
    forecasts.to_csv(directory/'forecasts.csv.gz', index=False)
    report = {}
    for (delay, cost), group in forecasts.groupby(['delay','cost']):
        loss = group[['sensor',*CONTROLS]].sub(group.actual, axis=0).pow(2)
        daily = loss.groupby(group.date).mean()
        report[f'd{delay}_c{cost}'] = {
            'forecasts': len(group), 'dates': len(daily),
            'observed': group.actual.mean(), 'predicted': group.sensor.mean(),
            'mse': loss.mean().to_dict(),
            'paired_95': {c:block_interval(daily.sensor-daily[c]) for c in CONTROLS}}
    (directory/'sensor.json').write_text(json.dumps(report, indent=2)+'\n')
    print(directory, report['d0_c9'], report['d1_c9']['mse'])
    if not economic:
        return
    actions.to_csv(directory/'pulses.csv.gz', index=False)
    grid = frame[['date','minute']].merge(actions, on=['date','minute'], how='left', validate='one_to_one')
    side, endpoint = (grid[k].fillna(0).astype(int).to_numpy() for k in ('side','endpoint'))
    bars = frame.to_dict('records')
    books = {}
    trades, days = [], []
    for name, signals in [('mirror',side),('inverted',-side),('endpoint',np.where(side,endpoint,0))]:
        for delay, cost in product((0,1), COSTS):
            out = simulate(bars, signals, delay, cost)
            daily = pd.DataFrame(out['daily'])
            summary = {**out['summary'], 'active_dates':int(daily.n.gt(0).sum()),
                       'net_less_top3_dates':daily.pnl.sum()-daily.pnl.nlargest(3).sum()}
            books[f'{name}_d{delay}_c{cost}'] = summary
            if cost == 9:
                trades.append(pd.DataFrame(out['trades']).assign(rule=name,delay=delay))
                days.append(daily.assign(rule=name,delay=delay))
    pd.concat(trades, ignore_index=True).to_csv(directory/'trades_9.csv.gz', index=False)
    pd.concat(days, ignore_index=True).to_csv(directory/'days_9.csv.gz', index=False)
    (directory/'economic.json').write_text(json.dumps(books, indent=2)+'\n')
    print('Trading', [books[f'mirror_d{d}_c9'] for d in (0,1)])


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('source', type=Path)
    p.add_argument('directory', type=Path)
    p.add_argument('--sensor-only', action='store_true')
    args = p.parse_args()
    evaluate(pd.read_csv(args.source), args.directory, not args.sensor_only)
