import argparse
import json
from pathlib import Path

from .breadth import Breadth,Displacement,PEERS,TICKS
from .circulation import sign
from .cross_market import load
from .run import score


def partition(sessions,out):
    pulses={k:[] for k in ("primary","stale_minute","prior_date","own","reverse","long","short")}
    bars,trace=[],[]
    prior={}
    for day in sessions:
        units={k:Displacement(v) for k,v in TICKS.items()}
        rules=[Breadth() for _ in range(3)]
        today={}
        last_peers=prev_close=None
        for i,b in enumerate(day["MNQ"]):
            m=b["minute"]
            d={k:u.step(day[k][i]) for k,u in units.items()}
            peers=[d[k] for k in PEERS] if d["ES"] is not None else None
            today[m]=peers
            move=b["close"]-prev_close if prev_close is not None else 0
            observations=[r.step(m,d["MNQ"],move,x) for r,x in zip(rules,(peers,last_peers,prior.get(m)))]
            p,stale,placebo=[o["pulse"] if o else 0 for o in observations]
            for name,value in zip(pulses,(p,stale,placebo,sign(d["MNQ"]) if p else 0,-p,abs(p),-abs(p))):
                pulses[name].append(value)
            if observations[0] and (observations[0]["front"] or stale or placebo):
                trace.append(dict(date=day["date"],minute=m,stale=stale,placebo=placebo,**d,**observations[0]))
            bars.append(b)
            last_peers,prev_close=peers,b["close"]
        prior=today
    score(bars,pulses,out,trace)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("market",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    sessions,receipt=load(a.market)
    for name,group in (("jan_feb",[d for d in sessions if d["date"]<"2026-03-01"]),
                       ("mar_apr",[d for d in sessions if d["date"]>="2026-03-01"])):
        partition(group,a.out/name)
    (a.out/"source.json").write_text(json.dumps(receipt,indent=2)+"\n")
