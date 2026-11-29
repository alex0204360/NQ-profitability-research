"""Two receptive fields remember the executable reward of an alternative exit."""
from dataclasses import dataclass, field

import numpy as np


def range_sensor(high, low, upper_before, lower_before, direction, volume, background):
    width = high-low
    if width <= 0 or not np.isfinite(upper_before+lower_before):
        novelty = 0.
    else:
        above = max(0., high-max(low,upper_before))
        below = max(0., min(high,lower_before)-low)
        novelty = direction*(above-below)/width
    participation = 2*volume/(volume+background) if volume+background>0 else 0.
    impulse = float(np.clip(novelty*participation,-1,1))
    return novelty,participation,impulse


@dataclass
class RewardCells:
    mass: np.ndarray = field(default_factory=lambda: np.zeros(2))
    first: np.ndarray = field(default_factory=lambda: np.zeros(2))
    second: np.ndarray = field(default_factory=lambda: np.zeros(2))

    @staticmethod
    def memberships(coordinate):
        s = np.asarray(coordinate,dtype=float)
        if not np.isfinite(s).all() or (abs(s)>1).any():
            raise ValueError("invalid range coordinate")
        return np.stack(((1-s)/2,(1+s)/2),axis=-1)

    def read(self, coordinate):
        weights = self.memberships(coordinate)
        size = 16+self.mass
        mu = self.first/size
        se = np.sqrt(np.maximum(0,(16+self.second)/size-mu**2)/size)
        return weights@mu,weights@se,mu,se

    def settle(self, coordinate, reward):
        weights = self.memberships(coordinate)
        self.mass += weights.sum(axis=0)
        self.first += weights.T@reward
        self.second += weights.T@(reward**2)
