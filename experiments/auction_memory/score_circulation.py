import argparse
from pathlib import Path

from .circulation import Circulation,sign
from .panels import load
from .run import score


def run(bars,out):
    brain=Circulation()
    trace=[]
    pulses={k:[] for k in ("area","recent","rotated","reverse","long","short")}
    for b in bars:
        t=brain.step(b)
        s=t["pulse"] if t else 0
        for name,value in zip(pulses,(s,t["recent"] if s else 0,
                                      sign(t["rotated"]) if s else 0,-s,abs(s),-abs(s))):
            pulses[name].append(value)
        if t:
            trace.append(dict(date=b["date"],minute=b["minute"],**t))
    score(bars,pulses,out,trace)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel",choices=["external","discovery"])
    p.add_argument("market",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    run(load(a.panel,a.market),a.out)
