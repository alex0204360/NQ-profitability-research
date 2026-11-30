"""Transfer the pretrained deterministic NQ circuit to MNQ using executable mark times."""
import argparse
from collections import deque
import csv
import gzip
import json
from pathlib import Path

from .impulse_transfer import ImpulseTransfer
from .panels import load
from .run import score


def run(bars,out):
    model=ImpulseTransfer()
    names=("v06","v08","v09")
    pulses={f"{v}_{h}":[] for v in names for h in ("legacy","cost")}
    pulses["two_positive"]=[]
    trace=[]
    prices=deque(maxlen=3)
    previous_date=None
    for b in bars:
        if b["date"]!=previous_date:
            prices.clear()
            previous_date=b["date"]
        prices.append(b["close"])
        t=model.step(b)
        for v in names:
            for h,hurdle in (("legacy",0.725),("cost",4.5)):
                pulses[f"{v}_{h}"].append(int(t is not None and t[v]>hurdle+1e-10))
        rising=len(prices)==3 and prices[0]<prices[1]<prices[2]
        pulses["two_positive"].append(int(t is not None and rising))
        if t is not None and rising:
            trace.append(t)
    score(bars,pulses,out,trace,signal_window=(586,952),hold_minutes=4)
    by_key={(b["date"],b["minute"]):b for b in bars}
    checks={}
    with gzip.open(out/"trades.csv.gz","rt") as file:
        for row in csv.DictReader(file):
            key=row["rule"]+"/"+row["delay"]
            group=checks.setdefault(key,dict(n=0,open_net_at_6=0.,fourth_close_net_at_6=0.))
            d=row["date"]
            i=int(row["exit_minute"])
            diff=by_key[d,i-1]["close"]-by_key[d,i]["open"]
            group["n"]+=1
            group["open_net_at_6"]+=float(row["pnl"])
            group["fourth_close_net_at_6"]+=float(row["pnl"])+2*diff
    (out/"exit_marks.json").write_text(json.dumps(checks,indent=2)+"\n")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel",choices=["external","discovery"])
    p.add_argument("market",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    run(load(a.panel,a.market),a.out)
