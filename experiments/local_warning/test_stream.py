"""Verify streaming clock and session handling at the local API boundary."""
from datetime import datetime, timedelta
import unittest

from .stream import NY, ReservoirWarning


class StreamTest(unittest.TestCase):
    def setUp(self):
        self.start = datetime(2026, 1, 20, 9, 30, tzinfo=NY)
        self.brain = ReservoirWarning()

    @staticmethod
    def feed(brain, stamp, i):
        price = 1000 + i % 5
        return brain.update(stamp, price, price+2, price-2, price+1, 100 if i % 4 else 600)

    def test_session_batch_settlement_gap_and_clock(self):
        warnings = []
        for i in range(390):
            if i == 200:
                continue
            w = self.feed(self.brain, self.start+timedelta(minutes=i), i)
            if w:
                warnings.append(i)
                self.assertEqual(w["prior_n"],0)
        self.assertGreater(len(warnings), 200)
        self.assertTrue(all(i >= 31 and (i < 200 or i >= 232) and i < 384 for i in warnings))
        expected = len(warnings) - int(199 in warnings)
        self.feed(self.brain,self.start+timedelta(days=1),0)
        self.assertEqual(self.brain.memory.n,expected)

    def test_invalid_input_leaves_history_and_continuation_unchanged(self):
        twin = ReservoirWarning()
        for i in range(38):
            stamp = self.start+timedelta(minutes=i)
            self.assertEqual(self.feed(twin,stamp,i),self.feed(self.brain,stamp,i))
        for stamp, values in [(self.start,(1,2,0,1,1)), (self.start.replace(tzinfo=None),(1,2,0,1,1)),
            (self.start+timedelta(minutes=38),(1,2,0,4,1))]:
            with self.assertRaises(ValueError):
                self.brain.update(stamp,*values)
        stamp = self.start+timedelta(minutes=38)
        self.assertEqual(self.feed(twin,stamp,38),self.feed(self.brain,stamp,38))


if __name__ == "__main__":
    unittest.main()
