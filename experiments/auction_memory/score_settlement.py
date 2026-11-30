"""Chronological simulation of settlement learning on exposed panels."""
import argparse
from itertools import groupby
from math import exp
from pathlib import Path

from .adaptive import CLOCKS, HORIZON, PhaseScale
from .panels import load
from .run import score
from .settlement import RewardField, pulse_coordinates


def run(bars,out):
    scale,field,pool = PhaseScale(),RewardField(4),RewardField(1)
    pulses = {k:[] for k in ("field","pooled","trend")}
    traces = []
    for date,group in groupby(bars,key=lambda b:b["date"]):
        day = list(group)
        lessons = []
        for i,b in enumerate(day):
            scale.observe(b)
            choice = dict.fromkeys(pulses,0)
            if b["minute"] in CLOCKS and scale.days>=5:
                width = exp(scale.predict(0)["phase"])
                orientation,a,z,votes = pulse_coordinates(day[i-11:i+1])
                choice["field"],mu,se = field.read(votes,2*width,orientation)
                choice["pooled"],_,_ = pool.read([1],2*width,orientation)
                choice["trend"] = orientation
                target = orientation*(day[i+1+HORIZON]["open"]-day[i+1]["open"])/width
                if orientation:
                    lessons.append((votes,target))
                traces.append(dict(date=date,minute=b["minute"],direction=orientation,
                                   efficiency=a,volume_shift=z,span=width,mean=mu,
                                   allowance=se,pulse=choice["field"],matured_target=target))
            for key,signal in choice.items():
                pulses[key].append(signal)
        field.finish(lessons)
        pool.finish([([1],t) for _,t in lessons])
        scale.finish(day)
    score(bars,pulses,out,traces)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel",choices=["external","discovery"])
    p.add_argument("market",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    run(load(a.panel,a.market),a.out)
