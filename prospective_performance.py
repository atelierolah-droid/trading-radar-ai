"""Experimental prospective performance; no execution authority."""
from prospective import verify,FEE,COST

def performance(s, synced):
    verify(s)
    fills=[o for o in s["orders"] if o["status"]=="filled"]
    entry_cost=sum(o["qty"]*o["price"]*((1+FEE)*(1+COST)-1) for o in fills)
    realized=sum(x["pnl"] for e in s["journal"] for x in e.get("exits",[]))
    realized+=sum(e["pnl_eur"] for e in s["journal"] if e["event"]=="paper_exit")
    history=[{"time":e["time"],"equity_eur":e["equity"]} for e in s["journal"] if e["event"]=="global_mark"]
    ref=s.get("reference")
    core=s["books"]["Core"]
    comparable=bool(ref and core.get("last_mark") and ref.get("time")==core["last_mark"])
    return {"status":synced["status"],"net_return_pct":100*(synced["equity_eur"]/10000-1) if synced["status"]=="ok" else None,
            "drawdown_pct":synced.get("drawdown_pct"),"entry_cost_eur":entry_cost,
            "realized_pnl_eur":realized,"fills":len(fills),"history":history,
            "reference_history":[{"time":e["time"],"equity_eur":e["equity"]} for e in s["journal"] if e["event"]=="reference_mark"],
            "reference_return_pct":100*(ref["equity"]/8000-1) if ref else None,
            "core_excess_return_pct":100*(core["last_equity"]-ref["equity"])/8000 if comparable else None,
            "comparison_status":"same_timestamp" if comparable else "unavailable"}
