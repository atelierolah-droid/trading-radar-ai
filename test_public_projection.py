import unittest
from public_projection import project

def fixture():
    b = dict(equity_eur=5000, cash_eur=4000, return_pct=0, drawdown_pct=0, positions={"secret": 123})
    return dict(authorized=False, decision="NO TRADE", books={"Core": dict(b), "Tactical": dict(b)}, performance={"fills": 2, "reference_history": [123]}, accounting_audit={"Core": {"difference": 0}, "Tactical": {"difference": 0}}, orders=[123], observations=[123])

class ProjectionTests(unittest.TestCase):
    def test_allowlist(self):
        r = project(fixture())
        self.assertEqual(r["total_equity_eur"], 10000)
        self.assertEqual(set(r), {"schema", "simulation_only", "books", "total_equity_eur", "fills", "accounting_balanced"})
        self.assertEqual(set(r["books"]["Core"]), {"equity_eur", "cash_eur", "return_pct", "drawdown_pct"})
    def test_real_authorization_rejected(self):
        d = fixture()
        d["authorized"] = True
        with self.assertRaises(ValueError):
            project(d)
    def test_invalid_metric(self):
        d = fixture()
        d["books"]["Core"]["equity_eur"] = float("nan")
        with self.assertRaises(ValueError):
            project(d)
    def test_accounting_mismatch_visible(self):
        d = fixture()
        d["accounting_audit"]["Core"]["difference"] = 1
        self.assertFalse(project(d)["accounting_balanced"])
    def test_invalid_fills(self):
        d = fixture()
        d["performance"]["fills"] = -1
        with self.assertRaises(ValueError):
            project(d)

if __name__ == "__main__":
    unittest.main()
