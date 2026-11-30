"""Transport of five empirical auction-price quantiles between 20-minute blocks."""
from .circulation import sign

PROBABILITIES=(0.10,0.25,0.50,0.75,0.90)
TIMES=(629,689,749,809,869)


def quantiles(block,volume):
    levels=sorted(((b["high"]+b["low"]+2*b["close"])/4,b["volume"] if volume else 1)
                  for b in block)
    total=sum(v for _,v in levels)
    if total<=0:
        return None
    out=[]
    mass=0
    for price,v in levels:
        if v<=0:
            continue
        mass+=v
        while len(out)<5 and mass>=PROBABILITIES[len(out)]*total:
            out.append(price)
    return out


def project(a,b,c,close,median_only=False):
    if a is None or b is None or c is None:
        return 0,0,0,0
    s=sign(c[2]-b[2])
    ranks=(2,) if median_only else range(5)
    floor=min(s*(c[k]-b[k]) for k in ranks)
    spent=max(0,max(s*(b[k]-a[k]) for k in ranks))
    value=floor-spent/2
    return s if value>4.5 and s*(close-c[2])>0 else 0,floor,spent,value
