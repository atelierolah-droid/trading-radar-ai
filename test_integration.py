import unittest,tempfile,json
from pathlib import Path
import pandas as pd
from portfolio import initial,save
from integration import integrate
class Integration(unittest.TestCase):
    def test_disabled(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"portfolio_ledger.json";save(p,initial());before=p.read_bytes()
            r=integrate(d,pd.DataFrame({"GLD":[.01,-.01]*60}))
            self.assertEqual(r["portfolio"]["equity_eur"],"10000")
            self.assertEqual(len(r["opportunities"]),15)
            self.assertTrue(all(x["decision"]=="NO TRADE" and not x["authorized"] for x in r["opportunities"]))
            self.assertEqual(p.read_bytes(),before)
    def test_missing(self):
        with tempfile.TemporaryDirectory() as d:
            r=integrate(d)
            self.assertEqual(r["risk"]["status"],"unavailable")
            self.assertTrue(all(x["status"]=="missing" for x in r["research"].values()))
            self.assertFalse((Path(d)/"portfolio_ledger.json").exists())
    def test_enabled_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            s=initial();s.update(mode="paper_manual",suspended=False);save(Path(d)/"portfolio_ledger.json",s)
            with self.assertRaises(ValueError):integrate(d)
    def test_artifact_not_authorization(self):
        with tempfile.TemporaryDirectory() as d:
            save(Path(d)/"low_turnover_report.json",{"version":"0.8.7.2","authorized":True})
            r=integrate(d)
            self.assertEqual(r["research"]["core"]["status"],"research_only")
            self.assertFalse(r["research"]["core"]["authorized"])
            self.assertFalse(r["authorized"])
