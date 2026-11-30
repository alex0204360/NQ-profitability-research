import argparse
from pathlib import Path

from .area_clock import AreaClock
from .panels import load
from .run import score


def run(bars,out):
    brain=AreaClock()
    trace=[]
    pulses={k:[] for k in ("persistent","immediate","recent","rotated","reverse","long","short")}
    for b in bars:
        t=brain.step(b)
        s=t["persistent"] if t else 0
        other=[t[k] for k in ("immediate","recent","rotated")] if t else [0,0,0]
        for name,value in zip(pulses,(s,*other,-s,abs(s),-abs(s))):
            pulses[name].append(value)
        if t and t["side"]:
            trace.append(dict(date=b["date"],minute=b["minute"],**t))
    score(bars,pulses,out,trace)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel",choices=["external","discovery"])
    p.add_argument("market",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    run(load(a.panel,a.market),a.out)
