import unittest
import pandas as pd
import numpy as np
from portfolio import initial
from global_risk import metrics,preflight
class Risk(unittest.TestCase):
    def setUp(self):
        self.s=initial()
        self.r=pd.DataFrame({"GLD":np.tile([.01,-.01],60),"SLV":np.tile([.02,-.02],60)})
    def test_cash(self):
        m=metrics(self.s,self.r)
        self.assertEqual(m["var95_eur"],0)
        self.assertAlmostEqual(m["correlation"]["GLD"]["SLV"],1)
    def test_limits(self):
        f=dict(side="BUY",asset="GLD",account="Core",qty="1",price="100",fx_eur_per_quote="1",fee_eur="1")
        preflight(self.s,f,self.r)
        with self.assertRaises(ValueError): preflight(self.s,dict(f,qty="30"),self.r)
        preflight(self.s,dict(f,qty="19"),self.r)
        with self.assertRaisesRegex(ValueError,"position risk budget"): preflight(self.s,dict(f,qty="19.5"),self.r)
        with self.assertRaisesRegex(ValueError,"group concentration"): preflight(self.s,dict(f,qty="20"),self.r)
        with self.assertRaisesRegex(ValueError,"position risk budget"): preflight(self.s,dict(f,account="Tactical",qty="5"),self.r)
    def test_exposure(self):
        self.s["accounts"]["Core"]="7900"
        self.s["positions"]["Core:GLD"]={"qty":"1","basis":"100"}
        self.s["marks"]["Core:GLD"]={"eur":"100","time":"2026-01-01T00:00:00Z"}
        m=metrics(self.s,self.r)
        self.assertEqual(m["exposure"],100)
        self.assertAlmostEqual(m["var95_eur"],1)
        self.assertAlmostEqual(m["stress_loss_eur"]["metals"],20)
