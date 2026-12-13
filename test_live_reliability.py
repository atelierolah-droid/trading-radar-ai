import unittest,tempfile
from pathlib import Path
from datetime import datetime,timezone
from live_reliability import positive,compare,archive,freshness
class Reliability(unittest.TestCase):
    def test_invalid(self):
        for v in (0,-1,float("nan"),float("inf")):
            with self.assertRaises(ValueError):positive(v)
    def test_compare(self):
        a={"status":"ok","mid":100,"received":"2026-01-01T00:00:00Z"}
        self.assertEqual(compare(a,dict(a,mid=101),"mid")["status"],"research_disagreement")
        self.assertEqual(compare(a,dict(a,received="2026-01-01T00:02:00Z"),"mid")["status"],"research_disagreement")
        self.assertFalse(compare(a,a,"mid")["executable"])
        self.assertEqual(compare(a,{},"mid")["status"],"unavailable")
    def test_archive(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"history.json"
            archive(p,{"run_id":"1"})
            self.assertEqual(len(archive(p,{"run_id":"1"})),1)
            self.assertEqual(len(archive(p,{"run_id":"2"})),2)
    def test_unknown_time(self):
        self.assertIsNone(freshness(None,datetime.now(timezone.utc)))
    def test_gold_stale(self):
        a={"status":"ok","reference_price":100,"received":"2026-01-01T00:00:00Z","reference_age_seconds":901}
        self.assertEqual(compare(a,a,"reference_price")["status"],"stale_or_unknown_reference")
        a["reference_age_seconds"]=10
        self.assertEqual(compare(a,a,"reference_price")["status"],"research_agreement")
