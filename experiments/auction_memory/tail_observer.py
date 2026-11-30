"""Research-only probabilities of a $75 MNQ adverse liquidation mark."""

import argparse
from contextlib import nullcontext
from datetime import date
import gzip
import json
from math import isfinite
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from zlib import error as CompressionError

from .adaptive import CLOCKS, HORIZON, PhaseScale
from .engine import POINT_VALUE, SESSION_END, SESSION_OPEN
from .paper import FeedError, MODE, _validated_bar
from .range_observer import RangeObserver
from .tail import TailMemory, scales


COSTS = (3, 6, 9)
FIELDS = ("phase", "flat", "local", "atr")
STATE_VERSION = 1
MAX_STATE_BYTES = 1_048_576


class DatedTailMemory(TailMemory):
    """Keep the exact normalized observations in dated eviction buckets."""

    def rebuild(self):
        self.sorted = {
            field: sorted(value for _, ratios in self.dates for value in ratios[field])
            for field in FIELDS
        }

    def finish(self, day, rows):
        if rows:
            self.dates.append((day, {
                field: [loss / active[field] for active, losses in rows for loss in losses]
                for field in FIELDS
            }))
            self.rebuild()


def _restore_memory(buckets, expected_days, last_date):
    memory = DatedTailMemory()
    if not isinstance(buckets, list) or len(buckets) != expected_days:
        raise FeedError("invalid checkpoint tail bucket count")
    previous = ""
    for bucket in buckets:
        if not isinstance(bucket, dict):
            raise FeedError("invalid checkpoint tail bucket")
        day, ratios = bucket.get("date"), bucket.get("ratios")
        try:
            canonical = date.fromisoformat(day).isoformat() == day
        except (TypeError, ValueError):
            canonical = False
        if not canonical or not previous < day <= last_date:
            raise FeedError("invalid checkpoint tail bucket date")
        if not isinstance(ratios, dict) or ratios.keys() != set(FIELDS):
            raise FeedError("invalid checkpoint ratio fields")
        for values in ratios.values():
            if not isinstance(values, list) or len(values) != 2 * len(CLOCKS):
                raise FeedError("invalid checkpoint ratio count")
            try:
                if any(type(value) not in (int, float) or not isfinite(value) or value < 0 for value in values):
                    raise FeedError("invalid checkpoint ratio value")
            except OverflowError as error:
                raise FeedError("invalid checkpoint ratio value") from error
        memory.dates.append((day, {field: list(values) for field, values in ratios.items()}))
        previous = day
    if expected_days and previous != last_date:
        raise FeedError("checkpoint tail buckets omit the last completed session")
    memory.rebuild()
    return memory


def _read_checkpoint(path):
    with gzip.open(path, "rb") as handle:
        payload = handle.read(MAX_STATE_BYTES + 1)
    if len(payload) > MAX_STATE_BYTES:
        raise FeedError("tail checkpoint exceeds the decoded size limit")
    return json.loads(payload)


def _save_checkpoint(path, state):
    payload = json.dumps(state, allow_nan=False, separators=(",", ":")).encode("utf-8") + b"\n"
    if len(payload) > MAX_STATE_BYTES:
        raise FeedError("tail checkpoint exceeds the decoded size limit")
    path = Path(path)
    temporary = None
    try:
        with NamedTemporaryFile(mode="wb", dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            with gzip.GzipFile(filename="", fileobj=handle, mode="wb", mtime=0) as compressed:
                compressed.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class TailObserver:
    """Forecast an equally likely long or short from finalized minute bars."""

    def __init__(self):
        self.phase = PhaseScale()
        self.memories = (DatedTailMemory(), DatedTailMemory())
        self.day = []
        self.issued_scales = []
        self.last_date = None
        self.closed = False

    def checkpoint(self):
        if self.day or self.issued_scales:
            raise FeedError("checkpoint requires a completed session boundary")
        phase = RangeObserver()
        phase.model, phase.last_date = self.phase, self.last_date
        return {
            "version": STATE_VERSION, "model": "MNQTailObserver", "pending_targets": 0,
            "phase": phase.checkpoint(),
            "delay_buckets": {
                str(delay): [
                    {"date": day, "ratios": {field: list(values) for field, values in ratios.items()}}
                    for day, ratios in memory.dates
                ]
                for delay, memory in enumerate(self.memories)
            },
        }

    def restore(self, state):
        if self.day or self.closed:
            raise FeedError("restore requires an open stream at a completed session boundary")
        if (not isinstance(state, dict) or type(state.get("version")) is not int
                or state["version"] != STATE_VERSION or state.get("model") != "MNQTailObserver"
                or type(state.get("pending_targets")) is not int or state["pending_targets"] != 0):
            raise FeedError("unsupported or incomplete tail checkpoint format")
        phase = RangeObserver()
        phase.restore(state.get("phase"))
        buckets = state.get("delay_buckets")
        if not isinstance(buckets, dict) or buckets.keys() != {"0", "1"}:
            raise FeedError("invalid checkpoint delay buckets")
        expected_days = min(DatedTailMemory().dates.maxlen, max(0, phase.model.days - 5))
        memories = tuple(_restore_memory(buckets[delay], expected_days, phase.last_date) for delay in ("0", "1"))
        if [day for day, _ in memories[0].dates] != [day for day, _ in memories[1].dates]:
            raise FeedError("checkpoint delay bucket dates differ")
        self.phase, self.last_date, self.memories = phase.model, phase.last_date, memories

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
        self.last_date = self.day[0]["date"]
        for memory, rows in zip(self.memories, matured):
            memory.finish(self.last_date, rows)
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
    parser.add_argument("--load-state", type=Path, help="restore a gzip completed-session checkpoint")
    parser.add_argument("--save-state", type=Path, help="save a gzip checkpoint after clean, complete input")
    args = parser.parse_args(argv)
    observer = TailObserver()
    line_number = 0
    try:
        if args.load_state is not None:
            observer.restore(_read_checkpoint(args.load_state))
        source = nullcontext(sys.stdin) if args.source == "-" else Path(args.source).open(encoding="utf-8")
        with source as lines:
            for line_number, line in enumerate(lines, 1):
                for event in observer.step(json.loads(line)):
                    print(json.dumps(event, allow_nan=False), flush=True)
        observer.finish()
        if args.save_state is not None:
            _save_checkpoint(args.save_state, observer.checkpoint())
    except (FeedError, json.JSONDecodeError, OSError, UnicodeError, EOFError, CompressionError) as error:
        print(f"{MODE}: feed stopped after reading line {line_number}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
