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
