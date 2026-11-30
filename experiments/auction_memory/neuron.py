"""A completed-bar recurrent network with a latched price distribution."""
from collections import deque
import json
from pathlib import Path

WEIGHTS = json.loads(Path(__file__).with_name("weights.json").read_text())


class AuctionMemory:
    """Feed one finalized OHLCV minute per call. Gaps reset all memories."""

    def __init__(self, volume=True):
        self.volume = volume
        self.history = deque(maxlen=WEIGHTS["window"])
        self.latch = None
        self.last = None

    def step(self, b):
        date, minute = b["date"], b["minute"]
        if self.last != (date, minute - 1):
            self.history.clear()
            self.latch = None
        self.last = (date, minute)
        h, l, c = b["high"], b["low"], b["close"]
        w = WEIGHTS
        trace = dict(escape=0, accept=0, reject=0, side=0, age=0, anchor=None,
                     width=None, distance=None, extreme=None)
        if self.latch:
            side, anchor, width, born = self.latch
            age = minute - born
            distance = side * (c - anchor) / width
            extreme = side * ((l if side > 0 else h) - anchor) / width
            trace.update(side=side, age=age, anchor=anchor, width=width,
                         distance=distance, extreme=extreme)
            if distance <= w["fail"]:
                trace["reject"] = -side
                self.latch = None
            elif extreme <= w["touch"] and distance >= w["accept"]:
                trace["accept"] = side
                self.latch = None
            elif age >= w["expiry"]:
                self.latch = None
        elif len(self.history) == self.history.maxlen:
            mass = sum(row[2] for row in self.history)
            if mass:
                anchor = sum(p * v for p, _, v, _ in self.history) / mass
                mad = sum(v * abs(p - anchor) for p, _, v, _ in self.history) / mass
                spread = sum(v * r for _, r, v, _ in self.history) / mass
                width = max(w["min_width"], w["width_map"][0] * mad + w["width_map"][1] * spread)
                side = 1 if c > anchor else -1
                distance = side * (c - anchor) / width
                prev = side * (self.history[-1][3] - anchor) / width
                close_location = side * (2*c - h - l) / max(w["min_width"], h-l)
                if (prev <= w["inside"] and distance >= w["outer"]
                        and close_location >= w["min_close_location"]):
                    self.latch = (side, anchor, width, minute)
                    trace.update(escape=side, side=side, anchor=anchor, width=width,
                                 distance=distance)
        price = sum(a*x for a, x in zip(w["price_map"], (h, l, c)))
        self.history.append((price, h-l, b["volume"] if self.volume else 1.0, c))
        return trace
