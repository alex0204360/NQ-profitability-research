"""Emit one frozen reservoir warning at a time from completed RTH bars."""
import argparse
import csv
from datetime import datetime, time, timedelta
import json
import math
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import numpy as np

from experiments.certified_horizon.bound import earliest_flip
from experiments.reversal_hazard.neuron import Hazard

NY = ZoneInfo("America/New_York")
MINUTE = timedelta(minutes=1)
WEIGHTS = Path(__file__).resolve().parents[1] / "path_order"


class ReservoirWarning:
    def __init__(self):
        config = json.loads((WEIGHTS / "reservoir.json").read_text())
        self.encoder = json.loads((WEIGHTS / "area.json").read_text())
        self.weights = {k: np.asarray(config[k], dtype=float) for k in
                        ("rectifier", "rectifier_bias", "routing", "state", "charge", "readout")}
        self.memory = Hazard()
        self.previous_stamp = None
        self.pending = None
        self.labels = []

    def update(self, stamp, open_, high, low, close, volume):
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            raise ValueError("timestamp must include its UTC offset")
        stamp = stamp.astimezone(NY)
        if stamp.second or stamp.microsecond or not time(9,30) <= stamp.time() < time(16):
            raise ValueError("expected a whole New York regular-session minute start")
        if self.previous_stamp is not None and stamp <= self.previous_stamp:
            raise ValueError("completed bars must arrive in strictly increasing timestamp order")
        if not all(map(math.isfinite, (open_, high, low, close, volume))):
            raise ValueError("every OHLCV field must be finite")
        if not low <= min(open_,close) <= max(open_,close) <= high or volume < 0:
            raise ValueError("invalid OHLC range or volume")
        new_day = self.previous_stamp is None or stamp.date() != self.previous_stamp.date()
        if new_day and self.labels:
            adverse, possible, reversed_sign = zip(*self.labels)
            self.memory.settle_session(adverse, possible, reversed_sign)
            self.labels.clear()
        spread = high - low
        log_volume = np.log2(1 + volume)
        if new_day or stamp-self.previous_stamp != MINUTE:
            self.pending = None
            self.age = 0
            self.last_close = close
            self.width = max(spread, self.encoder["tick"])
            self.log_volume = log_volume
            self.stock = self.forecast = 0.
        scale = max(self.width, self.encoder["tick"])
        e_clip, m_clip = self.encoder["effort_clip_octaves"], self.encoder["motion_clip_ranges"]
        effort = np.clip(log_volume-self.log_volume, -e_clip, e_clip)
        raw_motion = (close-self.last_close)/scale
        motion = np.clip(raw_motion, -m_clip, m_clip)
        w = self.weights
        hinges = np.maximum(0., w["rectifier"] @ [effort, motion] + w["rectifier_bias"])
        charge = max(0., w["charge"] @ np.r_[effort, hinges[:2]])
        retained, signed = self.stock * (w["routing"] @ np.r_[1., hinges])
        self.stock, self.forecast = w["state"] @ [retained, signed, self.forecast, charge]
        forecast_pts = (w["readout"] @ [self.stock, self.forecast]) * scale
        decay = self.encoder["range_and_volume_decay"]
        self.width = decay*self.width + (1-decay)*spread
        self.log_volume = decay*self.log_volume + (1-decay)*log_volume
        self.last_close = close
        self.previous_stamp = stamp
        self.age += 1

        if self.pending is not None:
            sign, was_possible = self.pending
            self.labels.append((-sign*raw_motion, was_possible, sign*forecast_pts <= 0))
            self.pending = None
        if (self.age < self.encoder["warmup_bars"] or forecast_pts == 0
                or (stamp+MINUTE).time() >= time(15,55)):
            return None
        normalized = forecast_pts/scale
        ratio = abs(normalized)/self.stock if self.stock > 0 else math.inf
        possible = ratio <= 1.
        sign = 1 if forecast_pts > 0 else -1
        self.pending = (sign, possible)
        return dict(bar_start=stamp.isoformat(), issue=(stamp+MINUTE).isoformat(), forecast_pts=float(forecast_pts),
                    stock=float(self.stock), ratio=float(ratio), earliest=earliest_flip(normalized,self.stock),
                    prior_n=self.memory.n, **{k:float(v) for k,v in self.memory.predict(ratio).items()})


def replay(csv_file, output):
    brain = ReservoirWarning()
    for row in csv.DictReader(csv_file):
        stamp = datetime.fromisoformat(row["bar_start"])
        result = brain.update(stamp, *(float(row[k]) for k in ("open","high","low","close","volume")))
        if result is not None:
            # JSON has no infinity. Null denotes the zero-stock, infinite-distance state.
            if math.isinf(result["ratio"]):
                result["ratio"] = None
            print(json.dumps(result, allow_nan=False), file=output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("completed_bars", type=Path)
    args = parser.parse_args()
    with args.completed_bars.open(newline="") as source:
        replay(source, sys.stdout)
