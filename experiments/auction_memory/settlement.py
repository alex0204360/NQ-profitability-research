"""Directional reward normalized by a side-neutral span forecast."""
from math import sqrt
from statistics import fmean


def pulse_coordinates(window):
    displacement = window[-1]["close"]-window[0]["open"]
    orientation = int(displacement>0)-int(displacement<0)
    span = max(0.25,max(b["high"] for b in window)-min(b["low"] for b in window))
    def center(half):
        typical = [(b["high"]+b["low"]+2*b["close"])/4 for b in half]
        mass = sum(b["volume"] for b in half)
        return sum(p*b["volume"] for p,b in zip(typical,half))/mass if mass else fmean(typical)
    a = abs(displacement)/span
    b = (1+orientation*(center(window[6:])-center(window[:6]))/span)/2
    votes = ((1-a)*(1-b),(1-a)*b,a*(1-b),a*b)
    return orientation,a,b,votes


class RewardField:
    def __init__(self,size):
        self.cells = [[0.0,0.0,0.0] for _ in range(size)]

    def read(self,votes,dollars,orientation):
        mean, margin = 0.0,0.0
        for v,(mass,total,squares) in zip(votes,self.cells):
            n = mass+8
            mu = total/n
            mean += v*mu
            margin += v*sqrt(max(0,(squares+2)/n-mu**2)/n)
        permitted = dollars*(abs(mean)-margin)>9
        sign = int(mean>0)-int(mean<0)
        return orientation*sign if permitted else 0, mean, margin

    def finish(self,observations):
        for cell in self.cells:
            for i in range(3):
                cell[i] *= 15/16
        for votes,raw in observations:
            target = max(-2,min(2,raw))
            for v,cell in zip(votes,self.cells):
                cell[0] += v
                cell[1] += v*target
                cell[2] += v*target**2
