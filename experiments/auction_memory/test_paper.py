import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

if __package__:
    from .engine import simulate
    from .neuron import AuctionMemory
    from .paper import FeedError, PaperReplay, main
else:
    from engine import simulate
    from neuron import AuctionMemory
    from paper import FeedError, PaperReplay, main


def session(day="2026-11-23", side=1):
    bars = [
        {"date": day, "minute": minute, "open": 100, "high": 100,
         "low": 100, "close": 100, "volume": 10.0}
        for minute in range(570, 960)
    ]
    for minute, offset in ((590, 2), (592, 1), (593, 2), (604, 4), (605, 6)):
        price = 100 + offset * side
        bars[minute - 570].update(open=price, high=price, low=price, close=price)
    escape = bars[20]
    escape.update(open=100, high=max(100, escape["close"]), low=min(100, escape["close"]))
    return bars


class PaperTests(unittest.TestCase):
    def test_streaming_prefix_emits_actionable_intent_before_fill(self):
        bars = session()
        replay = PaperReplay(delay=1)
        self.assertFalse(any(replay.step(bar) for bar in bars[:21]))
        intent, = replay.step(bars[21])
        self.assertEqual(intent, {
            "mode": "research_only", "event": "entry_intent", "date": "2026-11-23",
            "side": 1, "signal_minute": 591, "entry_minute": 593, "exit_minute": 605,
            "quantity": 1, "round_trip_cost": 6,
        })
        self.assertEqual(replay.step(bars[22]), [])
        fill, = replay.step(bars[23])
        self.assertEqual((fill["event"], fill["entry_price"], fill["entry_fee"]),
                         ("paper_entry_fill", 102, 3))
        self.assertFalse(any(replay.step(bar) for bar in bars[24:35]))
        exit_event, = replay.step(bars[35])
        self.assertEqual((exit_event["event"], exit_event["trade"]["pnl"]), ("paper_exit", 2))
        replay.finish()

    def test_matches_batch_engine_for_both_directions_and_settings(self):
        bars = session() + session("2026-11-24", side=-1)
        memory = AuctionMemory()
        signals = [-memory.step(bar)["reject"] for bar in bars]
        for delay in (0, 1):
            for cost in (3, 6, 9):
                with self.subTest(delay=delay, cost=cost):
                    replay = PaperReplay(delay, cost)
                    events = [event for bar in bars for event in replay.step(bar)]
                    replay.finish()
                    exits = [event for event in events if event["event"] == "paper_exit"]
                    batch = simulate(bars, signals, delay, cost)
                    self.assertEqual([trade["side"] for trade in batch["trades"]], [1, -1])
                    self.assertEqual([event["trade"] for event in exits], batch["trades"])
                    self.assertEqual(exits[-1]["cumulative_pnl"], batch["summary"]["net"])

    def test_halts_on_midday_start_gap_and_incomplete_date_roll(self):
        bars = session()
        with self.assertRaisesRegex(FeedError, "09:30"):
            PaperReplay().step(bars[1])
        for missing_or_duplicate in [bars[23], bars[21], session("2026-11-24")[0]]:
            replay = PaperReplay()
            for bar in bars[:22]:
                replay.step(bar)
            with self.assertRaisesRegex(FeedError, "next"):
                replay.step(missing_or_duplicate)
            with self.assertRaisesRegex(FeedError, "closed"):
                replay.step(bars[22])

    def test_halts_on_malformed_bar(self):
        bar = session()[0]
        for changes in (
            {"date": "20261123"}, {"minute": 570.0}, {"minute": 569},
            {"open": 100.1}, {"high": float("inf")}, {"close": 101},
            {"low": True}, {"volume": -1}, {"volume": 2.5},
        ):
            with self.subTest(changes=changes), self.assertRaises(FeedError):
                PaperReplay().step({**bar, **changes})

    def test_cli_fails_if_eof_with_intent_or_position(self):
        bars = session()
        for length in (22, 23):
            with self.subTest(length=length):
                stdout, stderr = io.StringIO(), io.StringIO()
                data = "\n".join(map(json.dumps, bars[:length]))
                with patch("sys.stdin", io.StringIO(data)), redirect_stdout(stdout), redirect_stderr(stderr):
                    self.assertEqual(main([]), 1)
                self.assertIn("stream ended with a pending entry or open modeled position", stderr.getvalue())
                self.assertEqual(json.loads(stdout.getvalue().splitlines()[0])["event"], "entry_intent")


if __name__ == "__main__":
    unittest.main()
