import unittest
from unittest.mock import patch
import pandas as pd
import numpy as np
from collections import Counter
from tactical_lab import prepare_candidates,raw_candidate
from tactical_filter_lab import FILTERS
from tactical import simulate
class Diagnostic(unittest.TestCase):
    def frame(self):
        idx=pd.date_range("2026-01-01",periods=100,freq="15min",tz="UTC")
        c=np.arange(100)*.3+100
        return pd.DataFrame(dict(Open=c,High=c+1,Low=c-1,Close=c,atr=1.,fx=1.,strength=1.,trend1=1,trend4=1),index=idx)
    def test_preserve(self):
        f=self.frame()
        with patch("tactical_lab.masks",return_value=pd.DataFrame(True,index=f.index,columns=FILTERS)):
            candidates=prepare_candidates({"X":f})
        for name,fs in candidates.items():
            family,n=name.rsplit("_",1)
            pd.testing.assert_series_equal(fs["X"].reversion,raw_candidate(f,family,int(n)).astype(int),check_names=False)
        self.assertGreater(candidates["momentum_12"]["X"].reversion.sum(),0)
        self.assertEqual(candidates["pullback_12"]["X"].reversion.sum(),0)
    def test_execution(self):
        f=self.frame();f["reversion"]=0;f.loc[f.index[0],"reversion"]=1
        audit=Counter()
        result=simulate({"X":f},"reversion",f.index[1],f.index[-1],audit=audit)
        self.assertEqual(audit["next_open_signal"],1)
        self.assertEqual(audit["entered"],1)
        self.assertEqual(result["closed_trades"]+result["open_positions"],1)
        self.assertEqual(result,simulate({"X":f},"reversion",f.index[1],f.index[-1]))
