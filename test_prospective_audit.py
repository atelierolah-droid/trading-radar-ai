import unittest
from prospective import initial,queue,fill,mark,record
from prospective_audit import audit

class AuditTests(unittest.TestCase):
    def test_initial(self):
        self.assertEqual(audit(initial())["Core"]["difference"],0)
    def test_roundtrip(self):
        s=initial()
        queue(s,"Core","GLD","2026-12-14T12:00:00+00:00",5,"BUY")
        self.assertTrue(fill(s,s["orders"][0]["id"],"2026-12-14T14:30:00+00:00",100,{}))
        self.assertAlmostEqual(audit(s)["Core"]["difference"],0)
        mark(s,"Core","2026-12-14T15:00:00+00:00",{"GLD":94},{})
        self.assertAlmostEqual(audit(s)["Core"]["difference"],0)
        self.assertEqual(audit(s)["Tactical"]["actual_cash"],2000)
    def test_rehashed_accounting_error(self):
        s=initial()
        s["books"]["Core"]["cash"]+=1
        record(s,dict(event="test"))
        with self.assertRaises(ValueError): audit(s)
