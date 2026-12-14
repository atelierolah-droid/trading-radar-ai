"""Release readiness, not authorization or proof of profitability."""
def readiness(r):
    checks={
        "paper_only":r.get("authorized") is False and r.get("decision")=="NO TRADE",
        "accounting":set(r.get("accounting_audit",{}))=={"Core","Tactical"} and all(abs(x["difference"])<1e-7 for x in r["accounting_audit"].values()),
        "chronology":r.get("strategy_audit",{}).get("chronology")=="pass",
        "market_health":r.get("reliability",{}).get("status")=="healthy",
        "benchmark":bool(r.get("reference")) and r.get("performance",{}).get("comparison_status")=="same_timestamp",
        "observed_fills":r.get("strategy_audit",{}).get("audited_fills",0)>0,
        "risk_marks":r.get("synchronized_risk",{}).get("status")=="ok",
    }
    return {"version":"0.9.9","checks":checks,"blockers":[k for k,v in checks.items() if not v],"status":"candidate_review_required" if all(checks.values()) else "blocked","authorized":False}
