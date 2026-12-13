import os,json,hashlib
from pathlib import Path
import numpy as np
from portfolio import initial,save
from system_audit import import_reports,replay,PINS
from integration import integrate
from global_risk import historical
from adaptive_multi import load
from low_turnover import prepare,simulate
def connect(root,imports):
    out={}
    for name,pin in PINS.items():
        rec=imports.get(name,{})
        files=[]
        if rec.get("status")=="research_only" and (rec.get("run"),rec.get("artifact"),rec.get("commit"))==(pin[0],pin[1],pin[3]):
            for f in rec["files"]:
                p=root/Path(f["file"]).name
                raw=p.read_bytes()
                if hashlib.sha256(raw).hexdigest()!=f["sha256"]:raise ValueError("report digest mismatch")
                d=json.loads(raw)
                if d.get("source_sha") not in (None,pin[3]):raise ValueError("report provenance mismatch")
                files.append(dict(file=p.name,version=d.get("version"),source_sha=d.get("source_sha"),metadata_complete=bool(d.get("version") and d.get("source_sha")),sha256=f["sha256"]))
        out[name]=dict(status="research_only" if files else "unavailable",files=files,authorized=False,run=pin[0],commit=pin[3])
    return out
def passive(f,a,b,cap,cost):
    o,h,l,c,*_=f
    # Fixed initial allocation, no rebalancing, no stops; comparison only.
    q=8000*cap/5/o[a];v=float(q@o[a]);cash=8000-v*(1+cost)*1.001
    curve=np.r_[8000,cash+c[a:b]@q];curve[-1]=cash+float(q@c[b-1])*(1-cost)*.999
    return dict(return_pct=float((curve[-1]/8000-1)*100),drawdown_pct=float((curve/np.maximum.accumulate(curve)-1).min()*100),max_close_exposure=float(np.max((c[a:b]@q)/(cash+c[a:b]@q))),authorized=False)
def research(d):
    f=prepare(d);o,h,l,c,*_=f
    if len(d)<1500 or not np.isfinite(d.to_numpy()).all() or (d<=0).any().any() or np.any(h<np.maximum(o,c)) or np.any(l>np.minimum(o,c)):raise ValueError("invalid OHLC")
    edges=[int(len(d)*x) for x in (.4,.55,.7,.85,1)]
    folds=[]
    for a,b in zip(edges,edges[1:]):
        row={"start":str(d.index[a]),"end":str(d.index[b-1])}
        for cap in (.25,.275,.30):
            for cost in (.001,.002):
                key=f"weekly_{cap}_{cost}"
                row[key]=simulate(f,a,b,"weekly","reference",cap=cap,risk=.005,cost=cost)
                row[f"passive_{cap}_{cost}"]=passive(f,a,b,cap,cost)
        folds.append(row)
    keys=[k for k in folds[0] if k not in ("start","end")]
    return dict(folds=folds,returns={k:float((np.prod([1+x[k]["return_pct"]/100 for x in folds])-1)*100) for k in keys},candidate={"period":"weekly","policy":"reference","cap":.25,"risk":.005,"status":"experimental_only","authorized":False},limitations="Reused historical data; fixed 25% candidate chosen conservatively, not prospective evidence. Passive comparator matches initial target, not realized exposure; no stops. Gaps and drift remain possible.")
def main():
    root=Path("audit_imports");root.mkdir(exist_ok=True)
    imported=import_reports(os.environ["GH_TOKEN"],root);connected=connect(root,imported)
    p=Path("portfolio_ledger.json");before=p.read_bytes() if p.exists() else None
    s=json.loads(before) if before else initial()
    accounting=replay(s)
    try:ret=historical()
    except Exception:ret=None
    integrated=integrate(".",ret);integrated["research"]=connected
    experiment=research(load())
    if (p.read_bytes() if p.exists() else None)!=before:raise ValueError("ledger changed")
    out=dict(version="0.8.9.1",source_sha=os.getenv("GITHUB_SHA"),authorized=False,decision="NO TRADE",accounting=accounting,integration=integrated,experiment=experiment,readiness="BLOCKED",blockers=["no executable quote adapters","no prospective validation","execution disabled"])
    save("stabilization_report.json",out)
    if any(x["status"]!="research_only" for x in connected.values()) or integrated["risk"]["status"]!="ok" or any(v["audit"]["post_trade_violations"] or v["audit"]["entry_risk_violations"] for row in experiment["folds"] for k,v in row.items() if k.startswith("weekly_")):raise SystemExit(1)
if __name__=="__main__":main()
