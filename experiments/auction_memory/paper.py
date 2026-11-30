"""Research-only MNQ paper intents and modeled fills from finalized JSONL bars."""

import argparse
from contextlib import nullcontext
from datetime import date
import json
from math import isfinite
import sys

if __package__:
    from .engine import HOLD_MINUTES, LAST_EXIT, POINT_VALUE, SESSION_END, SESSION_OPEN, SIGNAL_END, SIGNAL_START
    from .neuron import AuctionMemory
else:
    from engine import HOLD_MINUTES, LAST_EXIT, POINT_VALUE, SESSION_END, SESSION_OPEN, SIGNAL_END, SIGNAL_START
    from neuron import AuctionMemory


MODE = "research_only"


class FeedError(ValueError):
    """The stream stopped before a valid next step could be processed."""


def _number(value):
    if type(value) not in (int, float):
        raise FeedError("OHLC and volume must be finite numbers")
    try:
        number = float(value)
    except OverflowError as error:
        raise FeedError("OHLC and volume must be finite numbers") from error
    if not isfinite(number):
        raise FeedError("OHLC and volume must be finite numbers")
    return number


def _validated_bar(raw):
    if not isinstance(raw, dict):
        raise FeedError("each bar must be a JSON object")
    try:
        day = raw["date"]
        minute = raw["minute"]
        prices = {key: _number(raw[key]) for key in ("open", "high", "low", "close")}
        volume = _number(raw["volume"])
    except KeyError as error:
        raise FeedError(f"missing bar field {error.args[0]}") from error
    try:
        parsed_date = date.fromisoformat(day)
    except (ValueError, TypeError) as error:
        raise FeedError("date must be YYYY-MM-DD in Eastern Time") from error
    if parsed_date.isoformat() != day:
        raise FeedError("date must be YYYY-MM-DD in Eastern Time")
    if type(minute) is not int or not SESSION_OPEN <= minute < SESSION_END:
        raise FeedError("minute must be an integer regular-session minute in Eastern Time")
    if any(price.as_integer_ratio()[1] > 4 for price in prices.values()):
        raise FeedError("OHLC prices must be on quarter-point ticks")
    low, high = prices["low"], prices["high"]
    if not (low <= prices["open"] <= high and low <= prices["close"] <= high):
        raise FeedError("OHLC range must contain both open and close")
    if volume < 0 or not volume.is_integer():
        raise FeedError("volume must be a nonnegative integer")
    return {"date": day, "minute": minute, **prices, "volume": volume}


class PaperReplay:
    """Maintain one pending entry or one modeled position from completed bars."""

    def __init__(self, delay=0, cost=6):
        if type(delay) is not int or delay not in (0, 1):
            raise ValueError("paper delay must be 0 or 1 extra minute")
        if type(cost) not in (int, float) or cost not in (3, 6, 9):
            raise ValueError("paper round-trip cost must be $3, $6, or $9")
        self.delay = delay
        self.cost = cost
        self.memory = AuctionMemory()
        self.last = None
        self.pending = None
        self.position = None
        self.closed = False
        self.net = 0.0

    def _accept(self, raw):
        bar = _validated_bar(raw)
        day, minute = bar["date"], bar["minute"]
        if self.last is None:
            if minute != SESSION_OPEN:
                raise FeedError("stream must start at 09:30 ET")
        elif self.last[1] == SESSION_END - 1:
            if day <= self.last[0] or minute != SESSION_OPEN:
                raise FeedError("following session must start at 09:30 ET on a later date")
        elif (day, minute) != (self.last[0], self.last[1] + 1):
            raise FeedError("expected the next regular-session minute")
        self.last = day, minute
        return bar

    def step(self, raw):
        if self.closed:
            raise FeedError("stream is closed")
        try:
            bar = self._accept(raw)
        except FeedError:
            self.closed = True
            raise

        events = []
        minute = bar["minute"]
        if self.position is not None and minute == self.position["entry_minute"] + HOLD_MINUTES:
            gross = (bar["open"] - self.position["entry_price"]) * self.position["side"] * POINT_VALUE
            pnl = gross - self.cost
            self.net += pnl
            trade = {
                **self.position, "exit_minute": minute, "exit_price": bar["open"],
                "gross": gross, "cost": self.cost, "pnl": pnl,
            }
            events.append({"event": "paper_exit", "trade": trade, "cumulative_pnl": self.net})
            self.position = None

        if self.pending is not None and minute == self.pending["entry_minute"]:
            self.position = {**self.pending, "entry_price": bar["open"]}
            self.pending = None
            events.append({
                "event": "paper_entry_fill", **self.position,
                "exit_minute": minute + HOLD_MINUTES, "entry_fee": self.cost / 2,
            })

        side = -self.memory.step(bar)["reject"]
        entry_minute = minute + 1 + self.delay
        exit_minute = entry_minute + HOLD_MINUTES
        if (side and self.position is None and self.pending is None
                and SIGNAL_START <= minute <= SIGNAL_END and exit_minute <= LAST_EXIT):
            self.pending = {
                "date": bar["date"], "side": side,
                "signal_minute": minute, "entry_minute": entry_minute,
            }
            events.append({
                "event": "entry_intent", **self.pending, "exit_minute": exit_minute,
                "quantity": 1, "round_trip_cost": self.cost,
            })

        return [{"mode": MODE, **event} for event in events]

    def finish(self):
        self.closed = True
        if self.pending is not None or self.position is not None:
            raise FeedError("stream ended with a pending entry or open modeled position")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Modeled fills use the bar's open and are reported when that bar finalizes.",
    )
    parser.add_argument("source", nargs="?", default="-", help="JSONL path or - for stdin")
    parser.add_argument("--delay", type=int, choices=(0, 1), default=0, help="minutes after next open")
    parser.add_argument("--cost", type=int, choices=(3, 6, 9), default=6, help="round-trip USD")
    args = parser.parse_args(argv)
    replay = PaperReplay(delay=args.delay, cost=args.cost)
    line_number = 0
    try:
        source = nullcontext(sys.stdin) if args.source == "-" else open(args.source, encoding="utf-8")
        with source as lines:
            for line_number, line in enumerate(lines, 1):
                for event in replay.step(json.loads(line)):
                    print(json.dumps(event, allow_nan=False), flush=True)
        replay.finish()
    except (FeedError, json.JSONDecodeError, OSError, UnicodeError) as error:
        print(f"{MODE}: feed stopped after reading line {line_number}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
