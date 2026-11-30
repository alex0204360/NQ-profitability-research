"""Synthetic algebra, scaling and streaming-boundary checks for impulse_transfer."""
from __future__ import annotations

import json
import unittest
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from experiments.auction_memory.impulse_transfer import ImpulseTransfer


MATRIX_DIR = Path(__file__).resolve().parents[1] / "impulse_context"


def synthetic_bars(n: int = 28, *, price_factor: float = 1.0, day: str = "2024-01-02", start_minute: int = 570):
    """Deterministic quarter-tick OHLC with a down leg, retracement and range pulses."""
    close = []
    value = 5000.0
    for i in range(n):
        if i in (5, 6, 7, 18, 19):
            value -= 1.25
        elif i in (8, 20, 21, 22):
            value += 0.75
        else:
            value += (0.25 if i % 3 else -0.25)
        close.append(value * price_factor)
    rows = []
    for i, c in enumerate(close):
        previous = close[i - 1] if i else c
        op = previous
        pad_hi = (0.5 + (i % 3) * 0.25) * price_factor
        pad_lo = (0.25 + (i % 2) * 0.25) * price_factor
        high = max(op, c) + pad_hi
        low = min(op, c) - pad_lo
        rows.append({"date": day, "minute": start_minute + i,
                     "open": op, "high": high, "low": low, "close": c})
    return rows


def feature_for(rows: list[dict], position: int) -> tuple[np.ndarray, float]:
    """Literal replay.py input: 16 close differences and shifted rolling range."""
    cs = np.asarray([b["close"] for b in rows[:position + 1]], dtype=float)
    rr = np.asarray([b["high"] - b["low"] for b in rows[:position + 1]], dtype=float)
    scale = float(rr[position - 15:position - 1].mean())
    divisor = scale if scale > 0 else 1.0
    current = rows[position]
    vector = np.r_[np.diff(cs[position - 16:position + 1]),
                   current["high"] - current["close"],
                   current["close"] - current["low"]] / divisor
    return vector, scale


def literal_reduction(x: np.ndarray) -> dict[str, float]:
    """Independently written scalar interpretation of the frozen network algebra."""
    back_sum = 0.0
    for value in x[:14]:
        back_sum += float(value)
    background = back_sum / 7.0
    cum = 0.0
    overhead_total = 0.0
    absolute_total = 0.0
    for value in x[13::-1]:
        cum += float(value)
        overhead_total += max(0.0, -cum)
        absolute_total += abs(cum)
    overhead = overhead_total / 14.0
    roughness = absolute_total / 14.0
    up, down = float(x[14]), float(x[15])
    cap = 2.0 * max(0.0, min(up, down))
    base = up + down - background - abs(background) - float(x[16]) - 2.0
    raw = {
        "v06": base,
        "v08": base - overhead,
        "v09": base - 0.5 * roughness,
    }
    return {name: min(max(0.0, min(value, 1.0)), cap) for name, value in raw.items()}


def matrix_reduction(x: np.ndarray) -> dict[str, float]:
    result = {}
    for version in ("v06", "v08", "v09"):
        model = json.loads((MATRIX_DIR / f"{version}.json").read_text())
        a = x.astype(float)
        for layer in model["layers"]:
            w = np.asarray(layer["W"], dtype=float)
            b = np.asarray(layer["b"], dtype=float)
            a = np.maximum(w @ a + b, 0.0)
        out = model["output"]
        result[version] = float(np.asarray(out["W"], dtype=float) @ a + np.asarray(out["b"], dtype=float))
    return result


