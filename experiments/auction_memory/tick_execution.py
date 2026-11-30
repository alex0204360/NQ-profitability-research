"""One-day, broker-free audit of frozen MNQZ6 execution intents on trade prints."""

import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
import csv
from datetime import datetime
import gzip
import hashlib
import json
from math import ceil, floor, isfinite
from pathlib import Path
from statistics import fmean, median
from zoneinfo import ZoneInfo

from .deadline import cancel_due
from .engine import Drawdown, HOLD_MINUTES, POINT_VALUE, SESSION_END, SESSION_OPEN
from .order_execution import LIVE_BARS, POLICIES, TICKS_PER_POINT


AUDIT_DATE = "2026-11-09"
NANOSECOND = 1_000_000_000
MINUTE = 60 * NANOSECOND
REFERENCE_WINDOW = 2 * NANOSECOND
LAGS = (0, 9)
DELAYS = (0, 1)
QUEUES = (2, 4)
FEES = (3, 6, 9)
MODELS = ("raw_print", "one_adverse_tick")


class Prints:
    """Ordered triples of nanoseconds since midnight ET, price and volume."""

    def __init__(self, rows):
        self.times, self.prices, self.sizes = [], [], []
        for stamp, price, size in rows:
            if (type(stamp) is not int or not isfinite(price) or price * 4 % 1
                    or not isfinite(size) or size <= 0 or size % 1):
                raise ValueError("invalid print timestamp, quarter-tick price or size")
            if self.times and stamp < self.times[-1]:
                raise ValueError("print timestamps are out of order")
            self.times.append(stamp)
            self.prices.append(price)
            self.sizes.append(size)

    def at_or_after(self, stamp):
        return bisect_left(self.times, stamp)

    def reference(self, stamp):
        idx = self.at_or_after(stamp)
        if idx < len(self.times) and self.times[idx] - stamp <= REFERENCE_WINDOW:
            return idx
        return None


def reconstructed(tape):
    by_minute = {}
    for stamp, price, size in zip(tape.times, tape.prices, tape.sizes):
        minute = stamp // MINUTE
        if not SESSION_OPEN <= minute < SESSION_END:
            continue
        if minute not in by_minute:
            by_minute[minute] = dict(open=price, high=price, low=price, close=price, volume=size)
        else:
            bar = by_minute[minute]
            bar.update(high=max(bar["high"], price), low=min(bar["low"], price), close=price,
                       volume=bar["volume"] + size)
    return by_minute


def price_admission(tape, day):
    archive = {b["minute"]: b for b in day}
    print_bars = reconstructed(tape)
    grid = set(range(SESSION_OPEN, SESSION_END))
    complete = archive.keys() == grid == print_bars.keys() and len(day) == len(grid)
    result = {
        "admitted": False, "archived_regular_minutes": len(archive),
        "reconstructed_regular_minutes": len(print_bars),
        "complete_regular_grid": complete,
    }
    if not complete:
        return result
    close_matches = {}
    for shift in (-1, 0, 1):
        diffs = [
            abs(print_bars[minute]["close"] - archive[minute + shift]["close"])
            for minute in grid if minute + shift in grid
        ]
        close_matches[str(shift)] = {
            "compared_minutes": len(diffs), "median_absolute_difference_points": median(diffs),
            "fraction_within_two_points": sum(diff <= 2 for diff in diffs) / len(diffs),
        }
    zero = close_matches["0"]
    zero_median = zero["median_absolute_difference_points"]
    result["admitted"] = (
        zero_median <= 1 and zero["fraction_within_two_points"] >= 0.95
        and all(zero_median < close_matches[str(shift)]["median_absolute_difference_points"] for shift in (-1, 1))
    )
    volumes = [print_bars[minute]["volume"] - archive[minute]["volume"] for minute in grid]
    result.update({
        "close_shift_definition": "reconstructed minute m compared with archive minute m+shift",
        "close_alignment": close_matches,
        "zero_shift_price_errors": {
            field: {"median_absolute_difference_points": median(
                abs(print_bars[minute][field] - archive[minute][field]) for minute in grid
            )}
            for field in ("open", "high", "low")
        },
        "volume": {
            "archive_total": sum(bar["volume"] for bar in day),
            "reconstructed_total": sum(bar["volume"] for bar in print_bars.values()),
            "minutes_with_difference": sum(difference != 0 for difference in volumes),
            "median_absolute_difference": median(map(abs, volumes)),
        },
    })
    return result


