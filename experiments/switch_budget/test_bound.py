import itertools
import unittest

import numpy as np

from .run import bounds, optimal_paths
from experiments.neuron_editor.run import RULES


class SwitchBudgetTest(unittest.TestCase):
    def test_small_path_space_against_enumeration(self):
        rng=np.random.default_rng(604)
        books=rng.integers(-6,7,size=(4,2,len(RULES)))
        paths=[(path,sum(a!=b for a,b in zip(path,path[1:])),books[np.arange(4),:,list(path)].sum(axis=0))
               for path in itertools.product(range(len(RULES)),repeat=4)]
        for weight in (0,3,10):
            v=weight*books[:,0,:]+(10-weight)*books[:,1,:]
            for k,(score,_) in enumerate(optimal_paths(v)):
                benchmark=max(weight*p[0]+(10-weight)*p[1] for _,n,p in paths if n<=k)
                self.assertEqual(score,benchmark)
        for r in bounds(list(range(4)),books)["budgets"]:
            optimum=max(min(p)/2 for _,n,p in paths if n<=r["switch_budget"])
            self.assertLessEqual(r["achieved"],optimum)
            self.assertGreaterEqual(r["upper"],optimum)
