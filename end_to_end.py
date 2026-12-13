import json,tempfile,os
from pathlib import Path
from datetime import datetime,timezone,timedelta
import pandas as pd
import numpy as np
from portfolio import initial,save,report,dec
from execution import transact,revalue
from data_quality import verify_ledger,verify_audit
from signal_engine import decide,APPROVED
EVIDENCE={"tactical":{"run":49150047924,"status":"research_only","reason":"all four folds NO TRADE"},"macro":{"run":49155000560,"status":"failed","reason":"UFuncTypeError"},"live":{"run":49150582186,"status":"research_only","reason":"no executable quote pair; secondary gold SSL error"},"risk":{"run":49147228514,"status":"technical_pass"},"signals":{"run":49147938136,"status":"technical_pass"}}
def reconcile(s):
    verify_ledger(s)
    r=report(s)
    if abs(dec(r["equity_eur"])-10000-dec(r["realized_eur"])-dec(r["unrealized_eur"]))>dec(".000001"):raise ValueError("equity reconciliation")
    return r
def fixture(now):
    registry={k:{"enabled":True,"group":k,"priority":i,"instruments":{"BTC-USD":"BTC-USD"}} for i,k in enumerate(("synthetic_a","synthetic_b"))}
    q=dict(asset="BTC-USD",instrument="BTC-USD",currency="USD",price_type="mid",volume_window_seconds=900,time=now.isoformat(),fx_time=now.isoformat(),mid="100",fx=".9",volume="10000")
    observations=[dict(q,source=k) for k in registry]
    history=[dict(asset="BTC-USD",instrument="BTC-USD",currency="USD",time=(now-timedelta(minutes=15*i)).isoformat(),high="101",low="99",close="100") for i in range(15,0,-1)]
    returns=pd.DataFrame({"BTC-USD":np.tile([.01,-.01],60)})
    return q,observations,history,registry,returns
def exercise():
    now=datetime.now(timezone.utc);q,obs,h,reg,ret=fixture(now)
    results={}
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/"ledger.json";s=initial();s.update(mode="paper_manual",suspended=False);save(p,s)
        order=dict(id="synthetic-buy",account="Core",asset="BTC-USD",side="BUY",type="MARKET",qty="1",reason="isolated regression")
        def run(o,observations=obs,authorized=True):
            return transact(p,o,q,authorized=authorized,observations=observations,history=h,registry=reg,returns=ret)
        def reject(label,o,observations=obs,authorized=True):
            before=p.read_bytes()
            try:run(o,observations,authorized)
            except ValueError as e:results[label]=str(e)
            else:raise AssertionError(label+" unexpectedly accepted")
            if p.read_bytes()!=before:raise AssertionError("rejected order mutated ledger")
        reject("unauthorized",order,authorized=False)
        s=run(order);reconcile(s)
        reject("duplicate",order)
        assert run(dict(order,id="limit",type="LIMIT",limit="90")) is None
        assert run(dict(order,id="stop",type="STOP",stop="110")) is None
        results["unfilled_orders"]="PASS"
        reject("risk_limit",dict(order,id="oversize",qty="100"))
        s=run(dict(order,id="synthetic-sell",side="SELL"));r=reconcile(s)
        assert not s["positions"] and len(s["orders"])==2 and dec(r["fees_eur"])>0
        results["round_trip"]=r
        reject("provider_outage",dict(order,id="outage"),[])
        reject("latched_breaker",dict(order,id="recovery"))
        audit=json.loads((Path(d)/"quality_audit.json").read_text());verify_audit(audit)
        assert audit["breaker"]
        s["suspended"]=True;save(p,s)
        reject("emergency_stop",dict(order,id="halt"))
        results["audit_events"]=len(audit["events"])
    return results
def main():
    p=Path("portfolio_ledger.json")
    s=json.loads(p.read_text()) if p.exists() else initial()
    assert s["mode"]=="paper_disabled" and s["suspended"]
    before=p.read_bytes() if p.exists() else None
    r=reconcile(s)
    decision=decide([],[],"GLD","daily","Core",datetime.now(timezone.utc))
    assert not APPROVED and decision["decision"]=="NO TRADE"
    out={"version":"0.8.6","run_id":os.getenv("GITHUB_RUN_ID"),"source_sha":os.getenv("GITHUB_SHA"),"authorized":False,"decision":"NO TRADE","evidence":EVIDENCE,"portfolio":r,"signal":decision,"synthetic_validation":exercise(),"limitations":"Synthetic fills in temporary ledger only. Prior artifact findings recorded manually; no live executable adapter or approved producer. No automatic order path."}
    assert (p.read_bytes() if p.exists() else None)==before
    save("e2e_report.json",out)
if __name__=="__main__":main()
