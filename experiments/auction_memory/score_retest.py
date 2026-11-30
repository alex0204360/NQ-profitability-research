import argparse
from itertools import groupby
import json
from pathlib import Path

from .engine import simulate
from .escape import Escape
from .retest import choose
from .run import table,bounds


def run(bars,out):
    brain=Escape()
    selected={k:{} for k in ("original","retest","defer")}
    for date,g in groupby(bars,key=lambda b:b["date"]):
        day=list(g)
        for i,b in enumerate(day):
            t=brain.step(b)
            if not t or t["pulse"]!=-1:
                continue
            for rule,keys in selected.items():
                decision=choose(day,i,t["center"],rule)
                if decision is not None:
                    keys[date,day[decision]["minute"]]=(b["minute"],t["center"])
        brain.scale.finish(day)
    close={(b["date"],b["minute"]):b["close"] for b in bars}
    rows,ledgers,attribution=[],[],[]
    for delay in (0,1):
        original={}
        for rule,keys in selected.items():
            pulse=[-int((b["date"],b["minute"]) in keys) for b in bars]
            plan={}
            for (date,decision),(event,center) in keys.items():
                fill=decision+1+delay
                due=event+1+delay+24
                for minute in range(fill,due):
                    if close[date,minute]>=center:
                        due=min(due,minute+1+delay)
                        break
                plan[date,decision]=due
            for fee in (3,6,9):
                r=simulate(bars,pulse,delay,fee,exit_schedule=plan,signal_window=(600,920),hold_minutes=24)
                daily=r["daily"]
                rows.append(dict(rule=rule,delay=delay,cost=fee,**r["summary"],
                    active_dates=sum(d["n"]>0 for d in daily),dates=len(daily),
                    without_best_three=r["summary"]["net"]-sum(sorted((max(0,d["pnl"]) for d in daily),reverse=True)[:3]),
                    daily_mean_ci=bounds([d["pnl"] for d in daily])))
                if fee!=9:
                    continue
                matched={}
                for t in r["trades"]:
                    date=t["date"]
                    event=keys[date,t["signal_minute"]][0]
                    matched[date,event]=t
                    ledgers.append(dict(rule=rule,delay=delay,event=event,**{k:v for k,v in t.items()
                                     if k not in ("entry_price","exit_price")}))
                if rule=="original":
                    original=matched
                    continue
                if not matched.keys()<=original.keys():
                    raise ValueError("comparison created a new original opportunity")
                skipped=[t for k,t in original.items() if k not in matched]
                # For shorts, every dollar delta decomposes into the later sale price,
                # the changed buy-back price, and the original P&L on omitted events.
                entry_delta=sum(2*(t["entry_price"]-original[k]["entry_price"]) for k,t in matched.items())
                exit_delta=sum(2*(original[k]["exit_price"]-t["exit_price"]) for k,t in matched.items())
                removed=sum(t["pnl"] for t in skipped)
                difference=r["summary"]["net"]-sum(t["pnl"] for t in original.values())
                if abs(difference-entry_delta-exit_delta+removed)>1e-8:
                    raise ValueError("unreconciled matched-entry attribution")
                attribution.append(dict(rule=rule,delay=delay,matched=len(matched),omitted=len(skipped),
                    omitted_original_net=removed,entry_price_change=entry_delta,exit_price_change=exit_delta,
                    net_change=difference))
    out.mkdir(parents=True,exist_ok=True)
    (out/"summary.json").write_text(json.dumps(rows,indent=2)+"\n")
    (out/"attribution.json").write_text(json.dumps(attribution,indent=2)+"\n")
    table(out/"trades.csv.gz",ledgers)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("panel",choices=["external","discovery","z3","z4"])
    p.add_argument("market",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    if a.panel in ("z3","z4"):
        from .premarket import load
        sessions,_=load(a.panel,a.market)
        tape=[dict(b,date=d["date"]) for d in sessions for b in d["rth"]]
    else:
        from .panels import load
        tape=load(a.panel,a.market)
    run(tape,a.out)
