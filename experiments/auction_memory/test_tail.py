from contextlib import redirect_stderr, redirect_stdout
from datetime import date, timedelta
import gzip
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from experiments.auction_memory.paper import FeedError
from experiments.auction_memory.tail_observer import MAX_STATE_BYTES, TailObserver, main


def session(offset, spike=133):
    day = (date(2026, 1, 5) + timedelta(days=offset)).isoformat()
    return [
        {
            "date": day, "minute": minute, "open": 100,
            "high": spike if minute == 601 else 100, "low": 100,
            "close": 100, "volume": 20,
        }
        for minute in range(570, 960)
    ]


def train(observer, count):
    return [event for offset in range(count) for bar in session(offset) for event in observer.step(bar)]


class TailTests(unittest.TestCase):
    def test_warmup_and_fee_breach_tie_at_next_open(self):
        observer = TailObserver()
        self.assertEqual(train(observer, 10), [])
        bars = session(10)
        self.assertFalse(any(observer.step(bar) for bar in bars[:30]))
        forecasts = observer.step(bars[30])
        self.assertEqual([(row["delay"], row["cost"]) for row in forecasts],
                         [(delay, cost) for delay in (0, 1) for cost in (3, 6, 9)])
        self.assertEqual([row["prior_dates"] for row in forecasts], [5] * 6)
        self.assertEqual([row["flat"] for row in forecasts],
                         [1 / 292, 1 / 292, 6 / 292, 1 / 292, 1 / 292, 1 / 292])
        self.assertEqual([row["first_exposed_minute_et"] for row in forecasts], [601] * 3 + [602] * 3)
        self.assertEqual([row["last_exposed_minute_et"] for row in forecasts], [612] * 3 + [613] * 3)
        self.assertTrue(all(0 < row[field] < 1 for row in forecasts
                            for field in ("phase", "flat", "local", "atr")))

    def test_unseen_suffix_cannot_change_issued_probabilities(self):
        first, second = TailObserver(), TailObserver()
        train(first, 10)
        train(second, 10)
        quiet, volatile = session(10, spike=100), session(10, spike=160)
        for a, b in zip(quiet[:31], volatile[:31]):
            self.assertEqual(first.step(a), second.step(b))
        for a, b in zip(quiet[31:-1], volatile[31:-1]):
            first.step(a)
            second.step(b)
        self.assertEqual(len(first.memories[0].dates), 5)
        self.assertEqual(first.memories[0].sorted, second.memories[0].sorted)
        first.step(quiet[-1])
        second.step(volatile[-1])
        self.assertEqual(len(first.memories[0].dates), 6)
        self.assertNotEqual(first.memories[0].sorted["flat"], second.memories[0].sorted["flat"])

    def test_trailing_memory_is_capped_at_twenty_forecast_days(self):
        observer = TailObserver()
        train(observer, 26)
        outputs = []
        for bar in session(26)[:31]:
            outputs.extend(observer.step(bar))
        self.assertEqual({row["prior_dates"] for row in outputs}, {20})
        self.assertEqual(len(observer.memories[0].sorted["flat"]), 20 * 29 * 2)

    def test_gaps_halt_and_incomplete_sessions_never_update(self):
        bars = session(0)
        observer = TailObserver()
        observer.step(bars[0])
        with self.assertRaisesRegex(FeedError, "next regular-session minute"):
            observer.step(bars[2])
        with self.assertRaisesRegex(FeedError, "closed"):
            observer.step(bars[1])
        observer = TailObserver()
        for bar in bars[:-1]:
            observer.step(bar)
        with self.assertRaisesRegex(FeedError, "ended before"):
            observer.finish()
        self.assertEqual(observer.phase.days, 0)
        self.assertEqual(len(observer.memories[0].dates), 0)

    def test_cli_streams_only_research_probabilities(self):
        data = "\n".join(json.dumps(bar) for offset in range(11) for bar in session(offset))
        output = io.StringIO()
        with patch("sys.stdin", io.StringIO(data)), redirect_stdout(output):
            self.assertEqual(main([]), 0)
        rows = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(len(rows), 29 * 6)
        self.assertEqual({row["mode"] for row in rows}, {"research_only"})
        self.assertEqual({row["event"] for row in rows}, {"adverse_mark_probability"})
        self.assertEqual({row["threshold_usd"] for row in rows}, {75})
        self.assertFalse(any("breaches" in row for row in rows))
        with patch("sys.stdin", io.StringIO("{bad json")), redirect_stderr(io.StringIO()):
            self.assertEqual(main([]), 1)

    def test_checkpoint_restores_predictions_exactly_across_eviction(self):
        continuous = TailObserver()
        train(continuous, 26)
        resumed = TailObserver()
        state = json.loads(json.dumps(continuous.checkpoint()))
        resumed.restore(state)
        self.assertEqual(resumed.checkpoint(), state)
        for bar in session(26, spike=140) + session(27, spike=120):
            self.assertEqual(resumed.step(bar), continuous.step(bar))
        self.assertEqual(resumed.checkpoint(), continuous.checkpoint())
        with self.assertRaisesRegex(FeedError, "later date"):
            resumed.step(session(27)[0])

    def test_corrupt_buckets_and_partial_state_are_rejected(self):
        observer = TailObserver()
        train(observer, 10)
        valid = observer.checkpoint()
        for mutation in (
            lambda state: state.update(version=2),
            lambda state: state.update(pending_targets=1),
            lambda state: state["delay_buckets"]["0"].pop(),
            lambda state: state["delay_buckets"]["0"][0]["ratios"]["flat"].pop(),
            lambda state: state["delay_buckets"]["0"][0]["ratios"]["flat"].__setitem__(0, float("inf")),
            lambda state: state["delay_buckets"]["0"][0].update(date="2026-01-05"),
        ):
            corrupt = json.loads(json.dumps(valid))
            mutation(corrupt)
            with self.assertRaises(FeedError):
                observer.restore(corrupt)
            self.assertEqual(observer.checkpoint(), valid)
        observer.step(session(10)[0])
        with self.assertRaisesRegex(FeedError, "boundary"):
            observer.checkpoint()
        with self.assertRaisesRegex(FeedError, "boundary"):
            observer.restore(valid)

    def test_cli_truncated_overlong_and_partial_inputs_preserve_saved_checkpoint(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "tail.json.gz"
            data = "\n".join(map(json.dumps, session(0)))
            with patch("sys.stdin", io.StringIO(data)):
                self.assertEqual(main(["--save-state", str(path)]), 0)
            first = path.read_bytes()
            args = ["--load-state", str(path), "--save-state", str(path)]
            with patch("sys.stdin", io.StringIO(json.dumps(session(1)[0]))), redirect_stderr(io.StringIO()):
                self.assertEqual(main(args), 1)
            self.assertEqual(path.read_bytes(), first)
            for corrupt in (first[:-8], gzip.compress(b" " * (MAX_STATE_BYTES + 1))):
                path.write_bytes(corrupt)
                with patch("sys.stdin", io.StringIO()), redirect_stderr(io.StringIO()):
                    self.assertEqual(main(args), 1)
                self.assertEqual(path.read_bytes(), corrupt)


if __name__ == "__main__":
    unittest.main()
