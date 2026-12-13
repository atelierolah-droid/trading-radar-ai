import unittest
import pandas as pd
from prospective import initial,queue,fill,mark,verify
from prospective_market import execute

class MarketTests(unittest.TestCase):
    def test_intermediate_stop(self):
        s=initial()
        queue(s,"Core","GLD","2026-12-14T12:00:00+00:00",5,"BUY")
        self.assertTrue(fill(s,s["orders"][0]["id"],"2026-12-14T14:30:00+00:00",100,{}))
        mark(s,"Core","2026-12-14T14:45:00+00:00",{"GLD":100},{})
        f=pd.DataFrame({"Open":[100,100,100],"Close":[100,100,100],"Low":[90,99,99],"High":[101,101,101],"fx":[1,1,1]},index=pd.date_range("2026-12-14T14:45:00Z",periods=3,freq="15min"))
        execute(s,{"GLD":f},"2026-12-14T15:45:00+00:00")
        self.assertFalse(s["books"]["Core"]["positions"])
        exits=[x for e in s["journal"] for x in e.get("exits",[])]
        self.assertEqual(len(exits),1)
        self.assertEqual(exits[0]["reason"],"stop")
        n=len(s["journal"])
        execute(s,{"GLD":f},"2026-12-14T15:45:00+00:00")
        self.assertEqual(len(s["journal"]),n)
        verify(s)
