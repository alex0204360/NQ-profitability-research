"""Synthetic protocol regressions for first-cancel escapes and downside masking."""
from __future__ import annotations

import tempfile
import unittest
from math import log
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from experiments.auction_memory.escape import Escape
from experiments.auction_memory.score_downside import run as run_downside


class FixedScale:
    """A fixed causal range forecast, isolating the escape state machine."""

    days = 5

    def observe(self, _bar):
        pass

    def __init__(self, span: float = 0.25):
        self.span = span

    def predict(self, _delay):
        return {"phase": log(self.span)}

    def finish(self, _day):
        pass


def bar(minute: int, *, high: float = 100.0, low: float = 100.0, close: float = 100.0,
        open_: float | None = None, date: str = "2026-01-02") -> dict:
    op = close if open_ is None else open_
    return {"date": date, "minute": minute, "open": op, "high": max(high, op, close),
            "low": min(low, op, close), "close": close}


def setup_probe(brain: Escape, span: float = 0.25) -> None:
    brain.scale = FixedScale(span)
    for minute in range(570, 601):
        current = bar(minute)
        brain.step(current)
    if brain.probe is None:
        raise AssertionError("synthetic probe was not issued at 10:00")


class FakeEscape:
    """Only emits two already-issued directions for the P&L fixture."""

    def __init__(self):
        self.scale = FixedScale()

    def step(self, current):
        if current["minute"] == 600:
            return {"pulse": -1, "center": 100.0}
        if current["minute"] == 780:
            return {"pulse": 1, "center": 200.0}
        return None


def pnl_fixture() -> list[dict]:
    rows = [bar(minute) for minute in range(570, 960)]
    # A short event at 10:00. Delay 0 crosses at the 10:02 close and exits at
    # the 10:03 open. Delay 1 fills at 10:02, crosses at that close, and exits
    # at the 10:04 open.
    rows[601 - 570] = bar(601, open_=100.0, high=100.0, low=99.0, close=99.0)
    rows[602 - 570] = bar(602, open_=100.5, high=101.0, low=99.0, close=100.25)
    rows[603 - 570] = bar(603, open_=101.25, high=101.5, low=100.75, close=101.0)
    rows[604 - 570] = bar(604, open_=99.75, high=100.0, low=99.5, close=99.75)
    return rows


class EscapeTests(unittest.TestCase):
    def test_first_cancel_without_opposite_fill_cannot_pulse_later(self):
        brain = Escape()
        setup_probe(brain)
        def first_then_persistent(side, limit, span, current, remaining):
            # The buy asks to cancel on age one; after that the condition stays
            # true. The opposite sell is not penetrated until age two.
            if side == 1 and current["minute"] in (601, 602):
                return True
            return False

        with patch("experiments.auction_memory.escape.cancel_due", side_effect=first_then_persistent):
            age1 = brain.step(bar(601, high=100.5, low=99.9, close=100.4))
            self.assertEqual(age1["pulse"], 0)
            # Only the opposite virtual sell is penetrated now. The buy had
            # already requested cancellation on the previous completed bar.
            age2 = brain.step(bar(602, high=100.75, low=100.0, close=100.5))
        self.assertIsNone(age2, "the first cancelled probe must be retired and cannot reactivate")

    def test_same_bar_opposite_penetration_emits_and_consumes_original_slot(self):
        brain = Escape()
        setup_probe(brain)

        def cancel_on_first_bar(side, limit, span, current, remaining):
            return side == 1 and current["minute"] == 601

        with patch("experiments.auction_memory.escape.cancel_due", side_effect=cancel_on_first_bar):
            event = brain.step(bar(601, high=100.75, low=100.0, close=100.5))
        self.assertEqual(event["pulse"], 1)
        self.assertIn(0, brain.used)
        for minute in range(602, 625):
            brain.step(bar(minute))
        self.assertIsNone(brain.probe, "the morning slot remains consumed through its next clock")
        self.assertIn(0, brain.used)

    def test_short_only_mask_matches_parent_short_and_post_event_open_pnl(self):
        rows = pnl_fixture()
        with tempfile.TemporaryDirectory() as directory:
            with patch("experiments.auction_memory.score_downside.Escape", FakeEscape):
                run_downside(rows, Path(directory))
            ledger = pd.read_csv(Path(directory) / "trades.csv.gz")

        for delay in (0, 1):
            parent = ledger[(ledger.rule == "parent") & (ledger.delay == delay)]
            shorts = ledger[(ledger.rule == "shorts") & (ledger.delay == delay)]
            parent_short = parent[parent.side == -1].sort_values("signal_minute").reset_index(drop=True)
            shorts = shorts.sort_values("signal_minute").reset_index(drop=True)
            cols = ["date", "side", "signal_minute", "entry_minute", "exit_minute", "gross", "cost", "pnl"]
            pd.testing.assert_frame_equal(shorts[cols], parent_short[cols], check_dtype=False)
            self.assertEqual(len(shorts), 1)
            trade = shorts.iloc[0]
            if delay == 0:
                self.assertEqual((trade.entry_minute, trade.exit_minute), (601, 603))
                self.assertAlmostEqual(trade.gross, -2.5)
                self.assertAlmostEqual(trade.pnl, -8.5)
            else:
                self.assertEqual((trade.entry_minute, trade.exit_minute), (602, 604))
                self.assertAlmostEqual(trade.gross, 1.5)
                self.assertAlmostEqual(trade.pnl, -4.5)
            # The original long still consumes its morning/afternoon slot in
            # the parent, but its direction is absent from the short-only book.
            self.assertTrue((parent.side == 1).any())
            self.assertFalse((shorts.side == 1).any())


if __name__ == "__main__":
    unittest.main()
