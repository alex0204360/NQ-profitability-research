import io
import json
from math import log
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from experiments.auction_memory.adaptive import PayoffMemory, PhaseScale
from experiments.auction_memory.neuron import AuctionMemory
from experiments.auction_memory.paper import FeedError
from experiments.auction_memory.range_observer import RangeObserver, main
from experiments.auction_memory.return_memory import ReturnMemory


def bar(minute, close=100, high=None, low=None, volume=16, date="2026-11-16"):
    return {
        "date": date, "minute": minute, "open": close, "close": close,
        "high": close if high is None else high,
        "low": close if low is None else low, "volume": volume,
    }


def excursion():
    prefix = [bar(minute, high=100.5, low=99.5) for minute in range(570, 590)]
    prefix.extend([
        bar(590, 102, high=102, low=100),
        bar(591, 103),
        bar(592, 102.5),
        bar(593, 100),
    ])
    return prefix


def mirrored(original):
    return {
        **original, "open": 200 - original["open"], "close": 200 - original["close"],
        "high": 200 - original["low"], "low": 200 - original["high"],
    }


def session(day, hot=False):
    date = f"2026-11-{day:02}"
    bars = [bar(minute, high=102 if hot else 101, date=date) for minute in range(570, 960)]
    bars[31]["high"] = 106 if hot else 103
    bars[43]["high"] = 116 if hot else 108
    return bars


class AuctionTests(unittest.TestCase):
    def test_reflection_and_price_volume_unit_equivalence(self):
        bars = excursion()
        scaled = [
            {**b, **{key: 2 * b[key] for key in ("open", "high", "low", "close")},
             "volume": 8 * b["volume"]}
            for b in bars
        ]
        for cls in (AuctionMemory, ReturnMemory):
            originals = list(map(cls().step, bars))
            reflected = list(map(cls().step, map(mirrored, bars)))
            scaled_traces = list(map(cls().step, scaled))
            self.assertEqual(originals[20]["escape"], 1)
            self.assertEqual(originals[-1]["reject"], -1)
            for ordinary, mirror, scale in zip(originals, reflected, scaled_traces):
                for key in ordinary:
                    if key in ("escape", "accept", "reject", "side", "retain", "solvent", "body_fade"):
                        self.assertEqual(mirror[key], -ordinary[key])
                    elif key == "anchor" and ordinary[key] is not None:
                        self.assertAlmostEqual(mirror[key], 200 - ordinary[key])
                    else:
                        self.assertEqual(mirror[key], ordinary[key])
                    multiplier = 2 if key in ("anchor", "width") and ordinary[key] is not None else 1
                    self.assertEqual(scale[key], ordinary[key] if multiplier == 1 else 2 * ordinary[key])

    def test_prefix_survives_unseen_suffix_and_latches_reset(self):
        bars = excursion()
        for cls in (AuctionMemory, ReturnMemory):
            prefix = list(map(cls().step, bars[:21]))
            altered_future = bars[:21] + [bar(591, 50), bar(592, 60)]
            self.assertEqual(list(map(cls().step, altered_future))[:21], prefix)
            for restart in (bar(592), bar(591, date="2026-11-17")):
                instance = cls()
                for item in bars[:21]:
                    instance.step(item)
                self.assertEqual(instance.step(restart), cls().step(restart))

    def test_equal_volume_charge_telescopes_to_displacement(self):
        traces = list(map(ReturnMemory().step, excursion()))
        reducing = traces[22]
        self.assertGreater(reducing["outward"], 0)
        self.assertGreater(reducing["inward"], 0)
        for trace in traces[20:]:
            self.assertAlmostEqual(trace["balance"], trace["distance"])
        self.assertEqual(traces[-1]["retain"], 1)
        self.assertEqual(traces[-1]["solvent"], 0)

    def test_equal_volume_matches_volume_blind_control(self):
        bars = excursion()
        unweighted = list(map(AuctionMemory(volume=False).step, bars))
        self.assertEqual(list(map(AuctionMemory().step, bars)), unweighted)
        uneven = [{**b, "volume": b["volume"] + i} for i, b in enumerate(bars)]
        self.assertEqual(list(map(AuctionMemory(volume=False).step, uneven)), unweighted)


