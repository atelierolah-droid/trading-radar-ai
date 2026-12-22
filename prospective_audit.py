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

def synchronized_risk(s, frames, now):
    from prospective_live import fresh_conversion
    import pandas as pd
    from prospective import record,timestamp
    verify(s)
    end=pd.Timestamp(timestamp(now))
    assets={a for b in s["books"].values() for a in b["positions"]}
    common=None
    for a in assets:
        if a not in frames: return {"status":"unavailable","reason":"missing asset"}
        idx=frames[a].index
        idx=idx[idx+pd.Timedelta(minutes=30)<=end]
        common=idx if common is None else common.intersection(idx)
    if assets and (common.empty or end-common.max()>pd.Timedelta(minutes=60)):
        return {"status":"unavailable","reason":"no fresh synchronized marks"}
    t=common.max() if assets else end
    exposure=0.
    cash=sum(b["cash"] for b in s["books"].values())
    for b in s["books"].values():
        for a,v in b["positions"].items():
            row=frames[a].loc[t]
            if not math.isfinite(float(row.fx)) or row.fx<=0: return {"status":"unavailable","reason":"invalid FX"}
            if not fresh_conversion(row,t,end): return {"status":"unavailable","reason":"stale FX"}
            if pd.Timestamp(v.get("entry_time",t))>t: return {"status":"unavailable","reason":"mark precedes entry"}
            price=float(row.Close/row.fx)
            if not math.isfinite(price) or price<=0: return {"status":"unavailable","reason":"invalid mark"}
            exposure+=v["qty"]*price
    equity=cash+exposure*(1-FEE)*(1-COST)
    prior=s.get("global_mark",{})
    peak=max(10000.,prior.get("peak",10000.),equity)
    # Close prices belong to the end of the 15-minute bar, not its opening.
    mark_time=t+pd.Timedelta(minutes=15) if assets else t
    result={"status":"ok","time":mark_time.isoformat(),"bar_open_time":t.isoformat() if assets else None,"equity_eur":equity,"exposure_eur":exposure,
            "exposure_pct":100*exposure/equity if equity>0 else None,"peak":peak,
            "drawdown_pct":100*(1-equity/peak)}
    result["halted"]=prior.get("halted",False) or result["drawdown_pct"]>=10 or equity<=9000
    if result["halted"]:
        result["halt_time"]=prior.get("halt_time",now)
    s["global_mark"]=result
    record(s,dict(event="global_mark",time=mark_time.isoformat(),equity=equity))
    return result
