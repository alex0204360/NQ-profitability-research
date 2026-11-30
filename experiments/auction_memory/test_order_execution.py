import unittest

from experiments.auction_memory.order_execution import entry, marked_book


def session(date="2026-11-23"):
    return [
        {"date": date, "minute": minute, "open": 100, "high": 100,
         "low": 100, "close": 100, "volume": 1}
        for minute in range(570, 960)
    ]


def set_bar(day, minute, opening, *, high=None, low=None, close=None):
    day[minute - 570].update(
        open=opening, high=opening if high is None else high,
        low=opening if low is None else low, close=opening if close is None else close,
    )


def mirror(day):
    return [
        {**b, "open": 200 - b["open"], "high": 200 - b["low"],
         "low": 200 - b["high"], "close": 200 - b["close"]}
        for b in day
    ]


def trade(day, side, entry_minute, entry_price, exit_minute, reason):
    return {
        "date": day[0]["date"], "side": side, "entry_minute": entry_minute,
        "entry_price": entry_price, "exit_minute": exit_minute,
        "exit_price": day[exit_minute - 570]["open"], "reason": reason,
    }


class OrderTests(unittest.TestCase):
    def test_market_defer_and_static_timeout_arrival_prices(self):
        day = session()
        set_bar(day, 601, 101)
        set_bar(day, 602, 102)
        set_bar(day, 605, 105)
        set_bar(day, 606, 106)
        for delay in (0, 1):
            for policy, minute, reason in [
                ("immediate", 601 + delay, "market"),
                ("defer", 605 + delay, "defer"),
                ("static", 605 + delay, "timeout"),
            ]:
                fill = entry(day, 30, 1, 5, delay, 2, policy)
                self.assertEqual((fill["minute"], fill["price"], fill["reason"]), (minute, minute - 500, reason))
                self.assertFalse(fill["cancel_requested"])
                self.assertEqual(fill["limit"], 99.25 if policy == "static" else None)

    def test_sides_round_outward_and_require_full_trade_through(self):
        day = session()
        set_bar(day, 601, 100, low=99)
        set_bar(day, 602, 100, low=98.75)
        set_bar(day, 603, 98.25)
        for side, bars in ((1, day), (-1, mirror(day))):
            with self.subTest(side=side):
                two = entry(bars, 30, side, 5, 0, 2, "static")
                self.assertEqual((two["minute"], two["reason"], two["price"], two["limit"]),
                                 (602, "limit_intrabar", 100 - 0.75 * side, 100 - 0.75 * side))
                four = entry(bars, 30, side, 5, 0, 4, "static")
                self.assertEqual((four["minute"], four["reason"], four["price"], four["limit"]),
                                 (603, "limit_open", 100 - 1.75 * side, 100 - 0.75 * side))

    def test_gap_inside_queue_buffer_never_books_outside_the_bar(self):
        day = session()
        set_bar(day, 601, 99, low=98.5, close=98.75)
        for side,bars in ((1,day),(-1,mirror(day))):
            fill = entry(bars,30,side,5,0,2,"static")
            self.assertEqual(fill["price"],100-side)
            self.assertEqual(fill["reason"],"limit_intrabar")

    def test_cancel_takes_priority_at_effective_open(self):
        day = session()
        set_bar(day, 601, 100, high=104, close=104)
        set_bar(day, 602, 98)
        for side, bars in ((1, day), (-1, mirror(day))):
            fill = entry(bars, 30, side, 8, 0, 2, "deadline")
            self.assertEqual((fill["minute"], fill["reason"], fill["price"], fill["cancel_requested"]),
                             (602, "cancel", 100 - 2 * side, True))

    def test_delayed_cancel_still_allows_intervening_limit_fill(self):
        day = session()
        set_bar(day, 602, 100, high=104, close=104)
        set_bar(day, 603, 100, low=98.5)
        set_bar(day, 604, 95)
        early = entry(day, 30, 1, 8, 1, 2, "deadline")
        self.assertEqual((early["minute"], early["price"], early["reason"], early["cancel_requested"]),
                         (603, 99, "limit_intrabar", True))
        cancelled = entry(day, 30, 1, 8, 1, 4, "deadline")
        self.assertEqual((cancelled["minute"], cancelled["price"], cancelled["reason"], cancelled["cancel_requested"]),
                         (604, 95, "cancel", True))

    def test_cancel_at_fallback_and_no_cancellation_after_last_live_bar(self):
        day = session()
        set_bar(day, 604, 100, high=103, close=103)
        fill = entry(day, 30, 1, 8, 1, 2, "deadline")
        self.assertEqual((fill["minute"], fill["reason"], fill["cancel_requested"]), (606, "cancel", True))
        set_bar(day, 604, 100)
        set_bar(day, 605, 100, high=103, close=103)
        fill = entry(day, 30, 1, 8, 1, 2, "deadline")
        self.assertEqual((fill["minute"], fill["reason"], fill["cancel_requested"]), (606, "timeout", False))

    def test_entry_window_rejects_clock_gap(self):
        day = session()
        day[34]["minute"] += 1
        with self.assertRaisesRegex(ValueError, "nonconsecutive"):
            entry(day, 30, 1, 8, 0, 2, "static")


class MarkedBookTests(unittest.TestCase):
    def test_full_entry_extremes_exit_open_and_cross_session_equity(self):
        first = session()
        set_bar(first, 601, 100, high=104, low=99, close=102)
        set_bar(first, 602, 101, high=200, low=50)
        second = session("2026-11-24")
        set_bar(second, 601, 104, high=105, low=101, close=104)
        set_bar(second, 602, 101)
        trades = [
            trade(first, 1, 601, 100, 602, "market"),
            trade(second, -1, 601, 102, 602, "limit_intrabar"),
        ]
        book = marked_book(first + second, trades, fee=6)
        self.assertEqual(book, {
            "n": 2, "net": -8, "expectancy": -4, "drawdown_upper": 18,
            "drawdown_close": 12, "days": {"2026-11-23": -4, "2026-11-24": -4},
        })
        stressed = marked_book(first + second, trades, fee=9)
        self.assertEqual(stressed["net"], -14)
        self.assertEqual(stressed["drawdown_upper"], 21)

    def test_exit_and_next_entry_at_same_open_sequence_fees(self):
        day = session()
        set_bar(day, 602, 104, high=105, low=103)
        set_bar(day, 603, 102)
        trades = [
            trade(day, 1, 601, 100, 602, "market"),
            trade(day, -1, 602, 104, 603, "market"),
        ]
        book = marked_book(day, trades, fee=6)
        self.assertEqual((book["net"], book["drawdown_upper"], book["drawdown_close"]), (0, 8, 3))

    def test_invalid_clock_fill_overlap_and_session_are_rejected(self):
        day = session()
        valid = trade(day, 1, 601, 100, 603, "market")
        for invalid in (
            {**valid, "entry_minute": 601.0}, {**valid, "entry_price": 99},
            {**valid, "exit_price": 99}, {**valid, "exit_minute": 960},
            {**valid, "reason": "unknown"}, {**valid, "date": "2026-11-24"},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                marked_book(day, [invalid], fee=6)
        with self.assertRaisesRegex(ValueError, "overlapping"):
            marked_book(day, [valid, trade(day, -1, 602, 100, 605, "market")], fee=6)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            marked_book(day[:-1], [], fee=6)


if __name__ == "__main__":
    unittest.main()
