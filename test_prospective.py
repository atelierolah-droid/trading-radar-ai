import unittest
from prospective import initial,queue,fill,mark,verify,expire

class ProspectiveTests(unittest.TestCase):
    def setUp(self):
        self.s=initial()
        queue(self.s,"Core","GLD","2026-12-14T12:00:00+00:00",10,"BUY")
        self.id=self.s["orders"][0]["id"]
    def test_chronology(self):
        self.assertFalse(fill(self.s,self.id,"2026-12-14T12:00:00+00:00",100,{}))
        self.assertTrue(fill(self.s,self.id,"2026-12-14T14:30:00+00:00",100,{}))
        self.assertFalse(fill(self.s,self.id,"2026-12-14T14:31:00+00:00",100,{}))
        verify(self.s)
    def test_duplicate(self):
        queue(self.s,"Core","GLD","2026-12-14T12:00:00+00:00",10,"BUY")
        self.assertEqual(len(self.s["orders"]),1)
    def test_exit(self):
        fill(self.s,self.id,"2026-12-14T14:30:00+00:00",100,{})
        mark(self.s,"Core","2026-12-14T21:00:00+00:00",{"GLD":89},{})
        self.assertFalse(self.s["books"]["Core"]["positions"])
        self.assertLess(self.s["books"]["Core"]["cash"],8000)
        self.assertEqual(self.s["books"]["Tactical"]["cash"],2000)
        verify(self.s)
    def test_tamper(self):
        self.s["books"]["Core"]["cash"]=9000
        with self.assertRaises(ValueError): verify(self.s)
    def test_authorization(self):
        self.assertFalse(self.s["authorized"])
        self.assertEqual(self.s["decision"],"NO TRADE")

    def test_expiry(self):
        expire(self.s,"2026-12-15T13:00:00+00:00")
        self.assertEqual(self.s["orders"][0]["status"],"expired")
        self.assertFalse(fill(self.s,self.id,"2026-12-15T14:00:00+00:00",100,{}))
        verify(self.s)
    def test_pending_duplicate(self):
        queue(self.s,"Core","GLD","2026-12-14T13:00:00+00:00",10,"BUY")
        self.assertEqual(len(self.s["orders"]),1)
    def test_daily_latch(self):
        self.assertTrue(fill(self.s,self.id,"2026-12-14T14:30:00+00:00",100,{}))
        mark(self.s,"Core","2026-12-14T15:00:00+00:00",{"GLD":1},{})
        self.assertTrue(self.s["books"]["Core"]["daily_block"])
        mark(self.s,"Core","2026-12-14T16:00:00+00:00",{}, {})
        self.assertTrue(self.s["books"]["Core"]["daily_block"])
        verify(self.s)

    def tactical_position(self):
        s=initial()
        queue(s,"Tactical","GLD","2026-12-14T12:00:00+00:00",5,"BUY")
        self.assertTrue(fill(s,s["orders"][0]["id"],"2026-12-14T14:30:00+00:00",100,{}))
        return s

    def test_tactical_target(self):
        s=self.tactical_position()
        mark(s,"Tactical","2026-12-14T15:00:00+00:00",{"GLD":115},{})
        self.assertFalse(s["books"]["Tactical"]["positions"])
        self.assertEqual(s["journal"][-1]["exits"][0]["price"],110)
        self.assertEqual(s["journal"][-1]["exits"][0]["reason"],"target")
        verify(s)

    def test_tactical_timeout(self):
        s=self.tactical_position()
        mark(s,"Tactical","2026-12-17T14:30:00+00:00",{"GLD":100},{})
        self.assertEqual(s["journal"][-1]["exits"][0]["reason"],"timeout")
        verify(s)

    def test_tactical_entry_risk(self):
        s=self.tactical_position()
        v=s["books"]["Tactical"]["positions"]["GLD"]
        self.assertLessEqual(v["cost"]-v["qty"]*v["stop"]*.999*.999,10)
        self.assertEqual(s["books"]["Core"]["cash"],8000)
        verify(s)

    def test_close_rejects_retroactive_exit(self):
        from prospective import close
        from copy import deepcopy
        self.assertTrue(fill(self.s,self.id,"2026-12-14T14:30:00+00:00",100,{}))
        self.assertTrue(mark(self.s,"Core","2026-12-14T15:00:00+00:00",{"GLD":101},{}))
        before=deepcopy(self.s)
        self.assertFalse(close(self.s,"Core","GLD","2026-12-14T14:45:00+00:00",100,"test"))
        self.assertEqual(self.s,before)
        self.assertTrue(close(self.s,"Core","GLD","2026-12-14T15:15:00+00:00",101,"test"))
        verify(self.s)

    def test_trailing_stop_never_decreases_and_exits(self):
        from prospective_audit import audit
        self.assertTrue(fill(self.s,self.id,"2026-12-14T14:30:00+00:00",100,{}))
        mark(self.s,"Core","2026-12-14T15:00:00+00:00",{"GLD":110},{"GLD":5})
        self.assertEqual(self.s["books"]["Core"]["positions"]["GLD"]["stop"],105)
        mark(self.s,"Core","2026-12-14T15:15:00+00:00",{"GLD":108},{"GLD":10})
        self.assertEqual(self.s["books"]["Core"]["positions"]["GLD"]["stop"],105)
        mark(self.s,"Core","2026-12-14T15:30:00+00:00",{"GLD":104},{})
        self.assertEqual(self.s["journal"][-1]["exits"][0]["reason"],"stop")
        self.assertFalse(self.s["books"]["Core"]["positions"])
        self.assertAlmostEqual(audit(self.s)["Core"]["difference"],0)
        verify(self.s)
