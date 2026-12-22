import unittest
import pandas as pd
from prospective import initial,queue,fill,mark,verify
from prospective_market import execute

class MarketTests(unittest.TestCase):
    def test_intermediate_stop(self):
        s=initial()
        queue(s,"Core","GLD","2026-12-14T12:00:00+00:00",5,"BUY")
        self.assertTrue(fill(s,s["orders"][0]["id"],"2026-12-14T14:30:00+00:00",100,{}))
        mark(s,"Core","2026-12-14T14:45:00+00:00",{"GLD":100},{})
        f=pd.DataFrame({"Open":[100,100,100],"Close":[100,100,100],"Low":[90,99,99],"High":[101,101,101],"fx":[1,1,1]},index=pd.date_range("2026-12-14T14:45:00Z",periods=3,freq="15min"))
        execute(s,{"GLD":f},"2026-12-14T15:45:00+00:00")
        self.assertFalse(s["books"]["Core"]["positions"])
        exits=[x for e in s["journal"] for x in e.get("exits",[])]
        self.assertEqual(len(exits),1)
        self.assertEqual(exits[0]["reason"],"stop")
        n=len(s["journal"])
        execute(s,{"GLD":f},"2026-12-14T15:45:00+00:00")
        self.assertEqual(len(s["journal"]),n)
        verify(s)


class LiveQualityTests(unittest.TestCase):
    def test_completed_and_invalid(self):
        from prospective_live import validate_frames
        idx=pd.to_datetime(["2026-12-14T14:00Z","2026-12-14T14:15Z","2026-12-14T14:45Z"])
        f=pd.DataFrame({"Open":[100,100,100],"High":[101,99,101],"Low":[99,98,99],"Close":[100,100,100],"fx":[1,1,1]},index=idx)
        clean,d=validate_frames({"GLD":f},"2026-12-14T15:00:00+00:00")
        self.assertEqual(len(clean["GLD"]),1)
        self.assertEqual(d["GLD"]["invalid"],1)
        self.assertEqual(d["GLD"]["status"],"stale_or_invalid")

    def test_duplicate_and_naive_rejected(self):
        from prospective_live import validate_frames
        idx=pd.to_datetime(["2026-12-14T14:00Z","2026-12-14T14:00Z"])
        f=pd.DataFrame(index=idx)
        clean,d=validate_frames({"GLD":f},"2026-12-14T15:00:00+00:00")
        self.assertNotIn("GLD",clean)
        self.assertEqual(d["GLD"]["status"],"invalid")


class StrategyChronologyTests(unittest.TestCase):
    def test_fill_audit(self):
        from prospective_strategy_audit import strategy_audit
        s=initial()
        queue(s,"Core","GLD","2026-12-14T12:00:00+00:00",5,"BUY")
        self.assertFalse(fill(s,s["orders"][0]["id"],"2026-12-14T11:45:00+00:00",100,{}))
        self.assertEqual(strategy_audit(s)["audited_fills"],0)
        self.assertTrue(fill(s,s["orders"][0]["id"],"2026-12-14T14:30:00+00:00",100,{}))
        self.assertEqual(strategy_audit(s)["audited_fills"],1)


class ReliabilityTests(unittest.TestCase):
    def test_retry_recovery(self):
        from prospective_reliability import retry
        calls=[]
        def provider():
            calls.append(1)
            if len(calls)<3: raise TimeoutError()
            return 42
        self.assertEqual(retry(provider,pause=lambda _:None),42)
        self.assertEqual(len(calls),3)

    def test_retry_exhausted(self):
        from prospective_reliability import retry,health
        def provider(): raise TimeoutError()
        with self.assertRaises(TimeoutError): retry(provider,pause=lambda _:None)
        self.assertEqual(health({},{"GLD":"TimeoutError"},["GLD"])["status"],"degraded")

    def test_fx_diagnostic(self):
        from prospective_live import validate_frames
        f=pd.DataFrame({"Open":[100],"High":[101],"Low":[99],"Close":[100],"fx":[float("nan")]},index=pd.to_datetime(["2026-12-14T14:15Z"]))
        _,d=validate_frames({"GLD":f},"2026-12-14T15:00:00+00:00")
        self.assertEqual(d["GLD"]["invalid_fx"],1)
        self.assertEqual(d["GLD"]["invalid_ohlc"],0)


