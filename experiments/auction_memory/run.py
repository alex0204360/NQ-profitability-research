"""Replay one named exposed panel and archive normalized activations and books."""
import argparse
import csv
import gzip
import io
import json
from pathlib import Path

import numpy as np

from .engine import simulate
from .neuron import AuctionMemory
from .panels import load


def table(path, rows):
    if not rows:
        return
    with path.open("wb") as dest, gzip.GzipFile(fileobj=dest, filename="", mode="wb", mtime=0) as gz:
        with io.TextIOWrapper(gz, encoding="utf-8", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


def bounds(values):
    daily = np.asarray(values, dtype=float)
    n = len(daily)
    rng = np.random.default_rng(1130)
    starts = rng.integers(n, size=(10000, (n+4)//5))
    indices = (starts[:, :, None] + np.arange(5)) % n
    samples = daily[indices.reshape(10000, -1)[:, :n]].mean(axis=1)
    return list(np.percentile(samples, [2.5, 97.5]))


def score(bars, pulses, out, activations, **execution):
    rows, books, days = [], [], []
    for name, signals in pulses.items():
        for delay in (0, 1):
            for fee in (3, 6, 9):
                result = simulate(bars, signals, delay, fee, **execution)
                pnls = [d["pnl"] for d in result["daily"]]
                interval = bounds(pnls)
                trades = result["trades"]
                summary = dict(rule=name, delay=delay, cost=fee, **result["summary"],
                               active_dates=sum(d["n"]>0 for d in result["daily"]),
                               dates=len(pnls), worst_date_net=min(pnls), daily_mean_ci=interval)
                rows.append(summary)
                if fee == 6:
                    for t in trades:
                        books.append(dict(rule=name, delay=delay, **{k:v for k,v in t.items()
                             if k not in ("entry_price","exit_price")}))
                    days.extend(dict(rule=name,delay=delay,**d) for d in result["daily"])
    out.mkdir(parents=True, exist_ok=True)
    (out/"summary.json").write_text(json.dumps(rows,indent=2,allow_nan=False)+"\n")
    table(out/"trades.csv.gz",books)
    table(out/"days.csv.gz",days)
    table(out/"activations.csv.gz",activations)


def run(panel, market, out):
    bars = load(panel,market)
    pulses, activations = {}, []
    for channel, volume in (("volume",True),("clock",False)):
        brain = AuctionMemory(volume)
        traces = [brain.step(b) for b in bars]
        for b, t in zip(bars,traces):
            if t["side"]:
                activations.append(dict(date=b["date"], minute=b["minute"], channel=channel,
                                        **{k:v for k,v in t.items() if k != "anchor"}))
        for response in ("escape","accept","reject"):
            name = channel+"_"+response
            pulses[name] = [t[response] for t in traces]
            if volume:
                pulses[name+"_long"] = [abs(s) for s in pulses[name]]
                pulses[name+"_short"] = [-abs(s) for s in pulses[name]]
    score(bars,pulses,out,activations)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel",choices=["external","discovery"])
    parser.add_argument("market",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    run(args.panel,args.market,args.out)