class ImpulseTransferTests(unittest.TestCase):
    def test_first_valid_prefix_zero_scale_fallback_and_matrix_algebra(self):
        flat = [{"date": "2024-01-02", "minute": 570 + i,
                 "open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0}
                for i in range(17)]
        evaluator = ImpulseTransfer()
        outputs = [evaluator.step(row) for row in flat]
        self.assertTrue(all(x is None for x in outputs[:16]))
        out = outputs[16]
        self.assertIsNotNone(out)
        assert out is not None
        self.assertEqual(out["position"], 16)
        self.assertEqual(out["scale"], 0.0)
        self.assertEqual((out["impulse"], out["overhead"], out["upper"]), (0.0, 0.0, 0.0))
        self.assertEqual((out["v06"], out["v08"], out["v09"]), (0.0, 0.0, 0.0))

        rows = synthetic_bars()
        evaluator = ImpulseTransfer()
        observed = [evaluator.step(row) for row in rows]
        for position in range(16, len(rows)):
            actual = observed[position]
            self.assertIsNotNone(actual)
            assert actual is not None
            x, scale = feature_for(rows, position)
            closed = literal_reduction(x)
            matrices = matrix_reduction(x)
            for version in ("v06", "v08", "v09"):
                self.assertAlmostEqual(matrices[version], closed[version], places=12)
                self.assertAlmostEqual(actual[version], closed[version] * scale, places=11)
            self.assertAlmostEqual(actual["scale"], scale, places=12)
            self.assertAlmostEqual(actual["impulse"], x[14] + x[15], places=12)
            self.assertAlmostEqual(actual["upper"], x[16], places=12)

    def test_price_scaling_preserves_normalized_inputs_and_scales_points(self):
        base_rows = synthetic_bars(n=24, price_factor=1.0)
        doubled_rows = synthetic_bars(n=24, price_factor=2.0)
        base_eval, doubled_eval = ImpulseTransfer(), ImpulseTransfer()
        for base, doubled in zip(base_rows, doubled_rows):
            a = base_eval.step(base)
            b = doubled_eval.step(doubled)
            if a is None:
                self.assertIsNone(b)
                continue
            assert b is not None
            self.assertAlmostEqual(b["scale"], 2 * a["scale"], places=11)
            for field in ("impulse", "overhead", "upper"):
                self.assertAlmostEqual(b[field], a[field], places=11)
            for version in ("v06", "v08", "v09"):
                self.assertAlmostEqual(b[version], 2 * a[version], places=10)

    def test_downside_gap_resets_history_and_requires_new_prefix(self):
        first = synthetic_bars(n=20)
        evaluator = ImpulseTransfer()
        first_outputs = [evaluator.step(row) for row in first]
        self.assertTrue(any(row is not None for row in first_outputs))
        # A large downward price gap with one missing minute starts a clean segment.
        gap_start = first[-1]["minute"] + 2
        new_rows = synthetic_bars(n=17, day="2024-01-02", start_minute=gap_start)
        shifted = []
        for i, row in enumerate(new_rows):
            delta = -100.0
            shifted.append({**row, "open": row["open"] + delta,
                            "high": row["high"] + delta, "low": row["low"] + delta,
                            "close": row["close"] + delta})
        outputs = [evaluator.step(row) for row in shifted]
        self.assertTrue(all(out is None for out in outputs[:16]))
        self.assertIsNotNone(outputs[16])
        self.assertEqual(outputs[16]["position"], 16)
        x, scale = feature_for(shifted, 16)
        expected = literal_reduction(x)
        for version in ("v06", "v08", "v09"):
            self.assertAlmostEqual(outputs[16][version], expected[version] * scale, places=11)

    def test_date_change_resets_even_when_minute_sequence_would_continue(self):
        evaluator = ImpulseTransfer()
        rows = synthetic_bars(n=20)
        outputs = [evaluator.step(row) for row in rows]
        self.assertIsNotNone(outputs[-1])
        second_day = synthetic_bars(n=17, day="2024-01-03", start_minute=590)
        day_outputs = [evaluator.step(row) for row in second_day]
        self.assertTrue(all(out is None for out in day_outputs[:16]))
        self.assertEqual(day_outputs[16]["position"], 16)


if __name__ == "__main__":
    unittest.main()