class StressTests(unittest.TestCase):
    def test_gap_crash_and_no_duplicate_exit(self):
        from prospective_audit import audit
        s=initial()
        queue(s,"Core","GLD","2026-12-14T12:00:00+00:00",5,"BUY")
        self.assertTrue(fill(s,s["orders"][0]["id"],"2026-12-14T14:30:00+00:00",100,{}))
        mark(s,"Core","2026-12-14T14:45:00+00:00",{"GLD":100},{})
        f=pd.DataFrame({"Open":[50],"Close":[45],"Low":[40],"High":[55],"fx":[1]},index=pd.to_datetime(["2026-12-14T14:45Z"]))
        execute(s,{"GLD":f},"2026-12-14T15:15:00+00:00")
        self.assertFalse(s["books"]["Core"]["positions"])
        exits=[x for e in s["journal"] for x in e.get("exits",[])]
        self.assertEqual(len(exits),1)
        self.assertLessEqual(exits[0]["price"],50)
        execute(s,{"GLD":f},"2026-12-14T15:15:00+00:00")
        self.assertEqual(len([x for e in s["journal"] for x in e.get("exits",[])]),1)
        self.assertAlmostEqual(audit(s)["Core"]["difference"],0)

    def test_missing_market_no_fill(self):
        s=initial()
        queue(s,"Core","GLD","2026-12-14T12:00:00+00:00",5,"BUY")
        execute(s,{},"2026-12-14T15:15:00+00:00")
        self.assertEqual(s["orders"][0]["status"],"pending")
        self.assertEqual(s["books"]["Core"]["cash"],8000)
        verify(s)

    def test_expired_order_no_fill(self):
        s=initial()
        queue(s,"Core","GLD","2026-12-13T12:00:00+00:00",5,"BUY")
        f=pd.DataFrame({"Open":[100],"Close":[100],"Low":[99],"High":[101],"fx":[1]},index=pd.to_datetime(["2026-12-14T14:45Z"]))
        execute(s,{"GLD":f},"2026-12-14T15:15:00+00:00")
        self.assertEqual(s["orders"][0]["status"],"expired")
        self.assertEqual(s["books"]["Core"]["cash"],8000)
        verify(s)


class ReleaseTests(unittest.TestCase):
    def test_missing_evidence_blocks_release(self):
        from prospective_release import readiness
        r=readiness({"authorized":False,"decision":"NO TRADE"})
        self.assertEqual(r["status"],"blocked")
        self.assertIn("benchmark",r["blockers"])
        self.assertIn("observed_fills",r["blockers"])
        self.assertFalse(r["authorized"])


class LatestQuoteTests(unittest.TestCase):
    def test_invalid_latest_blocks_older_fill(self):
        from prospective_live import validate_frames
        s=initial()
        queue(s,"Core","GLD","2026-12-14T13:00:00+00:00",5,"BUY")
        f=pd.DataFrame({"Open":[100,100],"High":[101,99],"Low":[99,98],"Close":[100,100],"fx":[1,1]},index=pd.to_datetime(["2026-12-14T14:00Z","2026-12-14T14:15Z"]))
        frames,q=validate_frames({"GLD":f},"2026-12-14T14:45:00+00:00")
        execute(s,frames,"2026-12-14T14:45:00+00:00",q)
        self.assertEqual(s["orders"][0]["status"],"pending")
        self.assertEqual(s["books"]["Core"]["cash"],8000)


class ExitPriorityTests(unittest.TestCase):
    def test_missing_pending_asset_does_not_freeze_stop(self):
        s=initial()
        queue(s,"Core","GLD","2026-12-14T12:00:00+00:00",5,"BUY")
        self.assertTrue(fill(s,s["orders"][0]["id"],"2026-12-14T14:30:00+00:00",100,{}))
        queue(s,"Core","SPY","2026-12-14T14:35:00+00:00",5,"BUY")
        f=pd.DataFrame({"Open":[100],"High":[101],"Low":[90],"Close":[100],"fx":[1]},index=pd.to_datetime(["2026-12-14T14:45Z"]))
        execute(s,{"GLD":f},"2026-12-14T15:15:00+00:00")
        self.assertFalse(s["books"]["Core"]["positions"])
        self.assertEqual(s["orders"][1]["status"],"pending")
        verify(s)


