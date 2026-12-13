import unittest
from gold_probe import evaluate,parse_yahoo
class GoldProbe(unittest.TestCase):
    def test_proxy_cannot_pass(self):
        p={"gold_api":{"status":"ok"},"goldprice":{"status":"unavailable"},"yahoo_futures":{"status":"ok","reference_price":100}}
        self.assertEqual(evaluate(p)["status"],"unavailable")
    def test_symbol_mismatch(self):
        with self.assertRaises(ValueError):parse_yahoo({"chart":{"result":[{"meta":{"symbol":"GLD","currency":"USD"}}]}},"XAUUSD=X")
