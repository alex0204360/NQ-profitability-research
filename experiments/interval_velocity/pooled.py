"""Friction occupancy with scale pooling and inclusive tick-cell integration."""
import argparse
import json
from math import erf, sqrt, pi
from pathlib import Path

import numpy as np
import pandas as pd
from experiments.auction_memory.engine import _sessions
from .memory import COSTS, SLOTS, STEPS, block_interval, encode, paths

MODELS = ('mixture','tick_diffusion','diffusion','clock','pool','unshrunk')


def cell_occupancy(edge, gain, abs_paths):
    low = np.maximum(0., abs_paths - 0.125)
    high = abs_paths + 0.125
    return np.clip((edge / gain - low) / (high - low), 0., 1.).mean(axis=(0,2,3))


def predict(index, level, history_levels, history_paths):
    size = level[index]
    phase = np.median(history_levels[:,index])
    effective = size**0.875 * phase**0.125
    sigmas = sqrt(2)*size / sqrt(8/pi) * np.sqrt(STEPS)
    near = slice(max(0,index-1),min(len(SLOTS),index+2))
    denom = history_levels[:,None,:,None]
    results = {}
    for cost in COSTS:
        edge = cost/2 + 0.125
        direct = np.mean([erf(cost/2/s) for s in sigmas])
        tick = np.mean([erf(edge/s) for s in sigmas])
        pool = cell_occupancy(edge, effective/denom, history_paths)
        plain = cell_occupancy(edge, size/denom, history_paths)
        clock = (history_paths[:,:,near,:] <= cost/2).mean(axis=(0,2,3))
        for d in (0,1):
            results[d,cost] = ((pool[d]+tick)/2,tick,direct,clock[d],pool[d],plain[d])
    return effective, results


def replay(frame):
    _sessions(frame.to_dict('records'))
    bank, rows = [], []
    for date, day in frame.groupby('date',sort=False):
        level, _ = encode(day)
        labels = np.abs(np.stack([paths(day.open.to_numpy(), d) for d in (0,1)]))
        if len(bank) >= 10:
            hist_levels, hist_paths = (np.stack(x) for x in zip(*bank))
            for i, slot in enumerate(SLOTS):
                effective, results = predict(i, level, hist_levels, hist_paths)
                for (delay,cost), values in results.items():
                    target = np.mean(labels[delay,i] <= cost/2)
                    rows.append((date,570+slot,delay,cost,level[i],effective,target,*values))
        bank.append((level,labels))
        bank = bank[-20:]
    return pd.DataFrame(rows, columns=['date','minute','delay','cost','scale','effective',
                                        'actual',*MODELS])


def evaluate(frame, directory):
    forecasts = replay(frame)
    if forecasts.empty:
        raise ValueError('at least eleven complete sessions required')
    directory.mkdir(parents=True, exist_ok=True)
    forecasts.to_csv(directory/'forecasts.csv.gz', index=False)
    report = {}
    for (delay,cost), group in forecasts.groupby(['delay','cost']):
        loss = group[list(MODELS)].sub(group.actual,axis=0).pow(2)
        daily = loss.groupby(group.date).mean()
        report[f'd{delay}_c{cost}'] = {
            'forecasts':len(group),'dates':len(daily),'observed':group.actual.mean(),
            'predicted':group.mixture.mean(),'mse':loss.mean().to_dict(),
            'paired_95':{c:block_interval(daily.mixture-daily[c]) for c in MODELS[1:]}}
    (directory/'sensor.json').write_text(json.dumps(report,indent=2)+'\n')
    for d in (0,1):
        print(directory, d, report[f'd{d}_c9']['mse'])


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('source',type=Path)
    p.add_argument('directory',type=Path)
    args = p.parse_args()
    evaluate(pd.read_csv(args.source),args.directory)
