"""Compare complete execution instructions for every externally specified side."""
import argparse
from collections import defaultdict
from itertools import groupby
import json
from math import exp
from pathlib import Path
from statistics import fmean

from .adaptive import CLOCKS,PhaseScale
from .order_execution import entry,marked_book
from .panels import load
from .run import bounds,table

ISSUES=list(CLOCKS)[::2]
POLICIES=("immediate","defer","static","deadline")


def run(bars,out):
    scale=PhaseScale()
    scenarios,book=defaultdict(dict),defaultdict(list)
    ledgers=[]
    for date_index,(date,group) in enumerate(groupby(bars,key=lambda b:b["date"])):
        day=list(group)
        for i,b in enumerate(day):
            scale.observe(b)
            if scale.days<5 or b["minute"] not in ISSUES:
                continue
            book_side=1 if (date_index+ISSUES.index(b["minute"]))%2==0 else -1
            for delay in (0,1):
                span=exp(scale.predict(delay)["phase"])
                first=i+1+delay
                base_price=day[first]["open"]
                for ticks in (2,4):
                    for policy in POLICIES:
                        key=(delay,ticks,policy)
                        daily=scenarios[key].setdefault(date,[])
                        for side in (-1,1):
                            fill=entry(day,i,side,span,delay,ticks,policy)
                            saving=2*side*(base_price-fill["price"])
                            daily.append(saving)
                            gross=2*side*(day[first+12]["open"]-fill["price"])
                            ledgers.append(dict(date=date,signal=b["minute"],side=side,
                                book_side=book_side,delay=delay,ticks=ticks,policy=policy,
                                span=span,fill=fill["minute"],reason=fill["reason"],
                                cancel_requested=fill["cancel_requested"],saving=saving,gross=gross))
                            if side==book_side:
                                book[key].append(dict(date=date,side=side,entry_minute=fill["minute"],
                                    entry_price=fill["price"],exit_minute=day[first+12]["minute"],
                                    exit_price=day[first+12]["open"],reason=fill["reason"]))
        scale.finish(day)
    out.mkdir(parents=True,exist_ok=True)
    table(out/"intents.csv.gz",ledgers)
    summary=[]
    for key,days in scenarios.items():
        delay,ticks,policy=key
        scores=[fmean(x) for x in days.values()]
        static=scenarios[delay,ticks,"static"]
        delta=[fmean(x)-fmean(static[day]) for day,x in days.items()]
        attribution=defaultdict(lambda:dict(side_cases=0,saving=0.0))
        for r in ledgers:
            if (r["delay"],r["ticks"],r["policy"])==key:
                a=attribution[r["reason"]]
                a["side_cases"]+=1
                a["saving"]+=r["saving"]
        books={}
        for fee in (3,6,9):
            result=marked_book(bars,book[key],fee)
            result.pop("days")
            books[fee]=result
        summary.append(dict(delay=delay,ticks=ticks,policy=policy,dates=len(scores),
                            side_cases=sum(len(x) for x in days.values()),mean_saving=fmean(scores),
                            ci=bounds(scores),delta_static=fmean(delta),delta_static_ci=bounds(delta),
                            execution_attribution=dict(attribution),book=books))
    (out/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel",choices=["external","discovery"])
    p.add_argument("market",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    run(load(a.panel,a.market),a.out)
