"""Replay movement-budget exits on exactly matched entries and fill schedules."""
import argparse
from itertools import groupby
import json
from math import exp
from pathlib import Path

from .adaptive import CLOCKS, PhaseScale
from .engine import simulate
from .neuron import AuctionMemory
from .panels import load
from .run import bounds, table


def schedules(bars,delay):
    scale, entry = PhaseScale(), AuctionMemory()
    pulse, state = [], {}
    index = {(b["date"],b["minute"]):i for i,b in enumerate(bars)}
    for date,g in groupby(bars,key=lambda b:b["date"]):
        day = list(g)
        issue = None
        for b in day:
            m=b["minute"]
            scale.observe(b)
            if m in CLOCKS and scale.days>=5:
                span = exp(scale.predict(delay)["phase"])
                issue=m
            side=-entry.step(b)["reject"]
            valid=side and issue is not None and m-issue<=11
            pulse.append(side if valid else 0)
            if valid:
                state[date,m]=(issue,span)
        scale.finish(day)
    original=simulate(bars,pulse,delay,6)["trades"]
    common=[0]*len(bars)
    plans={s:{} for s in ("fixed","spent","span_only","six_minutes")}
    acts=[]
    for t in original:
        key=t["date"],t["signal_minute"]
        issue,span=state[key]
        common[index[key]]=t["side"]
        first=t["entry_minute"]
        original_exit=t["exit_minute"]
        plans["six_minutes"][key]=first+6
        hi,lo=t["entry_price"],t["entry_price"]
        for minute in range(first,original_exit):
            b=bars[index[t["date"],minute]]
            hi=max(hi,b["high"])
            lo=min(lo,b["low"])
            extent=(hi-lo)/span
            displacement=abs(b["close"]-t["entry_price"])/span
            due=min(original_exit,minute+1+delay)
            if extent>=1:
                plans["span_only"].setdefault(key,due)
                if displacement<=0.25:
                    plans["spent"].setdefault(key,due)
            acts.append(dict(date=t["date"],signal=t["signal_minute"],delay=delay,
                             minute=minute,span_issue=issue,predicted_points=span,
                             observed_span_units=extent,displacement_units=displacement,
                             spent_exit=plans["spent"].get(key)))
    return common,original,plans,acts


def run(bars,out):
    metrics,ledgers,daily,activations=[],[],[],[]
    for delay in (0,1):
        pulse,base,plans,trace=schedules(bars,delay)
        activations.extend(trace)
        for name,plan in plans.items():
            for fee in (3,6,9):
                result=simulate(bars,pulse,delay,fee,exit_schedule=plan)
                trades=result["trades"]
                keys=("date","signal_minute","entry_minute","entry_price","side")
                assert len(trades)==len(base)
                assert all(all(t[k]==ref[k] for k in keys) for t,ref in zip(trades,base))
                delta=[t["gross"]-ref["gross"] for t,ref in zip(trades,base)]
                metrics.append(dict(rule=name,delay=delay,cost=fee,**result["summary"],
                    active_dates=sum(d["n"]>0 for d in result["daily"]),
                    early=sum(t["exit_minute"]<ref["exit_minute"] for t,ref in zip(trades,base)),
                    improvement=sum(x for x in delta if x>0),surrendered=sum(x for x in delta if x<0),
                    delta=sum(delta),daily_mean_ci=bounds([d["pnl"] for d in result["daily"]])))
                if fee==6:
                    ledgers.extend(dict(rule=name,delay=delay,**{k:v for k,v in t.items()
                        if k not in ("entry_price","exit_price")},delta=d) for t,d in zip(trades,delta))
                    daily.extend(dict(rule=name,delay=delay,**d) for d in result["daily"])
    out.mkdir(parents=True,exist_ok=True)
    (out/"summary.json").write_text(json.dumps(metrics,indent=2)+"\n")
    table(out/"trades.csv.gz",ledgers)
    table(out/"activations.csv.gz",activations)
    table(out/"days.csv.gz",daily)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel",choices=["external","discovery"])
    p.add_argument("market",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    run(load(a.panel,a.market),a.out)
