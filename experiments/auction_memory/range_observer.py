"""Research-only MNQ forecasts of two-sided adverse span from finalized JSONL bars."""

import argparse
from contextlib import nullcontext
from datetime import date
import json
from math import exp, isfinite
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

from .adaptive import CLOCKS, HORIZON, PhaseScale
from .engine import POINT_VALUE, SESSION_END, SESSION_OPEN
from .paper import FeedError, MODE, _validated_bar


STATE_VERSION = 1
DELAYS = (0, 1)


def _log_grid(raw, expected, name):
    if not isinstance(raw, dict) or raw.keys() != {str(key) for key in expected}:
        raise FeedError(f"invalid checkpoint {name} grid")
    result = {}
    for key in expected:
        value = raw[str(key)]
        try:
            if type(value) not in (int, float) or not isfinite(value):
                raise FeedError(f"invalid checkpoint {name} value at {key}")
        except OverflowError as error:
            raise FeedError(f"invalid checkpoint {name} value at {key}") from error
        result[key] = float(value)
    return result


def _save_checkpoint(path, state):
    path = Path(path)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(state, handle, allow_nan=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class RangeObserver:
    """Predict before updating with the completed current session's outcomes."""

    def __init__(self):
        self.model = PhaseScale()
        self.day = []
        self.last_date = None
        self.closed = False

    def checkpoint(self):
        if self.day:
            raise FeedError("checkpoint requires a completed session boundary")
        return {
            "version": STATE_VERSION,
            "model": "PhaseScale",
            "days": self.model.days,
            "last_date": self.last_date,
            "minute": {str(minute): value for minute, value in self.model.minute.items()},
            "span": {
                str(delay): {
                    str(clock): self.model.span[clock, delay] for clock in CLOCKS
                } if self.model.days else {}
                for delay in DELAYS
            },
        }

    def restore(self, state):
        if self.day or self.closed:
            raise FeedError("restore requires an open stream at a completed session boundary")
        if (not isinstance(state, dict) or type(state.get("version")) is not int
                or state["version"] != STATE_VERSION or state.get("model") != "PhaseScale"):
            raise FeedError("unsupported range checkpoint format")
        days, last_date = state.get("days"), state.get("last_date")
        if type(days) is not int or days < 0:
            raise FeedError("invalid checkpoint session count")
        if days:
            try:
                if date.fromisoformat(last_date).isoformat() != last_date:
                    raise FeedError("invalid checkpoint last date")
            except (ValueError, TypeError) as error:
                raise FeedError("invalid checkpoint last date") from error
        elif "last_date" not in state or last_date is not None:
            raise FeedError("invalid checkpoint last date")
        minute_grid = range(SESSION_OPEN, SESSION_END) if days else ()
        span_grid = CLOCKS if days else ()
        minute = _log_grid(state.get("minute"), minute_grid, "minute")
        span = state.get("span")
        if not isinstance(span, dict) or span.keys() != {str(delay) for delay in DELAYS}:
            raise FeedError("invalid checkpoint delay grid")
        spans = {
            (clock, delay): value
            for delay in DELAYS
            for clock, value in _log_grid(span[str(delay)], span_grid, "span").items()
        }
        self.model = PhaseScale()
        self.model.days, self.model.minute, self.model.span = days, minute, spans
        self.last_date = last_date

    def step(self, raw):
        if self.closed:
            raise FeedError("stream is closed")
        try:
            bar = _validated_bar(raw)
            minute, date = bar["minute"], bar["date"]
            if minute != SESSION_OPEN + len(self.day):
                raise FeedError("expected the next regular-session minute starting at 09:30 ET")
            if self.day and date != self.day[0]["date"]:
                raise FeedError("session date changed before the session completed")
            if not self.day and self.last_date is not None and date <= self.last_date:
                raise FeedError("following session must have a later date")
        except FeedError:
            self.closed = True
            raise

        self.day.append(bar)
        self.model.observe(bar)
        estimates = []
        for delay in DELAYS:
            forecast = self.model.predict(delay)
            if forecast is None:
                continue
            entry = minute + 1 + delay
            estimates.append({
                "mode": MODE,
                "event": "range_forecast",
                "instrument": "MNQ",
                "date": date,
                "issue_minute_et": minute,
                "delay_minutes": delay,
                "first_exposed_minute_et": entry,
                "last_exposed_minute_et": entry + HORIZON - 1,
                "prior_complete_sessions": self.model.days,
                "estimated_combined_adverse_span_usd": POINT_VALUE * exp(forecast["phase"]),
                "baseline_combined_adverse_span_usd": {
                    label: POINT_VALUE * exp(forecast[label])
                    for label in ("clock", "local", "blend")
                },
            })
        if minute == SESSION_END - 1:
            self.model.finish(self.day)
            self.last_date = date
            self.day = []
        return estimates

    def finish(self):
        self.closed = True
        if self.day:
            raise FeedError("stream ended before the regular session completed")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Each estimate covers the modeled adverse excursions of a long and a short combined, before costs.",
    )
    parser.add_argument("source", nargs="?", default="-", help="JSONL path or - for stdin")
    parser.add_argument("--load-state", type=Path, help="restore a saved completed-session checkpoint")
    parser.add_argument("--save-state", type=Path, help="save a checkpoint after clean, complete input")
    args = parser.parse_args(argv)
    observer = RangeObserver()
    line_number = 0
    try:
        if args.load_state is not None:
            with args.load_state.open(encoding="utf-8") as checkpoint:
                observer.restore(json.load(checkpoint))
        source = nullcontext(sys.stdin) if args.source == "-" else open(args.source, encoding="utf-8")
        with source as lines:
            for line_number, line in enumerate(lines, 1):
                for forecast in observer.step(json.loads(line)):
                    print(json.dumps(forecast, allow_nan=False), flush=True)
        observer.finish()
        if args.save_state is not None:
            _save_checkpoint(args.save_state, observer.checkpoint())
    except (FeedError, json.JSONDecodeError, OSError, UnicodeError) as error:
        print(f"{MODE}: feed stopped after reading line {line_number}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
