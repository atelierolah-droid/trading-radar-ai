import unittest
import pandas as pd
import numpy as np
from macro_optimization import build,choose,benchmark,SERIES
class Optimization(unittest.TestCase):
    def test_signals(self):
        g=pd.DataFrame({"trend":[1,1,-1],"breakout":[True]*3,"pullback":[True]*3})
        m=pd.DataFrame({s+"_"+k:[1.,1.,1.] for s in SERIES for k in ("value","change")})
        m["DFII10_change"]=[-1,np.nan,-1]
        r=pd.Series(["expansion_or_mixed","unknown","unknown"])
        signals=build(g,m,r)
        np.testing.assert_array_equal(signals["only_DFII10_0.5_weighted"],[1,0,-1])
        for k,v in signals.items():
            if k not in ("trend","NO TRADE"):self.assertEqual(v[1],0)
    def test_object_flags(self):
        g=pd.DataFrame({"trend":[1,1],"breakout":pd.Series([True,None],dtype=object),"pullback":pd.Series([None,True],dtype=object)})
        m=pd.DataFrame({s+"_"+k:[-1.,-1.] for s in SERIES for k in ("value","change")})
        r=pd.Series(["expansion_or_mixed","expansion_or_mixed"])
        np.testing.assert_array_equal(build(g,m,r)["only_DFII10_0.5_adaptive"],[1,0])
    def test_choose(self):
        self.assertIsNone(choose([{"eligible":False,"score":100}]))
        self.assertEqual(choose([{"eligible":True,"score":1},{"eligible":False,"score":99}])["score"],1)
    def test_benchmark(self):
        p=np.full((3,5),100.)
        self.assertLess(benchmark(p,0,3,.3)["return_pct"],0)
        self.assertGreater(benchmark(p,0,3,.3)["return_pct"],benchmark(p,0,3,1)["return_pct"])
