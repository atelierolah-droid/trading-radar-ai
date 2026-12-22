import unittest
from geometry import account,tick,advance,candles,STEP,signal

class GeometryTests(unittest.TestCase):
    def setUp(self):
        self.rows=[(i*STEP,100,101,99,100) for i in range(65)]

    def test_quality(self):
        d=dict(error=[],result={"XXBTZEUR":self.rows})
        self.assertEqual(candles(d,64*STEP),self.rows[:-1])
        with self.assertRaises(ValueError):
            candles(d,66*STEP)
        d["result"]["XXBTZEUR"].pop(2)
        with self.assertRaises(ValueError):
            candles(d,64*STEP)

    def test_risk_and_adverse_order(self):
        a=account()
        a["pending"]="BUY"
        tick(a,(0,100,110,95,101))
        self.assertEqual(a["trades"][-1][1],"STOP")
        self.assertTrue(9950<=a["cash"]<10000)
        self.assertEqual(a["qty"],0)

    def test_no_backdating_or_retry(self):
        a=advance(None,self.rows[:61],61*STEP+1)
        self.assertEqual(a["equity"],10000)
        a["pending"]="BUY"
        advance(a,self.rows[:62],62*STEP+1)
        self.assertFalse(a["trades"])
        self.assertEqual(a["pending"],"BUY")
        advance(a,self.rows,65*STEP+1)
        self.assertEqual(a["trades"][0][0],62*STEP)
        advance(a,self.rows,65*STEP+2)
        self.assertEqual(len(a["trades"]),1)
        with self.assertRaises(ValueError):
            advance(a,self.rows[:61],66*STEP)

    def test_psi_control(self):
        w=self.rows[-21:]
        w[-6]=(*w[-6][:4],101)
        w[-1]=(*w[-1][:4],102.2)
        self.assertEqual(signal("Geometry",w),"BUY")
        self.assertEqual(signal("Geometry ψ",w),"HOLD")

    def test_halt_persists(self):
        a=account()
        a["peak"]=12000
        tick(a,self.rows[0])
        a["pending"]="BUY"
        tick(a,(86400,100,100,100,100))
        self.assertTrue(a["halt"])
        self.assertFalse(a["trades"])

    def test_frequent_runs_do_not_overwrite_pending(self):
        a=advance(None,self.rows[:61],61*STEP+2)
        a["pending"]="BUY"
        advance(a,self.rows[:62],62*STEP+2)
        self.assertEqual(a["issued"],61*STEP+2)
        advance(a,self.rows[:63],63*STEP+2)
        self.assertEqual(a["trades"][0][0],62*STEP)

    def test_timing_ties_and_identity(self):
        from geometry import timing_control,replay
        z=timing_control(self.rows)
        self.assertEqual((z["n"],z["ties"],z["below"]),(43,43,0))
        self.rows[32]=(32*STEP,100,104,99,103)
        z=timing_control(self.rows)
        self.assertGreater(z["orders"],0)
        self.assertEqual(z["observed"],replay(self.rows,"Geometry")["curve"][-1])

    def test_reconcile_paper_and_reject_corruption(self):
        from geometry import audit_paper
        a=account()
        a.update(last=0,pending="BUY")
        tick(a,self.rows[0])
        audit_paper(a,100)
        a.update(last=STEP,pending="SELL")
        tick(a,self.rows[1])
        audit_paper(a,100)
        a["cash"]+=1
        with self.assertRaises(ValueError):
            audit_paper(a,100)
        a["trades"].pop(0)
        with self.assertRaises(ValueError):
            audit_paper(a,100)

    def test_protection_tampering(self):
        from geometry import audit_paper
        a=account()
        a.update(last=0,pending="BUY")
        tick(a,self.rows[0])
        audit_paper(a,100)
        for override in (dict(peak=9999),dict(stop=97),dict(target=110),
                         dict(max_dd=.11,halt=False),dict(pending="INVALID")):
            with self.subTest(override=override), self.assertRaises(ValueError):
                audit_paper(dict(a,**override),100)
