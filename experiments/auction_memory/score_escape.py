import argparse
from itertools import groupby
import json
from pathlib import Path

from .engine import simulate
from .escape import Escape
from .panels import load
from .run import score,table,bounds


def run(bars,out):
    brain=Escape()
    pulses={k:[] for k in ("fixed","reverse","long","short","body")}
    centers={}
    trace=[]
    for date,g in groupby(bars,key=lambda b:b["date"]):
        day=list(g)
        for b in day:
            t=brain.step(b)
            s=t["pulse"] if t else 0
            if t:
                trace.append(dict(date=date,minute=b["minute"],**{k:v for k,v in t.items() if k!="center"}))
            if s:
                centers[date,b["minute"]]=t["center"]
            body=int(b["close"]>b["open"])-int(b["close"]<b["open"])
            for k,value in zip(pulses,(s,-s,abs(s),-abs(s),body*abs(s))):
                pulses[k].append(value)
        brain.scale.finish(day)
    kwargs=dict(signal_window=(600,916),hold_minutes=24)
    score(bars,pulses,out,trace,**kwargs)
    by_key={(b["date"],b["minute"]):b for b in bars}
    rows=[]
    ledgers=[]
    for delay in (0,1):
        fixed=simulate(bars,pulses["fixed"],delay,6,**kwargs)["trades"]
        plan={}
        for t in fixed:
            key=t["date"],t["signal_minute"]
            for m in range(t["entry_minute"],t["exit_minute"]):
                if t["side"]*(by_key[t["date"],m]["close"]-centers[key])<=0:
                    plan[key]=min(t["exit_minute"],m+1+delay)
                    break
        for fee in (3,6,9):
            result=simulate(bars,pulses["fixed"],delay,fee,exit_schedule=plan,**kwargs)
            trades=result["trades"]
            if [(t["date"],t["entry_minute"],t["side"]) for t in trades]!=[(t["date"],t["entry_minute"],t["side"]) for t in fixed]:
                raise AssertionError("unmatched original holdings")
            delta=[t["gross"]-f["gross"] for t,f in zip(trades,fixed)]
            rows.append(dict(rule="return_exit",delay=delay,cost=fee,**result["summary"],
                active_dates=sum(d["n"]>0 for d in result["daily"]),delta=sum(delta),
                early=sum(t["exit_minute"]<f["exit_minute"] for t,f in zip(trades,fixed)),
                daily_mean_ci=bounds([d["pnl"] for d in result["daily"]])))
            if fee==6:
                for t,d in zip(trades,delta):
                    ledgers.append(dict(delay=delay,**{k:v for k,v in t.items()
                        if k not in ("entry_price","exit_price")},delta=d))
    (out/"primary.json").write_text(json.dumps(rows,indent=2)+"\n")
    table(out/"primary-trades.csv.gz",ledgers)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("panel",choices=["external","discovery"])
    p.add_argument("market",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    run(load(a.panel,a.market),a.out)