class CashBenchmarkTests(unittest.TestCase):
    def test_cash_only_core_comparison(self):
        from prospective import record
        from prospective_performance import performance
        s=initial()
        s["reference"]={"equity":7990,"time":"2026-12-14T15:00:00+00:00"}
        record(s,dict(event="reference_mark",time=s["reference"]["time"],equity=7990))
        p=performance(s,{"status":"ok","equity_eur":10000})
        self.assertEqual(p["comparison_status"],"same_timestamp")
        self.assertAlmostEqual(p["core_excess_return_pct"],0.125)

    def test_stale_reference_after_core_exit(self):
        from prospective import record
        from prospective_performance import performance
        s=initial()
        queue(s,"Core","GLD","2026-12-14T12:00:00+00:00",5,"BUY")
        self.assertTrue(fill(s,s["orders"][0]["id"],"2026-12-14T14:30:00+00:00",100,{}))
        s["reference"]={"equity":7990,"time":"2026-12-14T14:35:00+00:00"}
        record(s,dict(event="reference_mark",time=s["reference"]["time"],equity=7990))
        mark(s,"Core","2026-12-14T14:45:00+00:00",{"GLD":80},{})
        self.assertFalse(s["books"]["Core"]["positions"])
        p=performance(s,{"status":"ok","equity_eur":s["books"]["Core"]["cash"]+2000})
        self.assertEqual(p["comparison_status"],"unavailable")
        self.assertIsNone(p["core_excess_return_pct"])


class SessionHealthTests(unittest.TestCase):
    def test_closed_and_open_staleness(self):
        from prospective_reliability import health
        q={"GLD":{"status":"stale_or_invalid"}}
        self.assertEqual(health(q,{},["GLD"],"2026-12-15T23:00:00Z")["status"],"waiting_for_market")
        self.assertEqual(health(q,{},["GLD"],"2026-12-15T17:00:00Z")["status"],"degraded")
    def test_continuous_market_stale(self):
        from prospective_reliability import health
        q={"BTC-USD":{"status":"stale_or_invalid"}}
        self.assertEqual(health(q,{},["BTC-USD"],"2026-12-15T23:00:00Z")["status"],"degraded")

    def test_invalid_latest_even_when_closed(self):
        from prospective_reliability import health
        from prospective_live import validate_frames
        f=pd.DataFrame({"Open":[100],"High":[99],"Low":[98],"Close":[100],"fx":[1]},index=pd.to_datetime(["2026-12-15T20:45Z"]))
        _,q=validate_frames({"GLD":f},"2026-12-15T23:00:00Z")
        h=health(q,{},["GLD"],"2026-12-15T23:00:00Z")
        self.assertEqual(h["status"],"degraded")
        self.assertEqual(h["session_diagnostics"]["GLD"],"invalid_latest_bar")

    def test_stale_without_clock_is_degraded(self):
        from prospective_reliability import health
        self.assertEqual(health({"GLD":{"status":"stale_or_invalid"}},{},["GLD"])["status"],"degraded")


class TrailingExecutionTests(unittest.TestCase):
    def test_close_ratchet_next_bar_stop_and_replay(self):
        s=initial()
        queue(s,"Core","GLD","2026-12-14T12:00:00+00:00",5,"BUY")
        self.assertTrue(fill(s,s["orders"][0]["id"],"2026-12-14T14:30:00+00:00",100,{}))
        mark(s,"Core","2026-12-14T14:45:00+00:00",{"GLD":100},{})
        f=pd.DataFrame({"Open":[100,110],"Close":[110,108],"Low":[96,104],"High":[112,111],"fx":[1,1]},index=pd.date_range("2026-12-14T14:45Z",periods=2,freq="15min"))
        execute(s,{"GLD":f},"2026-12-14T15:15:00+00:00")
        self.assertEqual(s["books"]["Core"]["positions"]["GLD"]["stop"],105)
        execute(s,{"GLD":f},"2026-12-14T15:30:00+00:00")
        self.assertFalse(s["books"]["Core"]["positions"])
        exits=[x for e in s["journal"] for x in e.get("exits",[])]
        self.assertEqual(len(exits),1)
        self.assertEqual(exits[0]["reason"],"stop")
        self.assertEqual(exits[0]["price"],104)
        n=len(s["journal"])
        execute(s,{"GLD":f},"2026-12-14T15:30:00+00:00")
        self.assertEqual(len(s["journal"]),n)
        verify(s)