class PriorSessionTests(unittest.TestCase):
    def test_phase_cold_start_clock_offset_and_prefix_causality(self):
        model = PhaseScale()
        for day in range(16, 21):
            bars = session(day)
            for b in bars[:31]:
                model.observe(b)
            self.assertIsNone(model.predict(0))
            model.finish(bars)

        for b in session(21, hot=True)[:30]:
            model.observe(b)
        self.assertIsNone(model.predict(0))
        model.observe(session(21, hot=True)[30])
        first, second = model.predict(0), model.predict(1)
        self.assertAlmostEqual(first["clock"], log(3))
        self.assertAlmostEqual(second["clock"], log(8))
        self.assertAlmostEqual(first["local"], log(2))
        self.assertAlmostEqual(first["speed"], log(2))
        self.assertAlmostEqual(first["phase"], log(3) + 0.75 * log(2))
        self.assertAlmostEqual(second["phase"], log(8) + 0.75 * log(2))

    def test_phase_updates_templates_only_after_finish_with_seven_eighths_decay(self):
        model = PhaseScale()
        for day in range(16, 21):
            model.finish(session(day))
        current = session(21, hot=True)
        for b in current[:31]:
            model.observe(b)
        first = model.predict(0)
        for b in current[31:]:
            model.observe(b)
        self.assertEqual(first["clock"], log(3))
        self.assertEqual(model.span[600, 0], log(3))
        model.finish(current)
        for b in session(22)[:31]:
            model.observe(b)
        forecast = model.predict(0)
        self.assertAlmostEqual(forecast["clock"], (7 * log(3) + log(6)) / 8)
        self.assertAlmostEqual(forecast["speed"], -log(2) / 8)

    def test_payoff_cold_start_clipping_decay_and_strict_threshold(self):
        memory = PayoffMemory()
        self.assertEqual(memory.decide(1, 18), (0, 0))
        rewards = [10]
        self.assertEqual(memory.decide(1, 18), (0, 0))
        memory.finish(rewards)
        self.assertEqual(memory.decide(1, 18), (1, 72 / 5))
        self.assertEqual(memory.decide(-1, 11.25), (0, 9))
        self.assertEqual(memory.decide(-1, 18), (-1, 72 / 5))
        memory.finish([-10])
        self.assertEqual(memory.decide(1, 100), (0, -50 / 5.875))
        memory.finish([])
        self.assertAlmostEqual(memory.decide(-1, 100)[1], -43.75 / 5.640625)

    def test_range_stream_emits_both_dollar_forecasts_from_same_prefix(self):
        one = RangeObserver()
        two = RangeObserver()
        training = [b for day in range(16, 21) for b in session(day)]
        current = session(21, hot=True)
        for b in training + current[:30]:
            self.assertFalse(one.step(b))
            self.assertFalse(two.step(b))
        forecasts = one.step(current[30])
        independently = two.step(current[30])
        for replay, suffix in [(one, current[31:]), (two, session(21)[31:])]:
            for b in suffix:
                replay.step(b)
            replay.finish()
        self.assertEqual(forecasts, independently)
        self.assertEqual([x["first_exposed_minute_et"] for x in forecasts], [601, 602])
        self.assertEqual([x["last_exposed_minute_et"] for x in forecasts], [612, 613])
        self.assertAlmostEqual(forecasts[0]["estimated_combined_adverse_span_usd"], 6 * 2**0.75)
        self.assertAlmostEqual(forecasts[1]["estimated_combined_adverse_span_usd"], 16 * 2**0.75)
        with self.assertRaises(FeedError):
            RangeObserver().step(current[1])

    def test_range_cli_processes_complete_jsonl_feed(self):
        data = "\n".join(json.dumps(b) for day in range(16, 22) for b in session(day))
        out = io.StringIO()
        with patch("sys.stdin", io.StringIO(data)), redirect_stdout(out):
            self.assertEqual(main([]), 0)
        events = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(len(events), 58)
        self.assertEqual({event["mode"] for event in events}, {"research_only"})
        self.assertEqual(events[-1]["issue_minute_et"], 936)

    def test_range_halts_on_gaps_and_refuses_partial_session_updates(self):
        observer = RangeObserver()
        bars = session(16)
        observer.step(bars[0])
        with self.assertRaisesRegex(FeedError, "next regular-session minute"):
            observer.step(bars[2])
        with self.assertRaisesRegex(FeedError, "closed"):
            observer.step(bars[1])
        observer = RangeObserver()
        for b in bars[:-1]:
            observer.step(b)
        with self.assertRaisesRegex(FeedError, "ended before"):
            observer.finish()
        self.assertEqual(observer.model.days, 0)

    def test_checkpoint_roundtrip_recovers_predictions_and_enforces_next_date(self):
        continuous = RangeObserver()
        for day in range(16, 21):
            for b in session(day, hot=day % 2 == 0):
                continuous.step(b)
        state = json.loads(json.dumps(continuous.checkpoint()))
        resumed = RangeObserver()
        resumed.restore(state)
        self.assertEqual(resumed.checkpoint(), continuous.checkpoint())
        current = session(21)
        for b in current:
            self.assertEqual(resumed.step(b), continuous.step(b))
        self.assertEqual(resumed.checkpoint(), continuous.checkpoint())
        with self.assertRaisesRegex(FeedError, "later date"):
            resumed.step(current[0])

    def test_checkpoint_rejects_invalid_versions_grids_dates_values_and_timing(self):
        observer = RangeObserver()
        for b in session(16):
            observer.step(b)
        state = observer.checkpoint()
        minute = dict(state["minute"])
        del minute["570"]
        for malformed in (
            {**state, "version": 2}, {**state, "last_date": "20261116"},
            {**state, "days": True}, {**state, "days": 0}, {**state, "minute": minute},
            {**state, "minute": {**state["minute"], "570": float("nan")}},
            {**state, "span": {"0": state["span"]["0"]}},
            {**state, "span": {**state["span"], "1": {**state["span"]["1"], "601": 0.0}}},
        ):
            with self.subTest(field=[key for key in state if state[key] != malformed[key]]):
                with self.assertRaises(FeedError):
                    observer.restore(malformed)
                self.assertEqual(observer.checkpoint(), state)
        observer.step(session(17)[0])
        with self.assertRaisesRegex(FeedError, "boundary"):
            observer.checkpoint()
        with self.assertRaisesRegex(FeedError, "boundary"):
            observer.restore(state)

    def test_checkpoint_cli_saves_clean_input_and_preserves_file_after_failure(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            initial = "\n".join(map(json.dumps, session(16)))
            with patch("sys.stdin", io.StringIO(initial)):
                self.assertEqual(main(["--save-state", str(path)]), 0)
            completed = path.read_bytes()
            self.assertEqual(json.loads(completed)["days"], 1)
            args = ["--load-state", str(path), "--save-state", str(path)]
            incomplete = json.dumps(session(17)[0])
            with patch("sys.stdin", io.StringIO(incomplete)), redirect_stderr(io.StringIO()):
                self.assertEqual(main(args), 1)
            self.assertEqual(path.read_bytes(), completed)
            following = "\n".join(map(json.dumps, session(17)))
            with patch("sys.stdin", io.StringIO(following)):
                self.assertEqual(main(args), 0)
            self.assertEqual(json.loads(path.read_bytes())["days"], 2)


if __name__ == "__main__":
    unittest.main()
