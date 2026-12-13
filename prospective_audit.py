"""V0.9.2 experimental accounting audit; never modifies ledger."""
import math
from prospective import verify,FEE,COST
def audit(s):
    verify(s)
    results={}
    for name,b in s["books"].items():
        orders=[o for o in s["orders"] if o["book"]==name and o["status"]=="filled"]
        spent=sum(o["qty"]*o["price"]*(1+FEE)*(1+COST) for o in orders)
        proceeds=0.
        for e in s["journal"]:
            if e.get("book")!=name: continue
            if e["event"]=="mark":
                for x in e["exits"]:
                    # Match the most recent fill strictly before the exit.
                    from prospective import timestamp
                    eligible=[o for o in orders if o["asset"]==x["asset"] and timestamp(o["bar_time"])<timestamp(e["time"])]
                    o=max(eligible,key=lambda o:timestamp(o["bar_time"]))
                    proceeds+=o["qty"]*x["price"]*(1-FEE)*(1-COST)
            elif e["event"]=="paper_exit":
                from prospective import timestamp
                o=max((o for o in orders if o["asset"]==e["asset"] and timestamp(o["bar_time"])<timestamp(e["bar_time"])),key=lambda o:timestamp(o["bar_time"]))
                proceeds+=o["qty"]*e["price"]*(1-FEE)*(1-COST)
        expected=b["initial"]-spent+proceeds
        if not math.isclose(expected,b["cash"],abs_tol=1e-7,rel_tol=0): raise ValueError("cash reconciliation: "+name)
        if b["cash"]<0: raise ValueError("negative cash")
        results[name]={"expected_cash":expected,"actual_cash":b["cash"],"difference":b["cash"]-expected}
    return results

def global_risk(s):
    verify(s)
    if set(s["books"])!={"Core","Tactical"}: raise ValueError("unexpected books")
    total=0.
    exposure=0.
    for name,b in s["books"].items():
        if b["initial"]!={"Core":8000.,"Tactical":2000.}[name]: raise ValueError("capital allocation")
        if not math.isfinite(b["cash"]) or b["cash"]<0: raise ValueError("invalid cash")
        for a,v in b["positions"].items():
            if not all(math.isfinite(v[k]) and v[k]>0 for k in ("qty","entry","stop","cost")): raise ValueError("invalid position")
            exposure+=v["qty"]*v["entry"]
        total+=b.get("last_equity",b["initial"])
    return {"equity_eur":total,"entry_notional_eur":exposure,"authorized":False,
            "scope":"Structural audit; current exposure and synchronized global drawdown require fresh marks."}
