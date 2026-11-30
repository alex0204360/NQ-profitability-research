"""Exact-weight phase-conditioned span and prior-session payoff neurons."""
from collections import deque
from math import log
from statistics import fmean

DECAY = 7 / 8
HORIZON = 12
CLOCKS = range(600, 937, 12)


def log_span(bars):
    return log(max(0.25, max(b["high"] for b in bars)-min(b["low"] for b in bars)))


class PhaseScale:
    def __init__(self):
        self.minute = {}
        self.span = {}
        self.days = 0
        self.window = deque(maxlen=24)

    def observe(self, bar):
        if bar["minute"] == 570:
            self.window.clear()
        self.window.append(bar)

    def predict(self, delay):
        now = self.window[-1]["minute"]
        if self.days < 5 or now not in CLOCKS:
            return None
        clock = self.span[now, delay]
        local = log_span(list(self.window)[-HORIZON:])
        speed = fmean(log_span([b])-self.minute[b["minute"]] for b in self.window)
        return dict(clock=clock, local=local, blend=(clock+local)/2,
                    phase=clock+0.75*speed, speed=speed)

    def finish(self, day):
        # Called only after the last completed bar of this session.
        def add(memory,key,value):
            previous = memory.get(key,value)
            memory[key] = DECAY*previous + (1-DECAY)*value
        for i,b in enumerate(day):
            add(self.minute,b["minute"],log_span([b]))
            if b["minute"] in CLOCKS:
                for delay in (0,1):
                    start = i+1+delay
                    add(self.span,(b["minute"],delay),log_span(day[start:start+HORIZON]))
        self.days += 1


class PayoffMemory:
    def __init__(self):
        self.total = self.count = 0.0

    def decide(self, side, width):
        forecast = 2*width*self.total/(4+self.count)
        sign = int(forecast>9)-int(forecast < -9)
        return side * sign, forecast

    def finish(self, normalized_rewards):
        self.total = DECAY*self.total + sum(max(-2,min(2,x)) for x in normalized_rewards)
        self.count = DECAY*self.count + len(normalized_rewards)
