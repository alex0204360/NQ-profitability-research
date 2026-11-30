"""Score the trained-on-prior-dates readouts, separately for range and returns."""
import argparse
from collections import defaultdict
from itertools import groupby
import json
from math import exp
from pathlib import Path
from statistics import fmean, median

from .adaptive import CLOCKS, HORIZON, PayoffMemory, PhaseScale, log_span
from .engine import SIGNAL_START, SIGNAL_END
from .panels import load
from .return_memory import ReturnMemory
from .run import bounds, score, table


def range_run(bars, out):
    brain = PhaseScale()
    rows = []
    for date, group in groupby(bars,key=lambda b:b["date"]):
        day = list(group)
        for i, b in enumerate(day):
            brain.observe(b)
            if b["minute"] not in CLOCKS:
                continue
            for delay in (0,1):
                pred = brain.predict(delay)
                if pred is None:
                    continue
                start = i+1+delay
                realized = log_span(day[start:start+HORIZON])
                rows.append(dict(date=date,minute=b["minute"],delay=delay,prior_days=brain.days,
                                 **pred,realized=realized))
        brain.finish(day)
    out.mkdir(parents=True,exist_ok=True)
    table(out/"range_forecasts.csv.gz",rows)
    summaries = {}
    for delay in (0,1):
        subset = [r for r in rows if r["delay"]==delay]
        if not subset:
            raise ValueError("no post-warmup forecasts")
        errors = {k:fmean((r[k]-r["realized"])**2 for r in subset)
                  for k in ("phase","clock","local","blend")}
        contrasts = {}
        for base in ("clock","local","blend"):
            daily = defaultdict(list)
            for r in subset:
                daily[r["date"]].append((r["phase"]-r["realized"])**2-(r[base]-r["realized"])**2)
            changes = [fmean(a) for a in daily.values()]
            contrasts[base] = dict(mean=fmean(changes),ci=bounds(changes))
        summaries[delay] = dict(n=len(subset),dates=len(daily),errors=errors,delta=contrasts,
            mean_predicted_span_usd=fmean(2*exp(r["phase"]) for r in subset),
            mean_realized_span_usd=fmean(2*exp(r["realized"]) for r in subset),
            median_absolute_dollar_error=median(2*abs(exp(r["phase"])-exp(r["realized"])) for r in subset))
    (out/"range.json").write_text(json.dumps(summaries,indent=2)+"\n")
    return summaries


def direction_run(bars,out):
    memory, parent = PayoffMemory(), ReturnMemory()
    signals, activations = [], []
    for date,group in groupby(bars,key=lambda b:b["date"]):
        day = list(group)
        rewards = []
        for i,b in enumerate(day):
            t = parent.step(b)
            signal = 0
            if t["retain"] and SIGNAL_START <= b["minute"] <= SIGNAL_END:
                side = t["retain"]
                signal,pred = memory.decide(side,t["width"])
                gain = side * (day[i+1+HORIZON]["open"]-day[i+1]["open"])
                rewards.append(gain/t["width"])
                activations.append(dict(date=date, minute=b["minute"], side=side, pulse=signal,
                                        forecast=pred,total=memory.total,count=memory.count,
                                        width=t["width"],matured_gain_pts=gain))
            signals.append(signal)
        memory.finish(rewards)
    score(bars,{"adaptive_sign":signals},out,activations)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel",choices=["external","discovery"])
    p.add_argument("market",type=Path)
    p.add_argument("out",type=Path)
    args=p.parse_args()
    tape=load(args.panel,args.market)
    range_run(tape,args.out)
    direction_run(tape,args.out)