def _arrival(minute, lag):
    return minute * MINUTE + lag * NANOSECOND


def _market(tape, minute, lag, reason, cancel_requested=False):
    idx = tape.reference(_arrival(minute, lag))
    return {
        "idx": idx, "price": None if idx is None else tape.prices[idx],
        "reason": reason, "cancel_requested": cancel_requested,
    }


def tick_entry(tape, day, signal, side, span, delay, ticks, lag, policy):
    """Model a single actual print sequence, keeping tick stress separate."""
    start = signal + 1 + delay
    fallback = start + LIVE_BARS
    if policy == "immediate":
        return _market(tape, start, lag, "market")
    if policy == "defer":
        return _market(tape, fallback, lag, "defer")
    if policy not in POLICIES:
        raise ValueError("unknown policy")
    rounding = floor if side > 0 else ceil
    offset = max(1 / TICKS_PER_POINT, span / 8)
    limit_ticks = rounding((day[signal]["close"] - side * offset) * TICKS_PER_POINT)
    limit = limit_ticks / TICKS_PER_POINT
    threshold = (limit_ticks - side * ticks) / TICKS_PER_POINT
    place_stamp = _arrival(start, lag)
    arrival_print = tape.reference(place_stamp)
    cursor = tape.at_or_after(place_stamp)
    cancel_minute = None
    for minute in range(start, fallback + 1):
        deadline = fallback if cancel_minute is None else cancel_minute
        end = min(_arrival(deadline, lag), _arrival(minute + 1, 0))
        end_cursor = tape.at_or_after(end)
        for idx in range(cursor, end_cursor):
            price = tape.prices[idx]
            if side * (price - threshold) <= 0:
                at_arrival = idx == arrival_print
                return {
                    "idx": idx, "price": price if at_arrival else limit,
                    "reason": "limit_open" if at_arrival else "limit_intrabar",
                    "cancel_requested": cancel_minute is not None,
                }
        cursor = end_cursor
        if minute == deadline:
            return _market(tape, deadline, lag, "cancel" if cancel_minute is not None else "timeout",
                           cancel_minute is not None)
        remaining = fallback - (minute + 1)
        if (policy == "deadline" and cancel_minute is None and remaining > 0
                and cancel_due(side, limit, span, day[minute], remaining)):
            cancel_minute = min(fallback, minute + 1 + delay)
    raise AssertionError("finite order window must terminate")


def _modeled_price(fill, side, model, is_exit=False):
    price = fill["price"]
    if model == "one_adverse_tick" and (is_exit or not fill["reason"].startswith("limit_")):
        price += (-side if is_exit else side) / TICKS_PER_POINT
    return price


def print_book(tape, trades, fee, model):
    """Mark ordered prints from execution through liquidation and charge half per fill."""
    drawdown = Drawdown()
    cash = 0.0
    previous_exit = -1
    for side, entry, exit in trades:
        entry_idx, exit_idx = entry["idx"], exit["idx"]
        if not previous_exit < entry_idx < exit_idx:
            raise ValueError("print book is out of order or overlapping")
        signed = side * POINT_VALUE
        entry_price = _modeled_price(entry, side, model)
        drawdown.mark(cash)
        cash -= fee / 2
        drawdown.mark(cash)
        for idx in range(entry_idx, exit_idx + 1):
            drawdown.mark(cash + signed * (tape.prices[idx] - entry_price))
        cash += signed * (_modeled_price(exit, side, model, is_exit=True) - entry_price) - fee / 2
        drawdown.mark(cash)
        previous_exit = exit_idx
    return {"n": len(trades), "net_usd": cash, "print_marked_drawdown_usd": drawdown.maximum}


