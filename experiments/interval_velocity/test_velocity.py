"""Synthetic checks of the straight-path constraints and signed state."""

import unittest

import numpy as np
import pandas as pd

from experiments.interval_velocity.velocity import interval, states


def rising_day():
    close = 100.0 + 2.0 * np.arange(8)
    return pd.DataFrame({
        "date": "2000-01-03",
        "minute": np.arange(570, 578),
        "low": close - 0.25,
        "high": close + 0.25,
        "close": close,
    })


class IntervalGeometryTests(unittest.TestCase):
    def setUp(self):
        self.day = rising_day()
        self.original = states(self.day).iloc[0]
        self.assertEqual(self.original.state, 1)

    def assert_reflected(self, reflected):
        self.assertAlmostEqual(reflected.lower, -self.original.upper)
        self.assertAlmostEqual(reflected.upper, -self.original.lower)
        self.assertAlmostEqual(reflected.speed, -self.original.speed)
        self.assertEqual(reflected.state, -self.original.state)
        self.assertEqual(reflected.endpoint, -self.original.endpoint)

    def test_price_translation_preserves_bounds_and_state(self):
        translated = self.day.copy()
        price_columns = ["low", "high", "close"]
        translated[price_columns] += 256
        pd.testing.assert_frame_equal(states(translated), states(self.day))

    def test_price_reflection_negates_bounds_and_state(self):
        reflected = self.day.assign(
            low=200 - self.day.high,
            high=200 - self.day.low,
            close=200 - self.day.close,
        )
        self.assert_reflected(states(reflected).iloc[0])

    def test_time_reversal_negates_bounds_and_state(self):
        reversed_day = self.day.copy()
        price_columns = ["low", "high", "close"]
        reversed_day[price_columns] = self.day[price_columns].to_numpy()[::-1]
        self.assert_reflected(states(reversed_day).iloc[0])

    def test_inner_permutation_breaks_feasibility_with_fixed_endpoints(self):
        permuted = self.day.copy()
        price_columns = ["low", "high", "close"]
        permuted.loc[[2, 5], price_columns] = self.day.loc[[5, 2], price_columns].to_numpy()
        pd.testing.assert_frame_equal(permuted.iloc[[0, -1]], self.day.iloc[[0, -1]])

        result = states(permuted).iloc[0]
        self.assertGreater(result.lower, result.upper)
        self.assertTrue(np.isnan(result.speed))
        self.assertEqual(result.state, 0)
        self.assertEqual(result.endpoint, self.original.endpoint)

    def test_velocity_membership_matches_intercept_intersection(self):
        lows = np.array([[0.0, 1.5, 4.0], [0.0, 4.0, 0.0], [0.0, 2.0, 4.0]])
        highs = np.array([[1.0, 3.0, 5.0], [1.0, 5.0, 1.0], [0.0, 2.0, 4.0]])
        lower, upper = interval(lows, highs)
        velocities = np.arange(-5.0, 5.25, 0.25)
        offsets = velocities[:, None] * np.arange(lows.shape[-1])

        for low, high, lower_bound, upper_bound in zip(lows, highs, lower, upper):
            with self.subTest(low=low.tolist(), high=high.tolist()):
                first_intercept = (low - offsets).max(axis=1)
                last_intercept = (high - offsets).min(axis=1)
                np.testing.assert_array_equal(
                    (lower_bound <= velocities) & (velocities <= upper_bound),
                    first_intercept <= last_intercept,
                )


if __name__ == "__main__":
    unittest.main()
