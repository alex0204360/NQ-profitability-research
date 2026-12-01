import unittest
import numpy as np
from experiments.interval_velocity.latency import I, J, SLOTS, reserve_target, state
from experiments.interval_velocity.latency_phase import project


class BoundaryTests(unittest.TestCase):
    def test_worst_net_identity(self):
        rng = np.random.default_rng(451)
        opens = np.cumsum(rng.integers(-60,61,size=390))/4
        reserve = reserve_target(opens)
        for side in (-1,1):
            for cost in (3,6,9):
                early = side*2*(opens[SLOTS+13]-opens[SLOTS+1])-cost
                late = side*2*(opens[SLOTS+14]-opens[SLOTS+2])-cost
                np.testing.assert_equal(np.minimum(early,late),(early+late)/2-reserve)

    def test_rank_equals_all_pair_maxima(self):
        opens = np.arange(390,dtype=float)**2/4
        h = np.full(390,12.)
        slot = SLOTS[0]
        _,rank,pair,simple,_ = state(opens,h,slot)
        d = np.abs(np.diff(opens[slot-24:slot+1]))
        self.assertAlmostEqual(rank,np.maximum(d[I],d[J]).mean())
        self.assertAlmostEqual(pair,simple)

    def test_phase_reads_future_minutes_only_from_previous_dates(self):
        rng = np.random.default_rng(906)
        hist = rng.uniform(1,10,size=(20,390))
        current = rng.uniform(1,10,size=390)
        slot = SLOTS[1]
        expected = project(hist,current,slot,4.)
        current[slot+1:] = 10000.
        self.assertEqual(project(hist,current,slot,4.),expected)
        hist[:,slot+13] *= 3
        self.assertGreater(project(hist,current,slot,4.)[0],expected[0])
