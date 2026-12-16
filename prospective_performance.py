"""Experimental prospective performance; no execution authority."""
from prospective import verify,FEE,COST

def performance(s, synced):
    verify(s)
    fills=[o for o in s["orders"] if o["status"]=="filled"]
    entry_cost=sum(o["qty"]*o["price"]*((1+FEE)*(1+COST)-1) for o in fills)
    from prospective import timestamp
    exit_cost=0.
    for e in s["journal"]:
        exits=e.get("exits",[]) if e["event"]=="mark" else [e] if e["event"]=="paper_exit" else []
        for x in exits:
            t=e.get("time",e.get("bar_time"))
            o=max((o for o in fills if o["book"]==e["book"] and o["asset"]==x["asset"] and timestamp(o["bar_time"])<timestamp(t)),key=lambda o:timestamp(o["bar_time"]))
            exit_cost+=o["qty"]*x["price"]*(1-(1-FEE)*(1-COST))
    realized=sum(x["pnl"] for e in s["journal"] for x in e.get("exits",[]))
    realized+=sum(e["pnl_eur"] for e in s["journal"] if e["event"]=="paper_exit")
    # Cash-only observations made before a delayed fill must not appear
    # after that fill's effective market timestamp in the valuation chart.
    # Preserve the original journal; expose excluded observations for audit.
    first_fill=min((timestamp(o["bar_time"]) for o in fills),default=None)
    points={}
    excluded=[]
    seen_fill=False
    for e in s["journal"]:
        if e["event"]=="paper_fill":
            seen_fill=True
        if e["event"]!="global_mark":
            continue
        if not seen_fill and first_fill is not None and timestamp(e["time"])>=first_fill:
            excluded.append({"time":e["time"],"equity_eur":e["equity"],"reason":"pre_fill_observation_after_effective_fill_time"})
            continue
        points[e["time"]]=e["equity"]
    history=[{"time":t,"equity_eur":points[t]} for t in sorted(points,key=timestamp)]
    ref=s.get("reference")
    core=s["books"]["Core"]
    last=core.get("last_mark")
    comparable=bool(ref and ref.get("time") and ((not core["positions"] and (not last or timestamp(last)<=timestamp(ref["time"]))) or (bool(core["positions"]) and ref["time"]==last)))
    core_equity=core["cash"] if not core["positions"] else core.get("last_equity")
    return {"status":synced["status"],"net_return_pct":100*(synced["equity_eur"]/10000-1) if synced["status"]=="ok" else None,
            "drawdown_pct":synced.get("drawdown_pct"),"entry_cost_eur":entry_cost,
            "exit_cost_eur":exit_cost,"total_cost_eur":entry_cost+exit_cost,"realized_pnl_eur":realized,"fills":len(fills),"history":history,"history_exclusions":excluded,
            "reference_history":[{"time":e["time"],"equity_eur":e["equity"]} for e in s["journal"] if e["event"]=="reference_mark"],
            "reference_return_pct":100*(ref["equity"]/8000-1) if ref else None,
            "core_excess_return_pct":100*(core_equity-ref["equity"])/8000 if comparable else None,
            "comparison_status":"same_timestamp" if comparable else "unavailable"}
