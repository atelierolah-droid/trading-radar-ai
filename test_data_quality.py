import unittest,tempfile,json
from pathlib import Path
from datetime import datetime,timezone,timedelta
from portfolio import initial
from data_quality import assess,run_gate,verify_ledger,verify_audit
class Quality(unittest.TestCase):
    def setUp(self):
        self.now=datetime.now(timezone.utc)
        self.registry={k:dict(group=k,priority=i,enabled=True,instruments={"GLD":"GLD:USD:unadjusted"}) for i,k in enumerate("abc")}
        self.q=[dict(source=k,asset="GLD",instrument="GLD:USD:unadjusted",currency="USD",price_type="mid",volume_window_seconds=900,time=self.now.isoformat(),fx_time=self.now.isoformat(),mid="100",fx=".9",volume="10000") for k in "abc"]
        self.b=[dict(asset="GLD",instrument="GLD:USD:unadjusted",currency="USD",time=(self.now-timedelta(minutes=15*i)).isoformat(),high="101",low="99",close="100") for i in range(15,0,-1)]
    def check(self,q): return assess("GLD",q,self.b,self.registry,{},self.now)
    def test_confirm_fallback(self):
        self.assertEqual(self.check(self.q)["selected"]["source"],"a")
        self.assertEqual(self.check(self.q[1:])["selected"]["source"],"b")
        self.assertEqual(self.check(self.q[:1])["decision"],"NO TRADE")
    def test_bad(self):
        for change in [dict(mid="101"),dict(mid="120"),dict(time=(self.now-timedelta(hours=1)).isoformat()),dict(instrument="spot"),dict(fx="1.1")]:
            self.assertEqual(self.check([self.q[0],dict(self.q[1],**change)])["decision"],"NO TRADE")
        self.registry["b"]["group"]="a"
        self.assertEqual(self.check(self.q[:2])["decision"],"NO TRADE")
    def test_integrity(self):
        s=initial();verify_ledger(s);s["accounts"]["Core"]="9000"
        with self.assertRaises(ValueError): verify_ledger(s)
    def test_latch(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"audit.json"
            self.assertEqual(run_gate(p,initial(),"GLD",[],self.b,self.registry,self.now)["decision"],"NO TRADE")
            self.assertEqual(run_gate(p,initial(),"GLD",self.q,self.b,self.registry,self.now)["decision"],"NO TRADE")
            s=json.loads(p.read_text());verify_audit(s);s["events"][0]["event"]["reason"]="changed"
            with self.assertRaises(ValueError): verify_audit(s)