def frozen_intents(path):
    """Recover registered clocks, scenario sides, forecasts and book side."""
    scenarios = {}
    variants = defaultdict(set)
    with gzip.open(path, "rt", newline="") as source:
        for row in csv.DictReader(source):
            if row["date"] != AUDIT_DATE:
                continue
            signal, side, delay = (int(row[key]) for key in ("signal", "side", "delay"))
            key = signal, side, delay
            item = float(row["span"]), int(row["book_side"])
            if scenarios.setdefault(key, item) != item:
                raise ValueError("frozen intent span/book side is inconsistent")
            variant = int(row["ticks"]), row["policy"]
            if variant in variants[key]:
                raise ValueError("duplicate frozen intent variant")
            variants[key].add(variant)
    clocks = range(600, 937, 24)
    keys = {(signal, side, delay) for signal in clocks for side in (-1, 1) for delay in DELAYS}
    expected = {(ticks, policy) for ticks in QUEUES for policy in POLICIES}
    if scenarios.keys() != keys or any(v != expected for v in variants.values()):
        raise ValueError("frozen intent ledger has missing or unexpected keys")
    for signal in clocks:
        book_sides = {scenarios[signal, side, delay][1] for side in (-1, 1) for delay in DELAYS}
        if book_sides not in ({-1}, {1}):
            raise ValueError("frozen book sides are inconsistent")
    return dict(sorted(scenarios.items()))


def _savings(values):
    return round(fmean(values), 2) if len(values) >= 3 else None


def reference_audit(tape, intents):
    scheduled = {signal + 1 + delay for signal, _, delay in intents}
    return {
        role: {
            "required_distinct_timestamps": len(scheduled) * len(LAGS),
            "missing": sum(
                tape.reference(_arrival(minute + minutes, lag)) is None
                for minute in scheduled for lag in LAGS
            ),
        }
        for role, minutes in (("immediate_entry", 0), ("deferral_or_fallback", LIVE_BARS), ("liquidation", HOLD_MINUTES))
    }


