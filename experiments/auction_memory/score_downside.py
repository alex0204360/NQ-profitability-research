"""Keep original half-day slot consumption, change only the allowed direction."""
import argparse
from itertools import groupby
import json
from pathlib import Path

from .engine import simulate
from .escape import Escape
from .panels import load
from .run import bounds,table


def run(bars,out):
    brain=Escape()
    pulses={k:[] for k in ("shorts","longs","parent","always_short")}
    centers={}
    for day,group in groupby(bars,key=lambda b:b["date"]):
        session=list(group)
        for b in session:
            t=brain.step(b)
            s=t["pulse"] if t else 0
            if s:
                centers[day,b["minute"]]=t["center"]
            for k,value in zip(pulses,(min(0,s),max(0,s),s,-abs(s))):
                pulses[k].append(value)
        brain.scale.finish(session)
    prices={(b["date"],b["minute"]):b["close"] for b in bars}
    summary,ledgers,dailies=[],[],[]
    kwargs=dict(signal_window=(600,916),hold_minutes=24)
    for rule,signals in pulses.items():
        for delay in (0,1):
            original=simulate(bars,signals,delay,6,**kwargs)["trades"]
            plan={}
            for t in original:
                key=t["date"],t["signal_minute"]
                for m in range(t["entry_minute"],t["exit_minute"]):
                    if t["side"]*(prices[t["date"],m]-centers[key])<=0:
                        plan[key]=min(t["exit_minute"],m+1+delay)
                        break
            for fee in (3,6,9):
                result=simulate(bars,signals,delay,fee,exit_schedule=plan,**kwargs)
                daily=result["daily"]
                pnls=[d["pnl"] for d in daily]
                summary.append(dict(rule=rule,delay=delay,cost=fee,**result["summary"],
                    active_dates=sum(d["n"]>0 for d in daily),dates=len(daily),
                    worst_three_dates=sum(sorted(pnls)[:3]),
                    without_best_three=sum(pnls)-sum(sorted((max(x,0) for x in pnls),reverse=True)[:3]),
                    daily_mean_ci=bounds(pnls)))
                if fee==6:
                    ledgers.extend(dict(rule=rule,delay=delay,**{k:v for k,v in t.items()
                         if k not in ("entry_price","exit_price")}) for t in result["trades"])
                    dailies.extend(dict(rule=rule,delay=delay,**d) for d in daily)
    out.mkdir(parents=True,exist_ok=True)
    table(out/"trades.csv.gz",ledgers)
    table(out/"days.csv.gz",dailies)
    (out/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel",choices=["external","discovery","z3","z4"])
    p.add_argument("market",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    if a.panel in ("z3","z4"):
        from .premarket import load as contract_sessions
        sessions,receipt=contract_sessions(a.panel,a.market)
        tape=[dict(b,date=day["date"]) for day in sessions for b in day["rth"]]
        a.out.mkdir(parents=True,exist_ok=True)
        (a.out/"source.json").write_text(json.dumps(receipt,indent=2)+"\n")
    else:
        tape=load(a.panel,a.market)
    run(tape,a.out)
