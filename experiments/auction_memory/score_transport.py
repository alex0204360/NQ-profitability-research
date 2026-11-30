import argparse
from itertools import groupby
from pathlib import Path

from .panels import load
from .run import score
from .transport import TIMES,project,quantiles


def run(bars,out):
    pulses={k:[] for k in ("full","unit","median","reverse","long","short")}
    trace=[]
    for date,group in groupby(bars,key=lambda b:b["date"]):
        day=list(group)
        used=set()
        for i,b in enumerate(day):
            actions=dict.fromkeys(pulses,0)
            if b["minute"] in TIMES:
                blocks=[day[i-j-19:i-j+1] for j in (40,20,0)]
                for vol in (True,False):
                    qs=[quantiles(block,vol) for block in blocks]
                    for model in (("full","median") if vol else ("unit",)):
                        raw,floor,spent,value=project(*qs,b["close"],model=="median")
                        actions[model]=raw if model not in used else 0
                        if actions[model]:
                            used.add(model)
                        trace.append(dict(date=date,minute=b["minute"],rule=model,raw=raw,
                            pulse=actions[model],displacement=floor,prior=spent,score=value))
                s=actions["full"]
                actions.update(reverse=-s,long=abs(s),short=-abs(s))
            for k in pulses:
                pulses[k].append(actions[k])
    score(bars,pulses,out,trace,signal_window=(629,869),hold_minutes=45)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel",choices=["external","discovery"])
    p.add_argument("market",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    run(load(a.panel,a.market),a.out)
