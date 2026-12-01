"""Measure and predict the two-boundary cost of taking the worse fill schedule."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from experiments.auction_memory.engine import _sessions
from .memory import SLOTS, block_interval

RANK_WEIGHTS = 2*np.arange(24)/(24*23)
I,J = np.triu_indices(24,1)
MODELS = ('reserve','rank','pair','range','absolute','clock','constant')


def state(opens, ranges, slot):
    magnitudes = np.abs(np.diff(opens[slot-24:slot+1]))
    h = ranges[slot-23:slot+1]
    rank = np.dot(RANK_WEIGHTS,np.sort(magnitudes))
    pair = np.hypot(h[I],h[J]).mean()/2
    return (rank+pair)/2, rank, pair, h.mean()/np.sqrt(2), np.sqrt(2)*magnitudes.mean()


def reserve_target(opens):
    a = opens[SLOTS+2] - opens[SLOTS+1]
    b = opens[SLOTS+14] - opens[SLOTS+13]
    return np.abs(b-a)


def replay(frame):
    _sessions(frame.to_dict('records'))
    history, rows = [], []
    for date,day in frame.groupby('date',sort=False):
        opens = day.open.to_numpy()
        ranges = (day.high-day.low).to_numpy()
        outcomes = reserve_target(opens)
        if len(history) >= 10:
            prior = np.stack(history)
            clock = prior.mean(axis=0)
            constant = np.median(prior.mean(axis=1))
            for k,slot in enumerate(SLOTS):
                rows.append((date,570+slot,outcomes[k],*state(opens,ranges,slot),clock[k],constant))
        history.append(outcomes)
        history = history[-20:]
    return pd.DataFrame(rows,columns=['date','minute','actual',*MODELS])


def evaluate(f,directory,models=MODELS):
    directory.mkdir(parents=True,exist_ok=True)
    f.to_csv(directory/'reserves.csv.gz',index=False)
    errors = f[list(models)].sub(f.actual,axis=0)
    daily = errors.pow(2).groupby(f.date).mean()
    daily.to_csv(directory/'daily_mse.csv')
    out = {'forecasts':len(f),'dates':len(daily),'observed':f.actual.mean(),
           'mean':f[list(models)].mean().to_dict(),'mse':daily.mean().to_dict(),
           'mae':errors.abs().mean().to_dict(),
           'paired_95':{c:block_interval(daily[models[0]]-daily[c]) for c in models[1:]}}
    (directory/'reserve.json').write_text(json.dumps(out,indent=2)+'\n')
    print(out)


if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('source',type=Path)
    p.add_argument('directory',type=Path)
    args=p.parse_args()
    evaluate(replay(pd.read_csv(args.source)),args.directory)
