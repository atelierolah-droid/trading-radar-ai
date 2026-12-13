import unittest,tempfile,json
from pathlib import Path
from datetime import datetime,timezone,timedelta
from signal_engine import decide,walk_forward,journal
class Signals(unittest.TestCase):
    def setUp(self):
        self.now=datetime.now(timezone.utc)
        self.approved={"a":"1","b":"1"}
        self.s=[dict(source=k,version="1",asset="GLD",horizon="daily",account="Core",issued=(self.now-timedelta(hours=1)).isoformat(),expires=(self.now+timedelta(hours=1)).isoformat(),score=.9,confidence=1,regime="inflation") for k in self.approved]
        self.r=[dict(source=k,asset="GLD",horizon="daily",account="Core",issued=(self.now-timedelta(days=i+2)).isoformat(),resolved=(self.now-timedelta(days=i+1)).isoformat(),net_return=.01) for k in self.approved for i in range(30)]
    def d(self,s,r=None,a=None):
        return decide(s,self.r if r is None else r,"GLD","daily","Core",self.now,self.approved if a is None else a)
    def test_shadow(self):
        d=self.d(self.s)
        self.assertEqual(d["candidate"],"BUY")
        self.assertEqual(d["decision"],"NO TRADE")
        self.assertFalse(d["authorized"])
    def test_exclusion(self):
        self.assertEqual(self.d(self.s,a={})["candidate"],"HOLD")
        for change in [dict(asset="SPY"),dict(horizon="15m"),dict(account="Tactical"),dict(expires=self.now.isoformat()),dict(regime="unknown"),dict(score=-.9)]:
            self.assertEqual(self.d([self.s[0],dict(self.s[1],**change)])["candidate"],"HOLD")
    def test_future(self):
        future=[dict(r,resolved=(self.now+timedelta(days=1)).isoformat()) for r in self.r]
        self.assertEqual(self.d(self.s,future)["weights"],{})
    def test_journal(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"journal.json";journal(p,[self.d(self.s)])
            rows=json.loads(p.read_text());rows[0]["decision"]["candidate"]="SELL";p.write_text(json.dumps(rows))
            with self.assertRaises(ValueError): journal(p,[])
