import unittest
from datetime import datetime,timezone,timedelta
from execution import model,revalue,session,transact
from portfolio import initial,apply,save
from pathlib import Path
import tempfile
class Execution(unittest.TestCase):
    def setUp(self):
        self.now=datetime.now(timezone.utc)
        self.q=dict(asset="BTC-USD",time=self.now.isoformat(),fx_time=self.now.isoformat(),mid="100",fx="0.9",volume="10000")
        self.o=dict(id="a",account="Core",asset="BTC-USD",side="BUY",type="MARKET",qty="1",reason="test")
    def test_cost(self):
        f=model(self.o,self.q,self.now)
        self.assertGreater(float(f["price"]),100)
        self.assertGreater(float(f["fee_eur"]),0)
    def test_conditions(self):
        self.assertIsNone(model(dict(self.o,type="LIMIT",limit="99"),self.q,self.now))
        self.assertIsNone(model(dict(self.o,type="STOP",stop="105"),self.q,self.now))
        self.assertIsNotNone(model(dict(self.o,type="STOP",stop="99"),self.q,self.now))
        for q,o in [(dict(self.q,volume="1"),self.o),(dict(self.q,time=(self.now-timedelta(hours=1)).isoformat()),self.o)]:
            with self.assertRaises(ValueError): model(o,q,self.now)
    def test_calendar(self):
        self.assertFalse(session("GLD",datetime(2026,12,25,15,tzinfo=timezone.utc)))
        self.assertTrue(session("GLD",datetime(2026,12,14,15,tzinfo=timezone.utc)))
    def test_revalue(self):
        s=initial();s.update(mode="paper_manual",suspended=False)
        s=apply(s,model(self.o,self.q,self.now),authorized=True)
        s=revalue(s,{"BTC-USD":dict(self.q,mid="110")},self.now)
        self.assertEqual(s["marks"]["Core:BTC-USD"]["eur"],"99.0")
    def test_disabled_and_duplicate(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"ledger.json";s=initial();save(p,s)
            with self.assertRaises(ValueError): transact(p,self.o,self.q,authorized=True)
            s.update(mode="paper_manual",suspended=False);save(p,s)
            with self.assertRaisesRegex(ValueError,"data quality"): transact(p,self.o,self.q,authorized=True)
            s=apply(s,model(self.o,self.q,self.now),authorized=True);save(p,s)
            with self.assertRaisesRegex(ValueError,"duplicate"): transact(p,self.o,self.q,authorized=True)
