"""V0.8.8 shadow integration. Never invokes execution or writes the ledger."""
import json, hashlib, os
from pathlib import Path
from datetime import datetime, timezone
from portfolio import initial, save, report
from end_to_end import reconcile
from signal_engine import decide, APPROVED
from global_risk import metrics, historical
from data_quality import assess
import pandas as pd

# Research artifacts are not approved signal producers.
SOURCES={"macro":("macro_regime_report.json","0.6.6.1"),"core":("low_turnover_report.json","0.8.7.2"),"tactical":("tactical_validation_report.json","0.7.4"),"live":("provider_report.json","0.8.5.2")}
def evidence(root):
    out={}
    for name,(filename,version) in SOURCES.items():
        p=root/filename
        if not p.exists():
            out[name]={"status":"missing","expected_version":version};continue
        try:
            raw=p.read_bytes();d=json.loads(raw)
            if not isinstance(d,dict):raise ValueError("object required")
            out[name]={"status":"research_only" if d.get("version")==version else "version_mismatch","version":d.get("version"),"sha256":hashlib.sha256(raw).hexdigest(),"source_sha":d.get("source_sha"),"authorized":False}
        except (ValueError,OSError,TypeError):
            out[name]={"status":"invalid"}
    return out
def integrate(root,returns=None,now=None):
    root=Path(root);now=now or datetime.now(timezone.utc)
    p=root/"portfolio_ledger.json";before=p.read_bytes() if p.exists() else None
    s=json.loads(before) if before is not None else initial()
    if s["mode"]!="paper_disabled" or not s["suspended"]:raise ValueError("integration requires disabled ledger")
    portfolio=reconcile(s)
    try:
        if returns is None:raise ValueError("history unavailable")
        risk=metrics(s,returns);risk["status"]="ok"
    except (ValueError,TypeError,KeyError) as e:
        risk={"status":"unavailable","reason":str(e)}
    research=evidence(root)
    opportunities=[]
    for account,horizon,assets in [("Core","daily",("GLD","SLV","SPY","QQQ","USO")),("Tactical","15m",("GLD","SLV","SPY","QQQ","USO","NVDA","TSLA","MSFT","AAPL","BTC-USD"))]:
        for asset in assets:
            signal=decide([],[],asset,horizon,account,now,approved={})
            quality=assess(asset,[],[],{}, {},now)
            opportunities.append({"account":account,"asset":asset,"horizon":horizon,"signal":signal,"quality":quality,"decision":"NO TRADE","authorized":False})
    if (p.read_bytes() if p.exists() else None)!=before:raise ValueError("ledger changed during read")
    return {"version":"0.8.8","mode":"shadow","authorized":False,"decision":"NO TRADE","time":now.isoformat(),"source_sha":os.getenv("GITHUB_SHA"),"run_id":os.getenv("GITHUB_RUN_ID"),"portfolio":portfolio,"risk":risk,"research":research,"opportunities":opportunities,"blockers":["execution disabled","no approved signal producers","no executable quote adapters","research artifacts do not authorize orders"],"limitations":"Read-only orchestration. Research artifacts are fingerprinted, not authenticated or executed. No automatic orders, no shared research backtest, no persistent scheduling."}
def main():
    try:ret=historical()
    except Exception:ret=None
    out=integrate(Path("."),ret)
    save("integration_report.json",out)
    if out["risk"]["status"]!="ok":raise SystemExit(1)
if __name__=="__main__":main()
