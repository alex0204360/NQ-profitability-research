"""Evaluate a fixed economic risk threshold with prequential forecast memories."""
import argparse
from collections import defaultdict
from itertools import groupby
import json
from pathlib import Path
from statistics import fmean

from .adaptive import CLOCKS,HORIZON,PhaseScale
from .contract import load_contract
from .panels import load
from .run import bounds,table
from .tail import scales,TailMemory

URL=("https://www.kaggle.com/api/v1/datasets/download/brandenmorris/"
     "mnq-1m-q4-2022-q4-2025-ts-ohlcv-sym/mnq-1m%2Fmnq-q1-2023.csv?datasetVersionNumber=1")


def run(bars,out):
    phase=PhaseScale()
    memory=[TailMemory(),TailMemory()]
    rows=[]
    for date,group in groupby(bars,key=lambda b:b["date"]):
        day=list(group)
        mature=[[],[]]
        for i,b in enumerate(day):
            phase.observe(b)
            if b["minute"] not in CLOCKS or phase.days<5:
                continue
            for delay in (0,1):
                active=scales(phase.predict(delay),phase.window)
                start=i+1+delay
                path=day[start:start+HORIZON]
                entry=path[0]["open"]
                losses=(2*(entry-min(x["low"] for x in path)),2*(max(x["high"] for x in path)-entry))
                mature[delay].append((active,losses))
                for fee in (3,6,9):
                    probs=memory[delay].predict(active,fee)
                    if probs:
                        rows.append(dict(date=date,minute=b["minute"],delay=delay,cost=fee,
                                         prior_dates=len(memory[delay].dates),**probs,
                                         breaches=sum(x+fee>=75 for x in losses)))
        phase.finish(day)
        for delay in (0,1):
            memory[delay].finish(mature[delay])
    out.mkdir(parents=True,exist_ok=True)
    table(out/"probabilities.csv.gz",rows)
    summary=[]
    for delay in (0,1):
        for fee in (3,6,9):
            r=[a for a in rows if a["delay"]==delay and a["cost"]==fee]
            cols=("phase","flat","local","atr")
            errors=defaultdict(list)
            for a in r:
                k=a["breaches"]/2
                errors[a["date"]].append({c:k*(1-a[c])**2+(1-k)*a[c]**2 for c in cols})
            daily=[{c:fmean(a[c] for a in values) for c in cols} for values in errors.values()]
            delta={}
            for c in cols[1:]:
                diff=[x["phase"]-x[c] for x in daily]
                delta[c]=dict(mean=fmean(diff),ci=bounds(diff))
            summary.append(dict(delay=delay,cost=fee,dates=len(daily),issues=len(r),
                side_cases=2*len(r),breaches=sum(a["breaches"] for a in r),
                observed=fmean(a["breaches"]/2 for a in r),phase_rate=fmean(a["phase"] for a in r),
                brier={c:fmean(a[c] for a in daily) for c in cols},delta=delta))
    (out/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    return next(s for s in summary if s["delay"]==0 and s["cost"]==9)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel",choices=["discovery","external","mnqh3"])
    p.add_argument("source",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--sha256")
    a=p.parse_args()
    if a.panel=="mnqh3":
        if a.source.stat().st_size!=6655947 or not a.sha256:
            raise ValueError("expected pinned v1 quarter file and SHA256 receipt")
        tape,coverage,receipt=load_contract(a.source,"2023-01-03","2023-02-28","MNQH3",a.sha256)
        holidays={"2023-01-16","2023-02-20"}
        for day in holidays:
            coverage[day].update(admission=False,quality="excluded_cash_holiday")
        tape=[b for b in tape if b["date"] not in holidays]
        receipt.update(path=a.source.name,url=URL,returned_bars=len(tape),returned_sessions=len(tape)//390)
        a.out.mkdir(parents=True,exist_ok=True)
        (a.out/"admission.json").write_text(json.dumps(dict(receipt=receipt,coverage=coverage),indent=2)+"\n")
        if len(tape)//390<35:
            raise ValueError("insufficient complete sessions")
        s=run(tape,a.out)
        passed=(s["dates"]>=25 and min(s["breaches"],s["side_cases"]-s["breaches"])>=60
                and all(s["delta"][k]["ci"][1]<0 for k in ("flat","local")))
        (a.out/"verdict.json").write_text(json.dumps(dict(primary_passed=passed,endpoint="adverse mark only"),indent=2)+"\n")
    else:
        run(load(a.panel,a.source),a.out)
