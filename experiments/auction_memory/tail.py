"""Prior-session normalized adverse excursions, queried at a dollar threshold."""
from bisect import bisect_left
from collections import deque
from math import exp
from statistics import fmean


def scales(forecast,window):
    return dict(phase=2*exp(forecast["phase"]),flat=1.0,local=2*exp(forecast["local"]),
                atr=2*fmean(max(0.25,b["high"]-b["low"]) for b in window))


class TailMemory:
    def __init__(self):
        self.dates = deque(maxlen=20)
        self.sorted = {}

    def predict(self,active,fee):
        if len(self.dates)<5:
            return None
        result = {}
        for name,scale in active.items():
            sample = self.sorted[name]
            first = bisect_left(sample,(75-fee)/scale)
            result[name] = (len(sample)-first+1)/(len(sample)+2)
        return result

    def finish(self,rows):
        if not rows:
            return
        self.dates.append(rows)
        self.sorted = {name:sorted(value/scale[name] for day in self.dates
                                   for scale,losses in day for value in losses)
                       for name in rows[0][0]}
