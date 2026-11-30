"""Recognize a missed order, then forecast only the still-executable move."""
from math import ceil,exp,floor

from .adaptive import CLOCKS,PhaseScale
from .deadline import cancel_due

ISSUES=tuple(x for x in list(CLOCKS)[::2] if x<720 or 780<=x<=912)


class Escape:
    def __init__(self):
        self.scale=PhaseScale()
        self.used=set()
        self.probe=None

    def step(self,b):
        minute=b["minute"]
        if minute==570:
            self.used.clear()
            self.probe=None
        self.scale.observe(b)
        trace=None
        if self.probe is not None:
            issue,center,span,limits,filled,half=self.probe
            age=minute-issue
            for s in (-1,1):
                extreme=b["high"] if s<0 else b["low"]
                if s*(extreme-limits[s])<=-0.5:
                    filled[s]=True
            pulse=0
            canceled=False
            for s in (-1,1):
                if not filled[s] and cancel_due(s,limits[s],span,b,4-age):
                    canceled=True
                    if filled[-s] and half not in self.used:
                        pulse=s
                        self.used.add(half)
            trace=dict(issue=issue,age=age,span=span,buy_touched=filled[1],
                       sell_touched=filled[-1],pulse=pulse,center=center)
            # Once either quote is canceled, it cannot provide a later penetration.
            if age>=4 or canceled:
                self.probe=None
        if minute in ISSUES and self.scale.days>=5:
            half=int(minute>=780)
            if half not in self.used:
                span=exp(self.scale.predict(0)["phase"])
                c=b["close"]
                offset=max(0.25,span/8)
                limits={1:floor(4*(c-offset))/4,-1:ceil(4*(c+offset))/4}
                self.probe=minute,c,span,limits,{-1:False,1:False},half
        return trace
