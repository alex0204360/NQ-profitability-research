"""Predict separate entry and exit boundary activity from past dates only."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from .latency import MODELS, SLOTS, evaluate, replay


def project(hist, observed, slot, local_pair):
    a = hist[:, slot+1]
    b = hist[:, slot+13]
    donor = np.hypot(a[:,None],b[None,:]).mean()/2
    recent = observed[slot-23:slot+1].mean()
    usual = hist[:,slot-23:slot+1].mean()
    gain = (recent / max(0.25,usual))**0.75
    return (local_pair+donor*gain)/2, donor, gain


def phase_replay(frame):
    forecasts = replay(frame)
    by_date = {k:g for k,g in forecasts.groupby('date',sort=False)}
    history, rows = [], []
    for date, day in frame.groupby('date',sort=False):
        ranges = (day.high-day.low).to_numpy()
        if len(history) >= 10:
            hist = np.stack(history)
            for slot,record in zip(SLOTS,by_date[date].itertuples(index=False),strict=True):
                rows.append(project(hist,ranges,slot,record.pair))
        history.append(ranges)
        history = history[-20:]
    forecasts[['phase','donor','gain']] = np.asarray(rows)
    forecasts['blend'] = (forecasts.range+forecasts.clock)/2
    return forecasts


if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('source',type=Path)
    p.add_argument('directory',type=Path)
    args=p.parse_args()
    evaluate(phase_replay(pd.read_csv(args.source)),args.directory,('phase','blend',*MODELS))
