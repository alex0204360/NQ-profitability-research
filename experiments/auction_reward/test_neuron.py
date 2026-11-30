import unittest

import numpy as np

from .neuron import RewardCells, range_sensor


class RewardTest(unittest.TestCase):
    def test_geometric_novelty_and_direction(self):
        for direction in (1,-1):
            n,p,v=range_sensor(13,9,11,7,direction,100,100)
            self.assertEqual((n,p,v),(.5*direction,1,.5*direction))
        self.assertEqual(range_sensor(20,19,11,7,1,300,100),(1,1.5,1))
        self.assertEqual(range_sensor(8,8,10,6,-1,0,0),(0,0,0))
        self.assertEqual(range_sensor(8,6,np.nan,np.nan,1,50,50),(0,1,0))

    def test_prior_and_manual_read(self):
        model=RewardCells()
        edge,margin,*_=model.read([1.,0.,-1.])
        np.testing.assert_array_equal(edge,0)
        np.testing.assert_array_equal(margin,.25)
        x=np.array([-1.,.5,1.])
        rewards=np.array([1.,3.,-4.])
        model.settle(x,rewards)
        for query in [-1.,.25,1.]:
            means=[]
            errors=[]
            for sign in (-1,1):
                w=(1+sign*x)/2
                size=16+w.sum()
                m=np.dot(w,rewards)/size
                means.append(m)
                errors.append(np.sqrt(((16+np.dot(w,rewards**2))/size-m*m)/size))
            weights=np.array([(1-query)/2,(1+query)/2])
            edge,margin,*_=model.read(query)
            self.assertAlmostEqual(edge,weights@means)
            self.assertAlmostEqual(margin,weights@errors)
