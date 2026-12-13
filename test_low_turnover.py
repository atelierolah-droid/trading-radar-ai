import unittest
import numpy as np
import pandas as pd
from low_turnover import prepare,simulate,score
from adaptive_multi import ASSETS
class LowTurnover(unittest.TestCase):
    def fixture(self):
        return pd.DataFrame({(s,k):np.linspace(100,160,320)*v for s in ASSETS for k,v in [("Open",1),("High",1.01),("Low",.99),("Close",1)]},index=pd.bdate_range("2020-01-01",periods=320))
    def test_cash(self):
        f=prepare(self.fixture());v=simulate(f,220,320,"monthly","cash")
        self.assertEqual(v["return_pct"],0)
        self.assertEqual(v["orders"],0)
    def test_reference(self):
        f=prepare(self.fixture());v=simulate(f,220,320,"monthly","reference")
        self.assertGreater(v["orders"],0)
        self.assertGreater(v["fees_eur"],0)
        self.assertEqual(v["audit"]["post_trade_violations"],0)
        self.assertEqual(v["audit"]["entry_risk_violations"],0)
    def test_lag(self):
        d=self.fixture();a=prepare(d);d.iloc[250,d.columns.get_loc(("GLD","Close"))]=10000;b=prepare(d)
        np.testing.assert_array_equal(a[5][:251],b[5][:251])
    def test_penalty(self):
        v=dict(return_pct=2,drawdown_pct=-1,sharpe=1,turnover_eur=0)
        self.assertGreater(score(v),score(dict(v,turnover_eur=8000)))
