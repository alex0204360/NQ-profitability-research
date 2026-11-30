"""Research-only MNQ forecasts of two-sided adverse span from finalized JSONL bars."""

import argparse
from contextlib import nullcontext
import json
from math import exp
import sys

from .adaptive import HORIZON, PhaseScale
from .engine import POINT_VALUE, SESSION_END, SESSION_OPEN
from .paper import FeedError, MODE, _validated_bar


class RangeObserver:
    """Predict before updating with the completed current session's outcomes."""

    def __init__(self):
        self.model = PhaseScale()
        self.day = []
        self.last_date = None
        self.closed = False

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
        for delay in (0, 1):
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
    args = parser.parse_args(argv)
    observer = RangeObserver()
    line_number = 0
    try:
        source = nullcontext(sys.stdin) if args.source == "-" else open(args.source, encoding="utf-8")
        with source as lines:
            for line_number, line in enumerate(lines, 1):
                for forecast in observer.step(json.loads(line)):
                    print(json.dumps(forecast, allow_nan=False), flush=True)
        observer.finish()
    except (FeedError, json.JSONDecodeError, OSError, UnicodeError) as error:
        print(f"{MODE}: feed stopped after reading line {line_number}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
