import unittest
from itertools import accumulate
from experiments.interval_velocity.commute import Edge


class CommuteTests(unittest.TestCase):
    def run_edge(self, closes, volumes):
        edge = Edge(0.,18.)
        return [edge.update(t,c,v) for t,(c,v) in enumerate(zip(closes,accumulate(volumes)))]

    def test_last_departure_clock_and_one_issue_per_pair(self):
        # Up crosses in 2 minutes with 20 volume, down in 4 with 80.
        closes = [0,0,9,18,18,15,9,3,0,9,9]
        events = self.run_edge(closes,[10,10,10,10,10,20,20,20,20,10,10])
        self.assertEqual(events[-2],(0.,2,4,20,80,-1,1,1))
        self.assertEqual(events[-1][-2:],(0,0))
        mirrored = self.run_edge([18-c for c in closes],[10,10,10,10,10,20,20,20,20,10,10])
        self.assertEqual(mirrored[-2][-3:],(1,-1,-1))

    def test_jump_invalidates_trip(self):
        events = self.run_edge([0,9,18,15,9,3,0,18,9],[10]*9)
        self.assertIsNone(events[-1])
