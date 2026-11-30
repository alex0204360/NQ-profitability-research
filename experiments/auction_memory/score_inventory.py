"""Evaluate the fixed premarket inventory study and preserve its active states."""
import argparse
import json
from pathlib import Path

from .inventory import Inventory
from .premarket import load
from .run import score


def run(name,market,out):
    sessions,receipt=load(name,market)
    bars,trace=[],[]
    names=("pressure","unit","long","short","reverse","fade5")
    pulses={k:[] for k in names}
    for session in sessions:
        primary,unit=Inventory(),Inventory(volume=False)
        for b in session["pre"]:
            primary.step(b,premarket=True)
            unit.step(b,premarket=True)
        day=[dict(b,date=session["date"]) for b in session["rth"]]
        for i,b in enumerate(day):
            sig=clock=0
            if b["minute"]<=629:
                t=primary.step(b,premarket=False)
                clock=unit.step(b,premarket=False)["pulse"]
                sig=t["pulse"]
                trace.append(dict(date=b["date"],minute=b["minute"],unit=clock,**t))
            last_five=b["close"]-day[max(0,i-4)]["open"]
            fade=int(last_five<0)-int(last_five>0)
            for label,s in zip(names,(sig,clock,abs(sig),-abs(sig),-sig,fade*abs(sig))):
                pulses[label].append(s)
        bars.extend(day)
    score(bars,pulses,out,trace,signal_window=(574,629))
    (out/"source.json").write_text(json.dumps(receipt,indent=2)+"\n")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel",choices=["external","z3","z4"])
    p.add_argument("market",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    run(a.panel,a.market,a.out)
