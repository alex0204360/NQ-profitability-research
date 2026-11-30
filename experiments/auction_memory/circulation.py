"""Normalized antisymmetric second-order signature of volume and bar returns."""
from collections import deque
from statistics import fmean

from .adaptive import CLOCKS


def area(price,volume):
    def normalize(values):
        center=fmean(values)
        residual=[x-center for x in values]
        norm=sum(abs(x) for x in residual)
        return [x/norm for x in residual] if norm else [0.0]*len(values)
    u=r=a=0.0
    for dv,dr in zip(normalize(volume),normalize(price)):
        a+=u*dr-r*dv
        u+=dv
        r+=dr
    return a


def sign(x):
    return int(x>0)-int(x<0)


class Circulation:
    def __init__(self):
        self.window=deque(maxlen=24)
        self.used=set()
        self.last=None

    def step(self,b):
        minute=b["minute"]
        if self.last!=(b["date"],minute-1):
            self.window.clear()
            self.used.clear()
        self.last=(b["date"],minute)
        self.window.append(b)
        if len(self.window)<24 or minute not in CLOCKS:
            return None
        p=[i["close"]-i["open"] for i in self.window]
        v=[i["volume"] for i in self.window]
        short,long=area(p[-12:],v[-12:]),area(p,v)
        rotated=area(p,v[12:]+v[:12])
        direction=sign(long)
        half=0 if minute<720 else 1 if 780<=minute<936 else None
        ready=(half is not None and half not in self.used and sign(short)==direction
               and min(abs(short),abs(long))>=0.125)
        if ready:
            self.used.add(half)
        return dict(short=short,long=long,rotated=rotated,
                    recent=sign(b["close"]-self.window[-3]["open"]),
                    pulse=direction if ready else 0)
