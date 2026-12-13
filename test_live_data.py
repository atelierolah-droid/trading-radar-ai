import unittest
from datetime import datetime,timezone
from live_data import normalize,compare
class Live(unittest.TestCase):
    def test_completed(self):
        now=datetime.fromtimestamp(1800,timezone.utc)
        a=normalize("coinbase",[[900,99,102,100,101,5],[1800,99,102,100,101,5]],now)
        self.assertEqual(list(a),[900])
        b=normalize("kraken",{"error":[],"result":{"X":[[900,100,102,99,101,100,5,3]]}},now)
        self.assertEqual(compare(a,b,now),"research agreement only")
        self.assertEqual(compare(a,{900:(100,110,99,110,5)},now),"venue divergence")
    def test_invalid(self):
        with self.assertRaises(ValueError): normalize("coinbase",[[900,102,99,100,101,5]],datetime.now(timezone.utc))
    def test_missing(self):
        self.assertEqual(compare({}, {},datetime.now(timezone.utc)),"no common completed bar")
