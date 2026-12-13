import unittest
import numpy as np
import pandas as pd
from adaptive_multi import ASSETS,features,simulate
class Multi(unittest.TestCase):
    def test_cash_and_costs(self):
        d=pd.DataFrame({(s,k):np.linspace(100,150,300)*v for s in ASSETS for k,v in [("Open",1),("High",1.01),("Low",.99),("Close",1)]})
        f=features(d)
        cash=simulate(d,f,220,300,"cash")
        self.assertEqual(cash["return_pct"],0)
        self.assertEqual(cash["orders"],0)
        p=simulate(d,f,220,300,"passive")
        self.assertGreater(p["fees_eur"],0)
        self.assertGreater(p["friction_eur"],0)
    def test_lag(self):
        d=pd.DataFrame({(s,k):np.linspace(100,150,300) for s in ASSETS for k in ("Open","High","Low","Close")})
        a=features(d)
        d.loc[250,("GLD","Close")]=10000
        b=features(d)
        for k in a[0]:np.testing.assert_array_equal(a[0][k][:251],b[0][k][:251])
