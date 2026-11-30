"""Deterministic single-MNQ execution from completed minute bars."""

from dataclasses import dataclass
from math import isfinite


SESSION_OPEN = 9 * 60 + 30
SESSION_END = 16 * 60
SIGNAL_START = 9 * 60 + 50
SIGNAL_END = 15 * 60 + 42
LAST_EXIT = 15 * 60 + 58
HOLD_MINUTES = 12
POINT_VALUE = 2.0


@dataclass
class Drawdown:
    peak: float = 0.0
    maximum: float = 0.0

    def mark(self, equity):
        self.peak = max(self.peak, equity)
        self.maximum = max(self.maximum, self.peak - equity)


def _sessions(bars):
    """Validate all sessions before any orders can be replayed."""
    session_length = SESSION_END - SESSION_OPEN
    previous_date = None
    sessions = []
    for start in range(0, len(bars), session_length):
        stop = start + session_length
        date = bars[start]["date"]
        if previous_date is not None and date <= previous_date:
            raise ValueError(f"sessions must be in chronological order: {date}")
        if stop > len(bars) or any(
            bar["date"] != date or bar["minute"] != minute
            for minute, bar in enumerate(bars[start:stop], SESSION_OPEN)
        ):
            raise ValueError(f"incomplete or unordered regular session: {date}")
        sessions.append((date, start, stop))
        previous_date = date
    return sessions


def simulate(bars, signals, delay=0, cost=6.0, exit_schedule=None,
             signal_window=(SIGNAL_START, SIGNAL_END), hold_minutes=HOLD_MINUTES):
    """Replay aligned signed entry pulses and return trades, daily P&L, and risk.

    Delay is the number of additional minutes before the next-open fill. It
    moves both fill times equally. Cost is the round-trip dollar charge.
    An exit schedule keyed by (date, signal minute) may shorten a filled
    trade's hold to a specified open after entry.
    Drawdowns are positive dollar magnitudes. Close drawdown samples marked
    equity at each close. The upper bound includes opens and fills and assumes
    the more favorable equity extreme occurred before the adverse extreme.
    """
    if not isinstance(delay, int) or delay < 0:
        raise ValueError("delay must be a nonnegative integer")
    if not isfinite(cost) or cost < 0:
        raise ValueError("cost must be finite and nonnegative")
    if len(bars) != len(signals) or any(signal not in (-1, 0, 1) for signal in signals):
        raise ValueError("signals must contain one signed pulse per bar")
    if type(hold_minutes) is not int or hold_minutes < 1:
        raise ValueError("hold_minutes must be a positive integer")
    first_signal, last_signal = signal_window
    if not SESSION_OPEN <= first_signal <= last_signal < SESSION_END:
        raise ValueError("invalid regular-session signal window")
    sessions = _sessions(bars)
    fee = cost / 2
    cash = 0.0
    trades = []
    daily = []
    panel_upper = Drawdown()
    panel_close = Drawdown()

    for date, start, stop in sessions:
        opening_cash = cash
        opening_trade_count = len(trades)
        day_upper = Drawdown(peak=cash)
        day_close = Drawdown(peak=cash)
        pending = None
        position = None

        for index in range(start, stop):
            bar = bars[index]
            minute = bar["minute"]
            opening_equity = cash
            intrabar_exposure = position is not None
            if position is not None:
                gross = (bar["open"] - entry_price) * signed_value
                opening_equity += gross
                if minute == exit_minute:
                    cash = opening_equity - fee
                    trades.append({
                        **position,
                        "exit_minute": minute,
                        "exit_price": bar["open"],
                        "gross": gross,
                        "cost": cost,
                        "pnl": gross - cost,
                    })
                    position = None

            if pending is not None and minute == pending["entry_minute"]:
                cash -= fee
                entry_price = bar["open"]
                position = {**pending, "entry_price": entry_price}
                signed_value = position["side"] * POINT_VALUE
                exit_minute = minute + hold_minutes
                if exit_schedule is not None:
                    key = (date, position["signal_minute"])
                    exit_minute = exit_schedule.get(key, exit_minute)
                    if type(exit_minute) is not int or not minute < exit_minute <= minute + hold_minutes:
                        raise ValueError(f"invalid scheduled exit for {key}: {exit_minute}")
                pending = None
                intrabar_exposure = True

            if intrabar_exposure:
                close_equity = cash
                intrabar_marks = [opening_equity]
                if position is None or minute == position["entry_minute"]:
                    intrabar_marks.append(cash)
                if position is not None:
                    high_equity = cash + (bar["high"] - entry_price) * signed_value
                    low_equity = cash + (bar["low"] - entry_price) * signed_value
                    close_equity += (bar["close"] - entry_price) * signed_value
                    intrabar_marks.extend((max(high_equity, low_equity), min(high_equity, low_equity)))
                intrabar_marks.append(close_equity)
                for equity in intrabar_marks:
                    panel_upper.mark(equity)
                    day_upper.mark(equity)
                panel_close.mark(close_equity)
                day_close.mark(close_equity)

            signal = signals[index]
            fill_minute = minute + 1 + delay
            if (signal and position is None and pending is None
                    and first_signal <= minute <= last_signal
                    and fill_minute + hold_minutes <= LAST_EXIT):
                pending = {
                    "date": date,
                    "side": signal,
                    "signal_minute": minute,
                    "entry_minute": fill_minute,
                }

        daily.append({
            "date": date,
            "pnl": cash - opening_cash,
            "n": len(trades) - opening_trade_count,
            "drawdown_upper": day_upper.maximum,
            "drawdown_close": day_close.maximum,
        })

    return {
        "trades": trades,
        "daily": daily,
        "summary": {
            "n": len(trades),
            "net": cash,
            "expectancy": cash / len(trades) if trades else 0.0,
            "drawdown_upper": panel_upper.maximum,
            "drawdown_close": panel_close.maximum,
        },
    }
