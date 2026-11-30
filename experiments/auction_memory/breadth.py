from collections import deque
from math import sqrt
from statistics import fmean,median

from .circulation import sign

TICKS={"MNQ":0.25,"ES":0.25,"YM":1.0,"RTY":0.1}
PEERS=("ES","YM","RTY")


class Displacement:
    def __init__(self,tick):
        self.window=deque(maxlen=36)
        self.tick=tick

    def step(self,b):
        self.window.append(b)
        if len(self.window)<36:
            return None
        data=list(self.window)
        scale=max(self.tick,fmean(x["high"]-x["low"] for x in data[:24]))*sqrt(12)
        return (b["close"]-data[-12]["open"])/scale


class Breadth:
    def __init__(self):
        self.prior=0
        self.half=None
        self.issued=False

    def step(self,m,own,own_move,peers):
        half=0 if 606<=m<720 else 1 if 780<=m<936 else None
        if half!=self.half:
            self.prior=0
            self.issued=False
            self.half=half
        if half is None or own is None or peers is None:
            self.prior=0
            return None
        side=sign(median(peers))
        common=min(side*x for x in peers)
        lag=common-side*own
        front=side if common>=0.5 and lag>=0.75 else 0
        pulse=0
        if not self.issued and front and front==self.prior and front*own_move>0:
            pulse=front
            self.issued=True
        self.prior=front
        return dict(side=side,common=common,lag=lag,front=front,pulse=pulse)