def aggregate(tape, day, intents):
    """Score complete intent sets, returning counts and aggregate dollar outcomes only."""
    archived = {bar["minute"]: bar for bar in day}
    counts = []
    routes = {}
    per_lag_savings = {}
    for lag in LAGS:
        for delay in DELAYS:
            for ticks in QUEUES:
                for policy in sorted(POLICIES):
                    records = []
                    for (signal, side, signal_delay), (span, book_side) in intents.items():
                        if signal_delay != delay:
                            continue
                        fill = tick_entry(tape, archived, signal, side, span, delay, ticks, lag, policy)
                        start = signal + 1 + delay
                        baseline = _market(tape, start, lag, "market")
                        exit = _market(tape, start + HOLD_MINUTES, lag, "liquidation")
                        records.append((side, side == book_side, fill, baseline, exit))
                    routes[lag, delay, ticks, policy] = [
                        fill["reason"] if fill["idx"] is not None else "missing_" + fill["reason"]
                        for _, _, fill, _, _ in records
                    ]
                    report = {
                        "lag_seconds": lag, "delay_minutes": delay, "queue_ticks": ticks, "policy": policy,
                        "intents": len(records),
                        "planned_routes": dict(Counter(fill["reason"] for _, _, fill, _, _ in records)),
                        "cancel_requests": sum(fill["cancel_requested"] for _, _, fill, _, _ in records),
                        "missing_policy_entry": sum(fill["idx"] is None for _, _, fill, _, _ in records),
                        "missing_immediate_entry": sum(base["idx"] is None for _, _, _, base, _ in records),
                        "missing_liquidation": sum(exit["idx"] is None for _, _, _, _, exit in records),
                    }
                    pairs = [
                        (index, side, fill, base)
                        for index, (side, _, fill, base, exit) in enumerate(records)
                        if None not in (fill["idx"], base["idx"], exit["idx"])
                    ]
                    book = [
                        (side, fill, exit) for side, selected, fill, _, exit in records
                        if selected and fill["idx"] is not None and exit["idx"] is not None
                    ]
                    report["paired_intents"] = len(pairs)
                    report["alternating_book_missing"] = sum(selected for _, selected, _, _, _ in records) - len(book)
                    report["fill_models"] = {}
                    for model in MODELS:
                        savings = defaultdict(list)
                        case_savings = {}
                        for index, side, fill, base in pairs:
                            value = POINT_VALUE * side * (
                                _modeled_price(base, side, model) - _modeled_price(fill, side, model)
                            )
                            savings[fill["reason"]].append(value)
                            case_savings[index] = value
                        per_lag_savings[lag, delay, ticks, policy, model] = case_savings
                        # Suppress complementary buckets when their sum would
                        # reveal the contribution of a small route.
                        report_route_means = all(len(values) >= 3 for values in savings.values())
                        report["fill_models"][model] = {
                            "mean_paired_entry_saving_usd": _savings([x for values in savings.values() for x in values]),
                            "paired_entry_savings_by_route": {
                                route: {"n": len(values), "mean_usd": _savings(values) if report_route_means else None}
                                for route, values in sorted(savings.items())
                            },
                            "alternating_book_by_fee": {
                                str(fee): print_book(tape, book, fee, model) if book else None for fee in FEES
                            },
                        }
                    counts.append(report)

    transitions = []
    for delay in DELAYS:
        for ticks in QUEUES:
            for policy in sorted(POLICIES):
                pairs = list(zip(routes[0, delay, ticks, policy], routes[9, delay, ticks, policy]))
                changed = Counter((a, b) for a, b in pairs if a != b)
                change_in_savings = {}
                for model in MODELS:
                    earlier = per_lag_savings[0, delay, ticks, policy, model]
                    later = per_lag_savings[9, delay, ticks, policy, model]
                    differences = [later[index] - earlier[index] for index in earlier.keys() & later.keys()]
                    change_in_savings[model] = {
                        "paired_intents": len(differences), "mean_9s_minus_0s_usd": _savings(differences),
                    }
                transitions.append({
                    "delay_minutes": delay, "queue_ticks": ticks, "policy": policy,
                    "intents": len(pairs), "route_changes": sum(changed.values()),
                    "changes": [{"from": a, "to": b, "count": n} for (a, b), n in sorted(changed.items())],
                    "matched_savings_change": change_in_savings,
                })
    return {"scenarios": counts, "route_changes_at_nine_seconds": transitions}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("ledger", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    summary = {
        "date": AUDIT_DATE, "instrument": "MNQZ6", "scored": False,
        "market_mark_window_seconds_inclusive": 2,
        "route_means_suppressed_if_any_route_has_fewer_than": 3,
    }
    try:
        from .panels import load as load_panel
        from .tick_source import load as load_prints

        frame, receipt = load_prints(args.source)
        if "local_file" in receipt:
            receipt["local_file"] = Path(receipt["local_file"]).name
        summary["source_receipt"] = receipt
        midnight = datetime.fromisoformat(AUDIT_DATE).replace(tzinfo=ZoneInfo("America/New_York"))
        epoch = int(midnight.timestamp()) * NANOSECOND
        timestamps = frame["stamp_utc"].astype("int64") - epoch
        regular = (timestamps >= SESSION_OPEN * MINUTE) & (timestamps < SESSION_END * MINUTE)
        tape = Prints(
            (int(stamp), float(price), int(size))
            for stamp, price, size in zip(timestamps[regular], frame.loc[regular, "price"], frame.loc[regular, "size"])
        )
        day = [bar for bar in load_panel("discovery") if bar["date"] == AUDIT_DATE]
        summary["admission"] = price_admission(tape, day)
        if summary["admission"]["admitted"]:
            intents = frozen_intents(args.ledger)
            summary["intent_ledger_sha256"] = hashlib.sha256(args.ledger.read_bytes()).hexdigest()
            references = reference_audit(tape, intents)
            summary["reference_marks"] = references
            if references["immediate_entry"]["missing"] or references["liquidation"]["missing"]:
                summary["unavailable_reason"] = "incomplete entry or liquidation reference marks"
            else:
                summary.update(aggregate(tape, day, intents))
                summary["scored"] = True
        else:
            summary["unavailable_reason"] = "price alignment or regular-minute coverage failed"
    except (ImportError, OSError, ValueError) as error:
        summary["unavailable_reason"] = str(error)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    return 0 if summary["scored"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
