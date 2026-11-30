"""Research-only probabilities of a $75 MNQ adverse liquidation mark."""

import argparse
from contextlib import nullcontext
import json
from pathlib import Path
import sys

from .adaptive import CLOCKS, HORIZON, PhaseScale
from .engine import POINT_VALUE, SESSION_END, SESSION_OPEN
from .paper import FeedError, MODE, _validated_bar
from .tail import TailMemory, scales


COSTS = (3, 6, 9)


class TailObserver:
    """Forecast an equally likely long or short from finalized minute bars."""

    def __init__(self):
        self.phase = PhaseScale()
        self.memories = (TailMemory(), TailMemory())
        self.day = []
        self.issued_scales = []
        self.last_date = None
        self.closed = False

    def _accept(self, raw):
        bar = _validated_bar(raw)
        if bar["minute"] != SESSION_OPEN + len(self.day):
            raise FeedError("expected the next regular-session minute starting at 09:30 ET")
        if self.day:
            if bar["date"] != self.day[0]["date"]:
                raise FeedError("session date changed before the session completed")
        elif self.last_date is not None and bar["date"] <= self.last_date:
            raise FeedError("following session must have a later date")
        return bar

    def _complete_session(self):
        matured = [[], []]
        for entry_minute, delay, active in self.issued_scales:
            start = entry_minute - SESSION_OPEN
            path = self.day[start:start + HORIZON]
            opening_price = path[0]["open"]
            losses = (
                POINT_VALUE * (opening_price - min(bar["low"] for bar in path)),
                POINT_VALUE * (max(bar["high"] for bar in path) - opening_price),
            )
            matured[delay].append((active, losses))
        self.phase.finish(self.day)
        for memory, rows in zip(self.memories, matured):
            memory.finish(rows)
        self.last_date = self.day[0]["date"]
        self.day.clear()
        self.issued_scales.clear()

    def step(self, raw):
        if self.closed:
            raise FeedError("stream is closed")
        try:
            bar = self._accept(raw)
        except FeedError:
            self.closed = True
            raise
        self.day.append(bar)
        self.phase.observe(bar)
        minute = bar["minute"]
        events = []
        if minute in CLOCKS and self.phase.days >= 5:
            for delay, memory in enumerate(self.memories):
                active = scales(self.phase.predict(delay), self.phase.window)
                entry_minute = minute + 1 + delay
                self.issued_scales.append((entry_minute, delay, active))
                for cost in COSTS:
                    probabilities = memory.predict(active, cost)
                    if probabilities is not None:
                        events.append({
                            "mode": MODE,
                            "event": "adverse_mark_probability",
                            "instrument": "MNQ",
                            "date": bar["date"],
                            "minute": minute,
                            "delay": delay,
                            "cost": cost,
                            "threshold_usd": 75,
                            "prior_dates": len(memory.dates),
                            "first_exposed_minute_et": entry_minute,
                            "last_exposed_minute_et": entry_minute + HORIZON - 1,
                            **probabilities,
                        })
        if minute == SESSION_END - 1:
            self._complete_session()
        return events

    def finish(self):
        self.closed = True
        if self.day:
            raise FeedError("stream ended before the regular session completed")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Each probability averages equally likely long and short sides over 12 exposed minutes.",
    )
    parser.add_argument("source", nargs="?", default="-", help="JSONL path or - for stdin")
    args = parser.parse_args(argv)
    observer = TailObserver()
    line_number = 0
    try:
        source = nullcontext(sys.stdin) if args.source == "-" else Path(args.source).open(encoding="utf-8")
        with source as lines:
            for line_number, line in enumerate(lines, 1):
                for event in observer.step(json.loads(line)):
                    print(json.dumps(event, allow_nan=False), flush=True)
        observer.finish()
    except (FeedError, json.JSONDecodeError, OSError, UnicodeError) as error:
        print(f"{MODE}: feed stopped after reading line {line_number}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