class RandomControlTests(unittest.TestCase):
    def test_control_euro_fill_and_retry(self):
        from prospective_random import advance
        from prospective_audit import audit
        from copy import deepcopy
        def step(s, hour, now, side, fx=2.):
            t=pd.Timestamp("2026-12-14T"+hour+":00Z")
            frames={"GLD":pd.DataFrame([dict(Open=200.,Close=200.,High=201.,Low=199.,fx=fx,atr=4.)],index=[t])}
            q={"GLD":dict(status="fresh",latest=t.isoformat())}
            return advance(s,frames,q,"2026-12-14T"+now+":00+00:00",
                           dict(status="ok",time=(t+pd.Timedelta(minutes=15)).isoformat(),equity_eur=10000.),
                           ["GLD"],{},lambda seq: side if "BUY" in seq else seq[0])
        s=step(None,"14:30","15:00","BUY")
        self.assertEqual(sum(b["cash"] for b in s["books"].values()),10000)
        before=deepcopy(s)
        a=step(s,"15:15","15:45","SELL")
        self.assertEqual(s,before)
        self.assertEqual([o["price"] for o in a["orders"]],[100.,100.])
        self.assertEqual(step(a,"15:15","15:45","BUY"),a)
        b=step(a,"16:00","16:30","HOLD")
        self.assertEqual(sum(e["event"]=="paper_exit" for e in b["journal"]),2)
        self.assertFalse(b["authorized"])
        self.assertLess(sum(x["cash"] for x in b["books"].values()),10000)
        audit(b)
        self.assertEqual(sum(e["event"]=="comparison" for e in b["journal"]),3)
        blocked=step(s,"15:15","15:45","BUY",float("nan"))
        self.assertFalse(any(o["status"]=="filled" for o in blocked["orders"]))


class RecoveryTests(unittest.TestCase):
    def test_exact_fx_and_boundaries(self):
        from tactical import recover_september_fx
        idx=pd.date_range("2026-09-09T13:15Z","2026-09-10T20:00Z",freq="15min")
        f=pd.DataFrame({"fx":float("nan")},index=idx)
        recover_september_fx(f)
        self.assertEqual(f.fx_recovered.sum(),52)
        self.assertEqual(f.fx.count(),52)
        self.assertEqual(f.fx.iloc[1],1.16465)
        self.assertEqual(f.fx.iloc[-2],1.16157)
        self.assertTrue(pd.isna(f.fx.iloc[0]) and pd.isna(f.fx.iloc[-1]))
        f.iloc[1,0]=1.20
        recover_september_fx(f)
        self.assertFalse(f.fx_recovered.any())
        self.assertEqual(f.fx.iloc[1],1.20)

    def test_invalid_mark_preserves_risk_state(self):
        from copy import deepcopy
        s=initial()
        queue(s,"Core","GLD","2026-12-14T12:00:00+00:00",5,"BUY")
        t="2026-12-14T14:30:00+00:00"
        self.assertTrue(fill(s,s["orders"][0]["id"],t,100,{}))
        before=deepcopy(s)
        with self.assertRaisesRegex(ValueError,"mark precedes entry"):
            mark(s,"Core",t,{"GLD":1},{})
        self.assertEqual(s,before)


class ReleaseSafetyTests(unittest.TestCase):
    def setUp(self):
        t="2026-12-21T21:00:00+00:00"
        self.r=dict(authorized=False,decision="NO TRADE",global_block=False,
            random_control=dict(authorized=False,decision="NO TRADE"),
            accounting_audit={b:dict(difference=0) for b in ("Core","Tactical")},
            strategy_audit=dict(chronology="pass",audited_fills=1),
            books=dict(Core=dict(positions=1,last_mark=t,halted=False,daily_block=False),Tactical=dict( halted=False,daily_block=False)),
            reliability=dict(status="healthy"),reference=dict(time=t),
            performance=dict(comparison_status="same_timestamp"),
            live_validation=dict(quality=dict(GLD=dict(status="fresh",latest_valid=True,latest_fx_fresh=True,invalid=0,invalid_fx=0,invalid_ohlc=0))),
            synchronized_risk=dict(status="ok",time=t,equity_eur=10000,peak=10000,
                                   exposure_eur=3000,drawdown_pct=0,halted=False))

    def test_release_requires_both_paper_ledgers(self):
        from prospective_release import readiness
        self.assertIn("accounting",readiness(dict(self.r,random_error="ValueError"))["blockers"])
        for control in (None,{},dict(authorized=True,decision="NO TRADE")):
            self.assertIn("paper_only",readiness(dict(self.r,random_control=control))["blockers"])

    def test_release_daily_global_and_fx_blocks(self):
        from prospective_release import readiness
        self.assertIn("risk_marks",readiness(dict(self.r,global_block=True))["blockers"])
        self.r["books"]["Core"]["daily_block"]=True
        self.assertEqual(readiness(self.r)["blockers"],["risk_marks"])
        self.r["live_validation"]["quality"]["GLD"]["latest_fx_fresh"]=False
        self.assertIn("market_health",readiness(self.r)["blockers"])

    def test_release_risk_boundaries(self):
        from prospective_release import readiness
        self.assertEqual(readiness(self.r)["blockers"],[])
        self.assertFalse(readiness(self.r)["authorized"])
        mark=self.r["synchronized_risk"]
        for change in (dict(halted=True),dict(exposure_eur=3000.01),dict(equity_eur=float("nan")),
                       dict(equity_eur=9000,drawdown_pct=10,exposure_eur=1000)):
            with self.subTest(change=change):
                self.assertIn("risk_marks",readiness(dict(self.r,synchronized_risk={**mark,**change}))["blockers"])
        self.r["books"]["Tactical"]["halted"]=True
        self.assertIn("risk_marks",readiness(self.r)["blockers"])

    def test_release_refuses_fx_gaps_and_misaligned_reference(self):
        from prospective_release import readiness
        self.r["live_validation"]["quality"]["GLD"].update(invalid_fx=1,invalid=1)
        self.r["reference"]["time"]="2026-12-21T20:30:00+00:00"
        self.assertEqual(readiness(self.r)["blockers"],["market_health","benchmark"])


