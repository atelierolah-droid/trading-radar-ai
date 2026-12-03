import unittest
import numpy as np
import pandas as pd
from tactical import prepare,simulate
from tactical_filter_lab import masks,variant,diagnostics
from tactical_research import research,candidate,BASE

class ResearchTest(unittest.TestCase):
    def test_pipeline(self):
        idx=pd.date_range("2025-01-01",periods=384,freq="15min",tz="UTC")
        c=100+np.sin(np.arange(len(idx))/5)*3
        f=pd.DataFrame({"Open":c,"High":c+1,"Low":c-1,"Close":c,"Volume":100},index=idx)
        fx=f.copy()
        fx["Close"]=1.1
        frames={"TEST":prepare(f,fx)}
        a,b=idx[100],idx[-1]
        self.assertEqual(simulate(frames,"NO TRADE",a,b)["equity_eur"],2000)
        self.assertEqual(len(masks(frames["TEST"],"TEST")),len(idx))
        self.assertTrue(candidate(variant(frames),BASE)["TEST"]["reversion"].isin([0,1]).all())
        self.assertEqual(len(research(variant(frames),a,b)["folds"]),4)
        self.assertEqual(len(diagnostics(frames,a,b)["folds"]),4)

if __name__=="__main__":
    unittest.main()
