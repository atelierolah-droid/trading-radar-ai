import unittest
from shadow import initial,verify,digest
class Shadow(unittest.TestCase):
    def test_initial(self):
        s=initial();verify(s)
        self.assertEqual(s["core_cash"]+s["tactical_cash"],10000)
    def test_tamper(self):
        s=initial();e={"previous":"","state_hash":digest({k:v for k,v in s.items() if k!="journal"})};e["hash"]=digest(e);s["journal"].append(e);verify(s)
        s["core_cash"]=9000
        with self.assertRaises(ValueError):verify(s)
