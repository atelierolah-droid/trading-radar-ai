"""Release readiness, not authorization or proof of profitability."""
import math


def within_limits(mark, books):
    if mark.get("status")!="ok" or mark.get("halted") is not False:
        return False
    if set(books)!={"Core","Tactical"} or any(b.get("halted") is not False or b.get("daily_block") is not False for b in books.values()):
        return False
    equity, exposure, peak, dd = (mark.get(k) for k in ("equity_eur","exposure_eur","peak","drawdown_pct"))
    if not all(type(v) in (float,int) and math.isfinite(v) for v in (equity,exposure,peak,dd)):
        return False
    return (peak>=max(10000,equity) and equity>0.9*peak and 0<=exposure<=0.30*equity
            and 0<=dd<10 and math.isclose(dd,100*(1-equity/peak),abs_tol=1e-8))


def readiness(r):
    quality=r.get("live_validation",{}).get("quality",{})
    clean=bool(quality) and all(q.get("status")=="fresh" and q.get("latest_valid") is True and q.get("latest_fx_fresh") is True
        and q.get("invalid")==q.get("invalid_fx")==q.get("invalid_ohlc")==0 for q in quality.values())
    risk=r.get("synchronized_risk",{})
    ref=r.get("reference") or {}
    core=r.get("books",{}).get("Core",{})
    aligned=bool(ref.get("time")) and (core.get("positions")==0 or
        ref["time"]==core.get("last_mark")==risk.get("time"))
    control=r.get("random_control") or {}
    paper_control=control.get("authorized") is False and control.get("decision")=="NO TRADE"
    checks={
        "paper_only":paper_control and r.get("authorized") is False and r.get("decision")=="NO TRADE",
        "accounting":"random_error" not in r and set(r.get("accounting_audit",{}))=={"Core","Tactical"} and all(abs(x["difference"])<1e-7 for x in r["accounting_audit"].values()),
        "chronology":r.get("strategy_audit",{}).get("chronology")=="pass",
        "market_health":clean and r.get("reliability",{}).get("status")=="healthy",
        "benchmark":aligned and r.get("performance",{}).get("comparison_status")=="same_timestamp",
        "observed_fills":r.get("strategy_audit",{}).get("audited_fills",0)>0,
        "risk_marks":r.get("global_block") is False and within_limits(risk,r.get("books",{})),
    }
    return {"version":"0.9.9","checks":checks,"blockers":[k for k,v in checks.items() if not v],"status":"candidate_review_required" if all(checks.values()) else "blocked","authorized":False}
