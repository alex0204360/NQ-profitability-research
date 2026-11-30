"""Virtual long/short inventory that remembers the order of price crossings."""
from collections import deque
from dataclasses import dataclass
from statistics import fmean


@dataclass
class Cohort:
    side: int
    basis: float
    distance: float
    mass: float
    armed: bool = False


class Inventory:
    def __init__(self,volume=True):
        self.volume=volume
        self.book=[]
        self.ranges=deque(maxlen=16)
        self.premarket_mass=0.0
        self.n=0
        self.signed=0.0
        self.gross=0.0
        self.last=None
        self.fired=False

    def step(self,b,*,premarket):
        minute=b["minute"]
        c=b["close"]
        bid=offer=0.0
        remaining=[]
        for cohort in self.book:
            gain=cohort.side*(c-cohort.basis)
            if cohort.armed and gain>=0:
                if cohort.side<0:
                    bid+=cohort.mass
                else:
                    offer+=cohort.mass
            elif not cohort.armed and gain>=cohort.distance:
                continue
            else:
                cohort.armed=cohort.armed or gain<=-cohort.distance
                remaining.append(cohort)
        self.book=remaining
        pulse=0
        if premarket:
            width=b["high"]-b["low"]
            distance=max(1,2*(fmean(self.ranges) if self.ranges else width))
            total=b["volume"] if self.volume else 1.0
            bought=total*(c-b["low"])/width if width else total/2
            for side,mass in ((1,bought),(-1,total-bought)):
                if mass:
                    self.book.append(Cohort(side,c,distance,mass))
            self.premarket_mass+=total
            self.n+=1
            self.ranges.append(width)
        else:
            decay=0.75**(minute-self.last) if self.last is not None else 0
            self.signed=decay*self.signed+bid-offer
            self.gross=decay*self.gross+bid+offer
            self.last=minute
            indiv=self.premarket_mass/max(1,self.n)
            if (not self.fired and 574<=minute<=629 and self.gross>0
                    and abs(self.signed)>=indiv and abs(self.signed)>=self.gross/2):
                pulse=int(self.signed>0)-int(self.signed<0)
                self.fired=bool(pulse)
        return dict(pulse=pulse,active=len(self.book),armed=sum(x.armed for x in self.book),
                    bid=bid,offer=offer,signed=self.signed,gross=self.gross,
                    mean_mass=self.premarket_mass/max(1,self.n))
