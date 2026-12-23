import unittest
import tempfile
from pathlib import Path
from prospective import initial,record,verify
from prospective_cycle import net_reference,load_state,save_state
from prospective_signals import tactical_signals
from adaptive_multi import ASSETS

class CycleTests(unittest.TestCase):
    def test_scheduled_resume_and_diagnostic_only_cycle(self):
        import json
        from prospective_run import resume_existing
        from prospective_dashboard import report
        with tempfile.TemporaryDirectory() as d:
            state=Path(d)/"state.json"
            summary=Path(d)/"report.json"
            s=initial()
            record(s,dict(event="signal_cycle",time="2026-12-14T12:00:00+00:00"))
            summary.write_text(json.dumps(report(s)))
            with self.assertRaises(FileNotFoundError):
                resume_existing(state,summary)
            save_state(initial(),state)
            with self.assertRaisesRegex(ValueError,"Empty prospective"):
                resume_existing(state,summary)
            save_state(s,state)
            self.assertEqual(resume_existing(state,summary)[0],s)
            record(s,dict(event="provider_diagnostic",time="2026-12-14T13:00:00+00:00"))
            save_state(s,state)
            with self.assertRaisesRegex(ValueError,"journal_hash"):
                resume_existing(state,summary)
            current=report(s)
            self.assertEqual(current["observations"],1)
            for key,invalid in (("observations",2),("orders",{})):
                summary.write_text(json.dumps({**current,key:invalid}))
                with self.assertRaisesRegex(ValueError,key):
                    resume_existing(state,summary)
            summary.write_text(json.dumps(current))
            self.assertEqual(resume_existing(state,summary),(s,current))

    def test_reference(self):
        s=initial()
        record(s,dict(event="signal_cycle",time="2026-12-14T12:00:00+00:00"))
        prices={a:100. for a in ASSETS}
        self.assertIsNone(net_reference(s,"2026-12-14T12:00:00+00:00",prices))
        eq=net_reference(s,"2026-12-14T14:30:00+00:00",prices)
        self.assertLess(eq,8000.)
        self.assertGreater(eq,7990.)
        verify(s)
    def test_persistence(self):
        s=initial()
        record(s,dict(event="signal_cycle",time="2026-12-14T12:00:00+00:00"))
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"state.json"
            save_state(s,p)
            self.assertEqual(load_state(p),s)
    def test_no_trade(self):
        self.assertEqual(tactical_signals({"status":"ok","selected":"NO TRADE"},{},"2026-12-14T12:00:00+00:00"),[])

    def test_weekly_future_close(self):
        from prospective_signals import weekly_core
        self.assertEqual(weekly_core(initial(),None,"2026-12-14T12:00:00+00:00","2026-12-14T21:00:00+00:00"),[])
    def test_tactical_incomplete_universe(self):
        self.assertEqual(tactical_signals({"status":"ok","selected":"momentum"},{},"2026-12-14T12:00:00+00:00"),[])
    def test_dashboard_initial(self):
        from prospective_dashboard import report
        r=report(initial())
        self.assertFalse(r["authorized"])
        self.assertEqual(r["books"]["Core"]["equity_eur"],8000.)
        self.assertEqual(r["books"]["Tactical"]["equity_eur"],2000.)

    def test_calendar_weekend(self):
        import pandas as pd
        from prospective_run import completed_session
        session,close=completed_session(pd.Timestamp("2026-12-13T23:20:00Z"))
        self.assertEqual(str(session.date()),"2026-12-11")
        self.assertEqual(close,pd.Timestamp("2026-12-11T21:00:00Z"))

    def test_reference_exact_net_and_idempotency(self):
        from prospective import FEE,COST
        s=initial()
        record(s,dict(event="signal_cycle",time="2026-12-14T12:00:00+00:00"))
        prices={a:100. for a in ASSETS}
        t="2026-12-14T14:30:00+00:00"
        expected=6000+2000*(1-FEE)*(1-COST)/((1+FEE)*(1+COST))
        self.assertAlmostEqual(net_reference(s,t,prices),expected)
        n=len(s["journal"])
        self.assertAlmostEqual(net_reference(s,t,{a:200. for a in ASSETS}),expected)
        self.assertEqual(len(s["journal"]),n)
        self.assertAlmostEqual(net_reference(s,"2026-12-14T14:45:00+00:00",{a:110. for a in ASSETS}),6000+(expected-6000)*1.1)
