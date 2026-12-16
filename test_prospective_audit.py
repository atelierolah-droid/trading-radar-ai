import unittest
from prospective import initial,queue,fill,mark,record
from prospective_audit import audit

class AuditTests(unittest.TestCase):
    def test_initial(self):
        self.assertEqual(audit(initial())["Core"]["difference"],0)
    def test_roundtrip(self):
        s=initial()
        queue(s,"Core","GLD","2026-12-14T12:00:00+00:00",5,"BUY")
        self.assertTrue(fill(s,s["orders"][0]["id"],"2026-12-14T14:30:00+00:00",100,{}))
        self.assertAlmostEqual(audit(s)["Core"]["difference"],0)
        mark(s,"Core","2026-12-14T15:00:00+00:00",{"GLD":94},{})
        self.assertAlmostEqual(audit(s)["Core"]["difference"],0)
        self.assertEqual(audit(s)["Tactical"]["actual_cash"],2000)
    def test_rehashed_accounting_error(self):
        s=initial()
        s["books"]["Core"]["cash"]+=1
        record(s,dict(event="test"))
        with self.assertRaises(ValueError): audit(s)

    def test_global_cash_and_halt(self):
        from prospective_audit import synchronized_risk
        s=initial()
        now="2026-12-14T15:00:00+00:00"
        self.assertEqual(synchronized_risk(s,{},now)["equity_eur"],10000)
        s["global_mark"]["peak"]=12000
        record(s,dict(event="test_peak"))
        self.assertTrue(synchronized_risk(s,{},now)["halted"])
        queue(s,"Core","GLD",now,5,"BUY")
        self.assertFalse(fill(s,s["orders"][0]["id"],"2026-12-14T15:15:00+00:00",100,{}))

    def test_global_missing_marks(self):
        from prospective_audit import synchronized_risk
        s=initial()
        queue(s,"Core","GLD","2026-12-14T12:00:00+00:00",5,"BUY")
        fill(s,s["orders"][0]["id"],"2026-12-14T14:30:00+00:00",100,{})
        self.assertEqual(synchronized_risk(s,{},"2026-12-14T15:00:00+00:00")["status"],"unavailable")

    def test_global_liquidation(self):
        s=initial()
        queue(s,"Core","GLD","2026-12-14T12:00:00+00:00",5,"BUY")
        self.assertTrue(fill(s,s["orders"][0]["id"],"2026-12-14T14:30:00+00:00",100,{}))
        s["global_mark"]={"halted":True}
        record(s,dict(event="test_halt"))
        mark(s,"Core","2026-12-14T14:45:00+00:00",{"GLD":101},{})
        self.assertFalse(s["books"]["Core"]["positions"])
        self.assertEqual(s["journal"][-1]["exits"][0]["reason"],"global_risk")
        self.assertAlmostEqual(audit(s)["Core"]["difference"],0)

    def test_global_halt_no_retroactive_exit(self):
        s=initial()
        queue(s,"Core","GLD","2026-12-14T12:00:00+00:00",5,"BUY")
        self.assertTrue(fill(s,s["orders"][0]["id"],"2026-12-14T14:30:00+00:00",100,{}))
        s["global_mark"]={"halted":True,"halt_time":"2026-12-14T15:00:00+00:00"}
        record(s,dict(event="test_halt"))
        mark(s,"Core","2026-12-14T14:45:00+00:00",{"GLD":100},{})
        self.assertTrue(s["books"]["Core"]["positions"])
        mark(s,"Core","2026-12-14T15:15:00+00:00",{"GLD":100},{})
        self.assertFalse(s["books"]["Core"]["positions"])

    def test_performance_roundtrip_costs(self):
        from prospective_performance import performance
        from prospective import FEE,COST
        s=initial()
        queue(s,"Core","GLD","2026-12-14T12:00:00+00:00",5,"BUY")
        fill(s,s["orders"][0]["id"],"2026-12-14T14:30:00+00:00",100,{})
        q=s["orders"][0]["qty"]
        mark(s,"Core","2026-12-14T14:45:00+00:00",{"GLD":94},{})
        eq=s["books"]["Core"]["cash"]+2000
        p=performance(s,{"status":"ok","equity_eur":eq})
        self.assertAlmostEqual(p["total_cost_eur"],q*(100*((1+FEE)*(1+COST)-1)+94*(1-(1-FEE)*(1-COST))))
        self.assertAlmostEqual(p["realized_pnl_eur"],eq-10000)
        self.assertIsNone(p["reference_return_pct"])

    def test_synchronized_close_timestamp(self):
        import pandas as pd
        from prospective_audit import synchronized_risk
        s=initial()
        queue(s,"Core","GLD","2026-12-14T12:00:00+00:00",5,"BUY")
        self.assertTrue(fill(s,s["orders"][0]["id"],"2026-12-14T14:30:00+00:00",100,{}))
        mark(s,"Core","2026-12-14T14:45:00+00:00",{"GLD":101},{})
        frames={"GLD":pd.DataFrame({"Close":[101.],"fx":[1.]},index=pd.to_datetime(["2026-12-14T14:30:00Z"]))}
        result=synchronized_risk(s,frames,"2026-12-14T15:00:00+00:00")
        self.assertEqual(result["status"],"ok")
        self.assertEqual(result["time"],s["books"]["Core"]["last_mark"])
        self.assertEqual(result["bar_open_time"],"2026-12-14T14:30:00+00:00")
        self.assertEqual(s["journal"][-1]["time"],result["time"])

    def test_performance_delayed_fill_history(self):
        from prospective_performance import performance
        from prospective_audit import synchronized_risk
        s=initial()
        queue(s,"Core","GLD","2026-12-14T12:00:00+00:00",5,"BUY")
        early="2026-12-14T14:00:00+00:00"
        late="2026-12-14T15:41:00+00:00"
        synchronized_risk(s,{},early)
        synchronized_risk(s,{},late)
        self.assertTrue(fill(s,s["orders"][0]["id"],"2026-12-14T15:00:00+00:00",100,{}))
        record(s,dict(event="global_mark",time="2026-12-14T15:00:00+00:00",equity=9999.))
        before=len(s["journal"])
        p=performance(s,{"status":"unavailable"})
        self.assertEqual([x["time"] for x in p["history"]],[early,"2026-12-14T15:00:00+00:00"])
        self.assertEqual([x["time"] for x in p["history_exclusions"]],[late])
        self.assertEqual(len(s["journal"]),before)
