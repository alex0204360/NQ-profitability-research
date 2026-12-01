"""Synthetic causal, clock, and tick-boundary tests for the friction forecasts."""

import unittest

import numpy as np
import pandas as pd

from experiments.interval_velocity import memory, pooled


FIRST_SLOT = 599
LAST_SLOT = 935


def synthetic_sessions():
    minute = np.arange(570, 960)
    price = 100 + 0.5 * (minute - 570)
    return pd.concat([
        pd.DataFrame({
            "date": f"2000-01-{day:02}",
            "minute": minute,
            "open": price,
            "high": price + width,
            "low": price - width,
            "close": price,
        })
        for day, width in enumerate([0.25] * 11 + [0.5], start=1)
    ], ignore_index=True)


def issued_rows(forecasts, date, minute):
    return forecasts.loc[forecasts.date.eq(date) & forecasts.minute.le(minute)]


class MemoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frame = synthetic_sessions()
        cls.forecasts, cls.actions = memory.replay(cls.frame)
        cls.pooled_forecasts = pooled.replay(cls.frame)
        cls.first_date = "2000-01-11"

    def test_warmup_and_first_and_last_slot(self):
        expected_minutes = list(range(FIRST_SLOT, LAST_SLOT + 1, 12))
        for output in (self.forecasts, self.actions, self.pooled_forecasts):
            self.assertEqual(output.date.unique().tolist(), ["2000-01-11", "2000-01-12"])
            self.assertEqual(output.minute.unique().tolist(), expected_minutes)

    def test_future_bars_do_not_change_issued_predictions_or_actions(self):
        cutoff = FIRST_SLOT + 12
        changed = self.frame.copy()
        later_bars = changed.date.eq(self.first_date) & changed.minute.gt(cutoff)
        price_columns = ["open", "high", "low", "close"]
        price_shift = (changed.loc[later_bars, "minute"] - cutoff).to_numpy()[:, None]
        changed.loc[later_bars, price_columns] += price_shift

        updated_memory, updated_actions = memory.replay(changed)
        updated_pooled = pooled.replay(changed)
        for original, updated in (
            (self.forecasts, updated_memory), (self.pooled_forecasts, updated_pooled)
        ):
            before = issued_rows(original, self.first_date, cutoff)
            after = issued_rows(updated, self.first_date, cutoff)
            pd.testing.assert_frame_equal(before.drop(columns="actual"), after.drop(columns="actual"))
            self.assertTrue(before.actual.ne(after.actual).any())
        pd.testing.assert_frame_equal(
            issued_rows(self.actions, self.first_date, cutoff),
            issued_rows(updated_actions, self.first_date, cutoff),
        )

    def test_reflecting_the_query_date_reverses_direction_only(self):
        reflected = self.frame.copy()
        query = reflected.date.eq(self.first_date)
        for column, source in (("open", "open"), ("high", "low"), ("low", "high"), ("close", "close")):
            reflected.loc[query, column] = 500 - self.frame.loc[query, source]

        forecasts, actions = memory.replay(reflected)
        pooled_forecasts = pooled.replay(reflected)
        for original, updated in (
            (self.forecasts, forecasts), (self.pooled_forecasts, pooled_forecasts)
        ):
            pd.testing.assert_frame_equal(
                issued_rows(original, self.first_date, LAST_SLOT),
                issued_rows(updated, self.first_date, LAST_SLOT),
            )
        original = issued_rows(self.actions, self.first_date, LAST_SLOT)
        mirrored = issued_rows(actions, self.first_date, LAST_SLOT)
        self.assertTrue(original.side.ne(0).any())
        np.testing.assert_allclose(mirrored.estimate, -original.estimate)
        np.testing.assert_allclose(mirrored.margin, original.margin)
        np.testing.assert_array_equal(mirrored.side, -original.side)
        np.testing.assert_array_equal(mirrored.endpoint, -original.endpoint)

    def test_realized_cost_labels_match_direct_open_to_open_dollars(self):
        changed = self.frame.copy()
        changed.loc[changed.date.eq(self.first_date) & changed.minute.eq(FIRST_SLOT + 4), "open"] += 0.25
        day = changed.loc[changed.date.eq(self.first_date)].set_index("minute")
        memory_forecasts, _ = memory.replay(changed)
        for original in (memory_forecasts, pooled.replay(changed)):
            rows = original.loc[
                original.date.eq(self.first_date) & original.minute.isin([FIRST_SLOT, LAST_SLOT])
            ]
            costs_and_delays = set()
            for row in rows.itertuples():
                entry = row.minute + 1 + row.delay
                exit_prices = day.loc[entry + 1:entry + 12, "open"]
                gross = (exit_prices - day.loc[entry, "open"]).abs() * 2
                counts = (gross < row.cost).sum(), (gross <= row.cost).sum()
                if row.minute == LAST_SLOT:
                    self.assertLess(*counts)
                self.assertEqual(row.actual, counts[1] / 12)
                costs_and_delays.add((row.cost, row.delay))
            self.assertEqual(costs_and_delays, {(3, 0), (3, 1), (6, 0), (6, 1), (9, 0), (9, 1)})
            first_slot = rows.loc[rows.minute.eq(FIRST_SLOT) & rows.cost.eq(3)]
            self.assertEqual(first_slot.set_index("delay").actual.to_dict(), {0: 2 / 12, 1: 3 / 12})

    def test_tick_cell_mapping_clips_at_edges_and_interpolates_interior(self):
        paths = np.array([[[[0.0]], [[4.5]]]])
        edge = 4.625
        self.assertEqual(pooled.cell_occupancy(edge, 1.0, paths).tolist(), [1.0, 1.0])
        paths[0, 1, 0, 0] = 4.75
        self.assertEqual(pooled.cell_occupancy(edge, 1.0, paths).tolist(), [1.0, 0.0])

        paths[0, 1, 0, 0] = 4.5
        gain = np.array([[[[64.0]], [[edge / 4.5]]]])
        np.testing.assert_allclose(pooled.cell_occupancy(edge, gain, paths), [0.578125, 0.5])


if __name__ == "__main__":
    unittest.main()
