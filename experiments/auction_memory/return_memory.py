"""Direction retained across a return to a frozen local distribution."""
from math import sqrt

from .neuron import AuctionMemory


class ReturnMemory:
    def __init__(self):
        self.parent = AuctionMemory()
        self.outward = 0.0
        self.inward = 0.0
        self.last_close = None
        self.launch_volume = 0.0

    def step(self, b):
        t = self.parent.step(b)
        side = t["side"]
        distance = t["distance"]
        if t["escape"]:
            self.outward = self.inward = 0.0
            self.launch_volume = max(1.0, b["volume"])
        if t["age"]:
            work = (side * (b["close"] - self.last_close) / t["width"]
                    * sqrt(b["volume"] / self.launch_volume))
            self.outward += max(0.0, work)
            self.inward += max(0.0, -work)
        self.last_close = b["close"]
        # A return dissipates one unit of displacement per width traveled inward.
        # Starting charge equals the signed distance crossed at launch.
        if t["escape"]:
            self.charge = distance
        balance = (self.charge + self.outward - self.inward) if side else 0.0
        retain = -t["reject"]
        body = b["close"] - b["open"]
        opposite_body = -int(body > 0) + int(body < 0)
        return {**t, "balance":balance,"outward":self.outward if side else 0.0,
                "inward":self.inward if side else 0.0,"retain":retain,
                "solvent":retain if balance > 0 else 0,
                "body_fade":opposite_body if retain else 0}