class SessionCloseTests(unittest.TestCase):
    def test_exact_close_reconciliation_once(self):
        from prospective_run import reconcile_close, ASSETS
        from prospective_cycle import net_reference
        from prospective import record
        from copy import deepcopy
        s=initial()
        close=pd.Timestamp("2026-12-21T21:00Z")
        issued="2026-12-22T10:00:00+00:00"
        record(s,dict(event="start",time="2026-12-21T15:00:00+00:00"))
        net_reference(s,"2026-12-21T20:30:00+00:00",{a:100 for a in ASSETS})
        mark(s,"Core",close.isoformat(),{}, {})
        before=deepcopy(s)
        frames={a:pd.DataFrame({"Close":[50.,202.],"fx":[1.,2.]},
                 index=pd.date_range("2026-12-21T20:30Z",periods=2,freq="15min")) for a in ASSETS}
        asset=ASSETS[-1]
        exact=frames[asset]
        frames[asset]=exact.iloc[:1]
        self.assertFalse(reconcile_close(s,frames,close,issued))
        frames[asset]=exact
        self.assertFalse(reconcile_close(s,frames,close,"2026-12-21T21:14:59Z"))
        exact.iloc[-1,1]=float("nan")
        self.assertFalse(reconcile_close(s,frames,close,issued))
        self.assertEqual(s,before)
        exact.iloc[-1,1]=2.
        self.assertTrue(reconcile_close(s,frames,close,issued))
        self.assertEqual(s["reference"]["time"],close.isoformat())
        self.assertAlmostEqual(s["reference"]["equity"]-6000,(before["reference"]["equity"]-6000)*1.01)
        self.assertEqual(s["books"],before["books"])
        self.assertEqual(s["orders"],before["orders"])
        n=len(s["journal"])
        self.assertFalse(reconcile_close(s,frames,close,issued))
        self.assertEqual(len(s["journal"]),n)
        verify(s)


class ConversionAgeTests(unittest.TestCase):
    def frame(self):
        from tactical import prepare
        idx=pd.date_range("2026-12-14T14:30Z",periods=3,freq="15min")
        bars=pd.DataFrame(dict(Open=110.,High=111.,Low=109.,Close=110.),index=idx)
        fx=pd.DataFrame(dict(Close=[1.1,1.3]),index=idx[[0,2]])
        return prepare(bars,fx)

    def test_completed_fx_close_and_expiration(self):
        from prospective_live import validate_frames
        f=self.frame()
        self.assertEqual(f.fx.iloc[-1],1.1)
        self.assertEqual(f.fx_lag_seconds.iloc[-1],900)
        for now,status in (("15:45:00","fresh"),("15:45:01","stale_or_invalid")):
            frames,q=validate_frames({"GLD":f},"2026-12-14T"+now+"+00:00")
            self.assertEqual(q["GLD"]["status"],status)
            self.assertEqual(len(frames["GLD"]),2)
            s=initial()
            queue(s,"Core","GLD","2026-12-14T14:00:00+00:00",5,"BUY")
            execute(s,frames,"2026-12-14T"+now+"+00:00",q)
            self.assertEqual(s["orders"][0]["status"],"filled" if status=="fresh" else "pending")

    def test_stale_fx_cannot_update_global_risk(self):
        from prospective_audit import synchronized_risk
        from copy import deepcopy
        s=initial()
        queue(s,"Core","GLD","2026-12-14T14:00:00+00:00",5,"BUY")
        self.assertTrue(fill(s,s["orders"][0]["id"],"2026-12-14T14:45:00+00:00",100,{}))
        before=deepcopy(s)
        result=synchronized_risk(s,{"GLD":self.frame()},"2026-12-14T15:45:01+00:00")
        self.assertEqual(result["reason"],"stale FX")
        self.assertEqual(s,before)
