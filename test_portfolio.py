import unittest,tempfile,json
from pathlib import Path
from datetime import datetime,timezone
from portfolio import initial,apply,report,save
class Ledger(unittest.TestCase):
    def setUp(self):
        self.s=initial()
        self.o=dict(id="1",account="Core",asset="GLD",side="BUY",qty="2",price="100",fx_eur_per_quote="1",fee_eur="1",time=datetime.now(timezone.utc).isoformat(),reason="test")
    def enabled(self):
        self.s.update(mode="paper_manual",suspended=False)
    def test_disabled(self):
        with self.assertRaises(ValueError): apply(self.s,self.o,authorized=True)
    def test_roundtrip(self):
        self.enabled()
        s=apply(self.s,self.o,authorized=True)
        self.assertEqual(s,apply(s,self.o,authorized=True))
        with self.assertRaises(ValueError): apply(s,dict(self.o,qty="3"),authorized=True)
        s=apply(s,dict(self.o,id="2",side="SELL",price="110"),authorized=True)
        self.assertEqual(report(s)["realized_eur"],"18")
        self.assertEqual(report(s)["equity_eur"],"10018")
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"ledger.json";save(p,s);self.assertEqual(json.loads(p.read_text()),s)
    def test_limits(self):
        self.enabled()
        for o in [dict(self.o,qty="100"),dict(self.o,side="SELL"),dict(self.o,qty="NaN"),dict(self.o,account="Other")]:
            with self.assertRaises(ValueError): apply(self.s,o,authorized=True)
    def test_initial(self):
        self.assertEqual(report(self.s)["equity_eur"],"10000")
        self.assertEqual(self.s["accounts"],{"Core":"8000","Tactical":"2000"})
if __name__=="__main__": unittest.main()
