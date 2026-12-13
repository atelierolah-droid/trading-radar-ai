import unittest
from end_to_end import exercise,reconcile
from portfolio import initial
class EndToEnd(unittest.TestCase):
    def test_roundtrip(self):
        r=exercise()
        self.assertEqual(len(r["round_trip"]["orders"]),2)
        self.assertIn("quality gate",r["provider_outage"])
        self.assertIn("quality gate",r["latched_breaker"])
        self.assertIn("disabled",r["emergency_stop"])
    def test_corruption(self):
        s=initial();s["accounts"]["Core"]="8001"
        with self.assertRaises(ValueError):reconcile(s)
