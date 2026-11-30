"""Deterministic fill and equity marking for the registered execution experiment."""

from math import ceil, floor, isfinite

from .deadline import cancel_due
from .engine import Drawdown, POINT_VALUE, _sessions


TICKS_PER_POINT = 4
LIVE_BARS = 4
POLICIES = {"immediate", "defer", "static", "deadline"}
REASONS = {"market", "defer", "limit_open", "limit_intrabar", "timeout", "cancel"}


def entry(day, i, side, span, delay, ticks, policy):
    """Replay one externally specified side and return its eventual fill."""
    if type(side) is not int or side not in (-1, 1):
        raise ValueError("side must be -1 or 1")
    if (type(delay) is not int or delay not in (0, 1)
            or type(ticks) is not int or ticks not in (2, 4)):
        raise ValueError("expected a registered delay and queue stress")
    if policy not in POLICIES or not isfinite(span) or span <= 0:
        raise ValueError("expected a registered policy and positive finite span")
    if type(i) is not int or i < 0:
        raise ValueError("issue must be a session row index")
    start = i + 1 + delay
    fallback = start + LIVE_BARS
    if fallback >= len(day):
        raise ValueError("issue and full entry window must exist within the session")
    issue = day[i]
    issue_minute = issue["minute"]
    for idx in range(i + 1, fallback + 1):
        if day[idx]["date"] != issue["date"] or day[idx]["minute"] != issue_minute + idx - i:
            raise ValueError("nonconsecutive entry window")

    limit = None
    cancel_at = None

    def filled(idx, price, reason):
        return {
            "minute": day[idx]["minute"], "price": price, "reason": reason,
            "cancel_requested": cancel_at is not None, "limit": limit,
        }

    if policy == "immediate":
        return filled(start, day[start]["open"], "market")
    if policy == "defer":
        return filled(fallback, day[fallback]["open"], "defer")

    offset = max(1 / TICKS_PER_POINT, span / 8)
    rounding = floor if side > 0 else ceil
    limit_ticks = rounding((issue["close"] - side * offset) * TICKS_PER_POINT)
    limit = limit_ticks / TICKS_PER_POINT
    through = (limit_ticks - side * ticks) / TICKS_PER_POINT
    extreme = "low" if side > 0 else "high"
    for idx in range(start, fallback):
        bar = day[idx]
        opening = bar["open"]
        if idx == cancel_at:
            return filled(idx, opening, "cancel")
        if side * (opening - through) <= 0:
            return filled(idx, opening, "limit_open")
        if side * (bar[extreme] - through) <= 0:
            worst_traded = min(limit, bar["high"]) if side > 0 else max(limit, bar["low"])
            return filled(idx, worst_traded, "limit_intrabar")
        remaining = fallback - (idx + 1)
        if (policy == "deadline" and cancel_at is None and remaining > 0
                and cancel_due(side, limit, span, bar, remaining)):
            cancel_at = min(fallback, idx + 1 + delay)
    return filled(fallback, day[fallback]["open"], "cancel" if fallback == cancel_at else "timeout")


def _book_schedule(bars, trades, sessions):
    clocks = {date: (start, stop) for date, start, stop in sessions}
    entries = {}
    previous_exit = None
    for trade in trades:
        date = trade["date"]
        side = trade["side"]
        entry_minute, exit_minute = trade["entry_minute"], trade["exit_minute"]
        if (date not in clocks or type(side) is not int or side not in (-1, 1)
                or type(entry_minute) is not int or type(exit_minute) is not int
                or not entry_minute < exit_minute
                or trade["reason"] not in REASONS):
            raise ValueError(f"invalid book trade {trade}")
        if previous_exit is not None and (date, entry_minute) < previous_exit:
            raise ValueError(f"out-of-order or overlapping book trade {trade}")
        start, stop = clocks[date]
        first_minute = bars[start]["minute"]
        entry_index = start + entry_minute - first_minute
        exit_index = start + exit_minute - first_minute
        if not start <= entry_index < exit_index < stop:
            raise ValueError(f"book trade falls outside its session {trade}")
        entry_bar = bars[entry_index]
        entry_price = trade["entry_price"]
        if trade["reason"] == "limit_intrabar":
            entry_matches = entry_bar["low"] <= entry_price <= entry_bar["high"]
        else:
            entry_matches = entry_price == entry_bar["open"]
        if not entry_matches or trade["exit_price"] != bars[exit_index]["open"]:
            raise ValueError(f"book fill does not match its bar {trade}")
        entries[entry_index] = trade
        previous_exit = date, exit_minute
    return entries


def marked_book(bars, trades, fee):
    """Mark a fixed chronological book with half the round-trip fee per fill."""
    if not isfinite(fee) or fee < 0:
        raise ValueError("fee must be finite and nonnegative")
    sessions = _sessions(bars)
    entries = _book_schedule(bars, trades, sessions)
    fee_per_fill = fee / 2
    upper = Drawdown()
    close = Drawdown()
    cash = 0.0
    days = {}
    position = None

    for date, start, stop in sessions:
        prior_cash = cash
        for idx in range(start, stop):
            trade = entries.get(idx)
            if position is None and trade is None:
                continue
            bar = bars[idx]
            if position is not None:
                opening_equity = cash + signed_value * (bar["open"] - price)
                upper.mark(opening_equity)
                if bar["minute"] == position["exit_minute"]:
                    cash = opening_equity - fee_per_fill
                    upper.mark(cash)
                    position = None
            if trade is not None:
                upper.mark(cash)
                cash -= fee_per_fill
                upper.mark(cash)
                position = trade
                price = trade["entry_price"]
                signed_value = POINT_VALUE * trade["side"]
            close_equity = cash
            if position is not None:
                marks = [cash + signed_value * (bar[key] - price) for key in ("high", "low")]
                upper.mark(max(marks))
                upper.mark(min(marks))
                close_equity += signed_value * (bar["close"] - price)
            upper.mark(close_equity)
            close.mark(close_equity)
        days[date] = cash - prior_cash

    n = len(entries)
    return {
        "n": n, "net": cash, "expectancy": cash / n if n else 0.0,
        "drawdown_upper": upper.maximum, "drawdown_close": close.maximum, "days": days,
    }
