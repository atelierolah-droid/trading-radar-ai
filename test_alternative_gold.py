import unittest
from datetime import datetime,timezone
from alternative_gold import parse_goldapi,probe
from unittest.mock import patch
class AlternativeGold(unittest.TestCase):
    def test_missing_key(self):
        with patch("alternative_gold.requests.get") as get:
            self.assertEqual(probe(None)["status"],"not_configured")
            get.assert_not_called()
    def test_parse(self):
        now=datetime.now(timezone.utc)
        d=dict(metal="XAU",currency="USD",price=3000,timestamp=now.timestamp())
        self.assertAlmostEqual(parse_goldapi(d,now)["reference_age_seconds"],0,places=3)
        for bad in (dict(d,metal="XAG"),dict(d,currency="EUR"),dict(d,price=float("nan"))):
            with self.assertRaises(ValueError):parse_goldapi(bad,now)
