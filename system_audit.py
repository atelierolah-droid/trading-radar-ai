import os,json,hashlib,io,zipfile
from pathlib import Path
from decimal import Decimal as D
import requests
from portfolio import initial,save,dec
from end_to_end import reconcile
from integration import integrate
from global_risk import historical
PINS={
"macro":(49161840721,16696212587,"macro-v0661","011275ae7b3b748dbac72ca6e45ebb8f8a1f6a23","macro-validation-report"),
"tactical":(49161898004,16696448818,"tactical-v074","53deb4d6eeb36e09b509b60cec6f910c1c242cd8","tactical-validation-report"),
"core":(49170580851,16700365720,"profitability-v0872","9f08bfab674e8ea58614a3e291124b90a0c965d8","low-turnover-report"),
"integration":(49171117356,16699559847,"integration-v088","45335010a2fd21ced60a58d38dc23f0d0eb10aca","integration-report"),
"live":(49150582186,16691183943,"live-data-v0852","05fc5cbc863cc14dbfb98494d4bf0551da9365ed","live-data-validation")}
def import_reports(token,root):
    base="https://api.github.com/repos/atelierolah-droid/trading-radar-ai"
    session=requests.Session();session.headers.update(Authorization="Bearer "+token,Accept="application/vnd.github+json")
    out={}
    for name,(run,aid,branch,sha,label) in PINS.items():
        try:
            def get(path):
                x=session.get(base+path,timeout=30);x.raise_for_status();return x
            m=get(f"/actions/runs/{run}").json()
            if (m["status"],m["conclusion"],m["head_branch"],m["head_sha"])!=("completed","success",branch,sha):raise ValueError("run mismatch")
            a=get(f"/actions/artifacts/{aid}").json()
            if a["name"]!=label or a["expired"] or a["workflow_run"]["id"]!=run:raise ValueError("artifact mismatch")
            raw=get(f"/actions/artifacts/{aid}/zip").content
            digest=hashlib.sha256(raw).hexdigest()
            if a.get("digest") and a["digest"]!="sha256:"+digest:raise ValueError("archive digest mismatch")
            files=[]
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                if sum(x.file_size for x in z.infolist())>100_000_000:raise ValueError("archive too large")
                for i in z.infolist():
                    if not i.filename.endswith(".json"):continue
                    data=z.read(i);d=json.loads(data)
                    if not isinstance(d,dict):continue
                    if d.get("source_sha") and d["source_sha"]!=sha:raise ValueError("report commit mismatch")
                    target=root/(name+"-"+Path(i.filename).name)
                    target.write_bytes(data)
                    files.append({"file":target.name,"version":d.get("version"),"sha256":hashlib.sha256(data).hexdigest(),"source_sha":d.get("source_sha")})
            if not files:raise ValueError("no JSON reports")
            out[name]={"status":"research_only","run":run,"artifact":aid,"commit":sha,"archive_sha256":digest,"files":files,"authorized":False}
        except Exception as e:out[name]={"status":"unavailable","error":type(e).__name__,"authorized":False}
    return out
def replay(s):
    reconcile(s)
    cash={"Core":D(8000),"Tactical":D(2000)};positions={}
    for o in s["orders"]:
        a=o["account"];k=a+":"+o["asset"];q=dec(o["qty"]);v=q*dec(o["price"])*dec(o["fx_eur_per_quote"]);fee=dec(o["fee_eur"])
        if q<=0 or v<=0 or fee<0:raise ValueError("invalid order values")
        qty,basis=positions.get(k,(D(0),D(0)))
        if o["side"]=="BUY":
            cash[a]-=v+fee;qty+=q;basis+=v+fee;realized=D(0)
        elif o["side"]=="SELL" and q<=qty and fee<=v:
            cost=basis*q/qty;cash[a]+=v-fee;qty-=q;basis-=cost;realized=v-fee-cost
        else:raise ValueError("invalid replay sale")
        if cash[a]<0 or abs(realized-dec(o["realized_eur"]))>D(".000001"):raise ValueError("replay accounting")
        if qty:positions[k]=(qty,basis)
        else:positions.pop(k,None)
    if any(abs(cash[a]-dec(s["accounts"][a]))>D(".000001") for a in cash):raise ValueError("cash replay mismatch")
    if set(positions)!=set(s["positions"]):raise ValueError("position replay mismatch")
    for k,(q,b) in positions.items():
        if abs(q-dec(s["positions"][k]["qty"]))>D(".000001") or abs(b-dec(s["positions"][k]["basis"]))>D(".000001"):raise ValueError("basis replay mismatch")
    return {"status":"ok","orders":len(s["orders"]),"cash":{a:str(v) for a,v in cash.items()},"limitations":"Replay of fills, not independent authentication or historical mark replay."}
def main():
    root=Path("audit_imports");root.mkdir(exist_ok=True)
    imported=import_reports(os.environ["GH_TOKEN"],root)
    p=Path("portfolio_ledger.json");before=p.read_bytes() if p.exists() else None
    s=json.loads(before) if before else initial()
    accounting=replay(s)
    try:ret=historical()
    except Exception:ret=None
    integration=integrate(".",ret)
    from benchmark_audit import investigate
    benchmark=investigate()
    if (p.read_bytes() if p.exists() else None)!=before:raise ValueError("ledger mutation")
    out=dict(version="0.8.9",source_sha=os.getenv("GITHUB_SHA"),authorized=False,decision="NO TRADE",imports=imported,accounting=accounting,integration=integration,benchmark=benchmark,readiness="BLOCKED",blockers=["no approved prospective strategy","no executable quote adapters","execution disabled"])
    save("system_audit_report.json",out)
    if any(x["status"]!="research_only" for x in imported.values()) or integration["risk"]["status"]!="ok":raise SystemExit(1)
if __name__=="__main__":main()
