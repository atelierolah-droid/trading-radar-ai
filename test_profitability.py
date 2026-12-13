import unittest
import numpy as np
import pandas as pd
from profitability import build,research
class Profitability(unittest.TestCase):
    def test_future_bar_does_not_change_current_signal(self):
        g=pd.DataFrame({"Close":np.arange(100.)+100,"High":np.arange(100.)+101,"trend":1})
        a=build(g)
        g.loc[80,"Close"]=10000
        b=build(g)
        for k in a:np.testing.assert_array_equal(a[k][:81],b[k][:81])
    def test_cash_fallback(self):
        g=pd.DataFrame({"Close":np.ones(100)*100,"High":np.ones(100)*101,"trend":0})
        p=np.tile([100,101,99,100,1],(100,1))
        v={"test":{"return_pct":0}}
        r=research(g,p,[{"technical":v,"combined":v}]*4)
        self.assertEqual(r["returns"]["test"],0)
        self.assertFalse(r["authorized"])
        for f in r["folds"]:
            self.assertEqual(f["selected"][0],"NO TRADE")
            for t in f["trials"]:
                self.assertLessEqual(t["config"][2],.005)
                self.assertLessEqual(t["config"][3],.3)
