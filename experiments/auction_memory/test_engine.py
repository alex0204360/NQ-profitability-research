import unittest

from engine import simulate


def session(date="2026-11-23"):
    return [
        {"date": date, "minute": minute, "open": 100, "high": 100,
         "low": 100, "close": 100, "volume": 1}
        for minute in range(570, 960)
    ]


def change(bars, minute, opening, high=None, low=None, close=None):
    bars[minute - 570].update(
        open=opening, high=opening if high is None else high,
        low=opening if low is None else low, close=opening if close is None else close,
    )


def pulse(minute, *others):
    signals = [0] * 390
    signals[minute - 570] = 1
    for extra in others:
        signals[extra - 570] = -1
    return signals


class ReplayTest(unittest.TestCase):
    def test_fill_delay_cost_and_exit_bar_signal(self):
        bars = session()
        change(bars, 593, 110)
        change(bars, 605, 120)
        change(bars, 608, 130)
        change(bars, 620, 122)
        result = simulate(bars, pulse(590, 591, 593, 604, 605), delay=2, cost=2)
        trades = result["trades"]
        self.assertEqual([(t["signal_minute"], t["entry_minute"], t["exit_minute"])
                          for t in trades], [(590, 593, 605), (605, 608, 620)])
        self.assertEqual([t["pnl"] for t in trades], [18, 14])
        self.assertEqual(result["summary"]["net"], 32)
        self.assertEqual(result["summary"]["expectancy"], 16)

    def test_intrabar_upper_and_exit_gap(self):
        bars = session()
        change(bars, 591, 100, high=106, low=97, close=103)
        for minute in range(592, 603):
            change(bars, minute, 103)
        change(bars, 603, 101, high=200, low=10, close=170)
        result = simulate(bars, pulse(590), cost=2)
        self.assertEqual(result["summary"]["drawdown_upper"], 18)
        self.assertEqual(result["summary"]["drawdown_close"], 5)
        self.assertEqual(result["daily"][0]["pnl"], 0)

    def test_marks_fees_at_each_side(self):
        bars = session()
        change(bars, 591, 99, high=100, close=100)
        for minute in range(592, 603):
            change(bars, minute, 100)
        change(bars, 603, 99)
        result = simulate(bars, pulse(590), cost=4)
        self.assertEqual(result["summary"]["drawdown_upper"], 4)
        self.assertEqual(result["summary"]["drawdown_close"], 4)

    def test_short_drawdown_uses_favorable_low_then_adverse_high(self):
        bars = session()
        change(bars, 591, 100, high=101, low=98)
        signals = pulse(590)
        signals[20] = -1
        result = simulate(bars, signals, cost=0)
        self.assertEqual(result["summary"]["drawdown_upper"], 6)
        self.assertEqual(result["summary"]["drawdown_close"], 0)

    def test_panel_peaks_cross_sessions(self):
        first = session()
        second = session("2026-11-24")
        change(first, 603, 102)
        change(second, 603, 97)
        third = session("2026-11-25")
        change(third, 603, 98)
        result = simulate(first + second + third, pulse(590) * 3, cost=0)
        self.assertEqual([day["pnl"] for day in result["daily"]], [4, -6, -4])
        self.assertEqual(result["summary"]["drawdown_upper"], 10)
        self.assertEqual(result["summary"]["drawdown_close"], 10)

    def test_scheduled_exits_preserve_matched_entries_and_remark_risk(self):
        bars = session()
        change(bars, 593, 100, high=102, low=99)
        change(bars, 594, 101, high=101, low=95, close=95)
        change(bars, 613, 100, high=101, low=99)
        change(bars, 615, 102, high=103, low=80)
        signals = pulse(590, 610)
        original = simulate(bars, signals, delay=2, cost=2)
        shortened = simulate(bars, signals, delay=2, cost=2, exit_schedule={
            (bars[0]["date"], 590): 594, (bars[0]["date"], 610): 615,
        })
        fields = ("signal_minute", "entry_minute", "side", "entry_price")
        self.assertEqual(
            [tuple(t[field] for field in fields) for t in original["trades"]],
            [tuple(t[field] for field in fields) for t in shortened["trades"]],
        )
        self.assertEqual([t["exit_minute"] for t in shortened["trades"]], [594, 615])
        self.assertEqual([t["pnl"] for t in shortened["trades"]], [0, -6])
        self.assertEqual(shortened["summary"]["drawdown_upper"], 9)
        self.assertEqual(shortened["summary"]["drawdown_close"], 6)
        self.assertGreater(original["summary"]["drawdown_upper"], 9)

    def test_scheduled_exit_must_follow_entry_and_fit_original_window(self):
        bars = session()
        for exit_minute in (590, 591, 604, 592.0, None):
            with self.subTest(exit_minute=exit_minute), self.assertRaisesRegex(ValueError, "invalid scheduled exit"):
                simulate(bars, pulse(590), exit_schedule={(bars[0]["date"], 590): exit_minute})

    def test_signal_window_and_exact_session_minutes(self):
        bars = session()
        result = simulate(bars, pulse(942, 589, 943), delay=3)
        self.assertEqual([t["exit_minute"] for t in result["trades"]], [958])
        self.assertEqual(simulate(bars, pulse(942), delay=4)["summary"]["n"], 0)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            simulate(bars[:20] + bars[21:], [0] * 389)
        bars[21]["minute"] = 590
        with self.assertRaisesRegex(ValueError, "unordered"):
            simulate(bars, [0] * 390)


if __name__ == "__main__":
    unittest.main()
