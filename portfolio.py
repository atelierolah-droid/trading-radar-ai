"""Paper ledger only. No broker, no automatic orders. Single-writer atomic persistence."""
import json, os, tempfile, hashlib
from pathlib import Path
from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone

D=Decimal
def dec(x):
    v=D(str(x))
    if not v.is_finite(): raise ValueError("nonfinite")
    return v
def stamp(x):
    t=datetime.fromisoformat(x.replace("Z","+00:00"))
    if t.tzinfo is None: raise ValueError("timezone required")
    return t.astimezone(timezone.utc)
def initial():
    return {"version":"0.8","mode":"paper_disabled","suspended":True,"accounts":{"Core":"8000","Tactical":"2000"},"positions":{},"orders":[],"marks":{},"peak":"10000","history":[]}
def equity(s):
    return sum(map(dec,s["accounts"].values()))+sum(dec(p["qty"])*dec(s["marks"][k]["eur"]) for k,p in s["positions"].items())
def apply(s,o,*,authorized=False):
    # Explicit manual authorization only; caller must serialize writers.
    import copy
    s=copy.deepcopy(s)
    if not authorized or s["suspended"]: raise ValueError("paper execution disabled")
    if s["mode"]!="paper_manual": raise ValueError("manual mode required")
    if not isinstance(o["id"],str) or not o["id"].strip(): raise ValueError("order id required")
    digest=hashlib.sha256(json.dumps(o,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    for old in s["orders"]:
        if old["id"]==o["id"]:
            if old["digest"]!=digest: raise ValueError("duplicate id conflict")
            return s
    account=o["account"];asset=o["asset"];side=o["side"];k=account+":"+asset
    if account not in s["accounts"] or not asset or ":" in asset or side not in ("BUY","SELL"): raise ValueError("invalid order")
    t=stamp(o["time"]); now=datetime.now(timezone.utc)
    if t>now or (now-t).total_seconds()>900: raise ValueError("stale execution")
    if s["orders"] and t<stamp(s["orders"][-1]["time"]): raise ValueError("out of order")
    q,price,fx,fee=map(dec,[o["qty"],o["price"],o["fx_eur_per_quote"],o["fee_eur"]])
    if min(q,price,fx)<=0 or fee<0 or not o.get("reason"): raise ValueError("invalid execution")
    eur=price*fx;value=q*eur;cash=dec(s["accounts"][account]);p=s["positions"].get(k,{"qty":"0","basis":"0"})
    qty,basis=dec(p["qty"]),dec(p["basis"])
    # All held positions must have fresh marks before increasing exposure.
    if side=="BUY":
        for mark in s["marks"].values():
            age=(t-stamp(mark["time"])).total_seconds()
            if age<0 or age>900: raise ValueError("stale mark")
    s["marks"][k]={"eur":str(eur),"time":o["time"]}
    eq=equity(s);peak=max(dec(s["peak"]),eq)
    realized=D(0)
    if side=="BUY":
        if eq<=peak*D(".9"): raise ValueError("drawdown halt")
        if value+fee>cash: raise ValueError("insufficient cash")
        exposure=sum(dec(p["qty"])*dec(s["marks"][j]["eur"]) for j,p in s["positions"].items())
        if exposure+value> D(".30")*(eq-fee): raise ValueError("global exposure cap")
        cash-=value+fee;qty+=q;basis+=value+fee
    else:
        if q>qty or fee>value: raise ValueError("invalid sale")
        cost=basis*q/qty;realized=value-fee-cost;basis-=cost;qty-=q;cash+=value-fee
    s["accounts"][account]=str(cash)
    if qty: s["positions"][k]={"qty":str(qty),"basis":str(basis)}
    else: s["positions"].pop(k,None);s["marks"].pop(k,None)
    s["orders"].append({**o,"digest":digest,"realized_eur":str(realized)})
    s["peak"]=str(max(peak,equity(s)))
    if equity(s)<=dec(s["peak"])*D(".9"): s["suspended"]=True
    s["history"].append({"time":o["time"],"equity_eur":str(equity(s))})
    return s
def save(path,s):
    path=Path(path)
    with tempfile.NamedTemporaryFile(mode="w",dir=path.parent,delete=False) as f:
        json.dump(s,f,indent=2,allow_nan=False);f.flush();os.fsync(f.fileno());tmp=f.name
    os.replace(tmp,path)
def report(s):
    eq=equity(s)
    return {"version":"0.8","mode":s["mode"],"suspended":s["suspended"],"cash":s["accounts"],"equity_eur":str(eq),"realized_eur":str(sum((dec(o["realized_eur"]) for o in s["orders"]),D(0))),"unrealized_eur":str(sum((dec(p["qty"])*dec(s["marks"][k]["eur"])-dec(p["basis"]) for k,p in s["positions"].items()),D(0))),"fees_eur":str(sum((dec(o["fee_eur"]) for o in s["orders"]),D(0))),"drawdown_pct":str((eq/dec(s["peak"])-1)*100),"positions":s["positions"],"orders":s["orders"],"history":s["history"]}
if __name__=="__main__":
    p=Path("portfolio_ledger.json")
    s=json.loads(p.read_text()) if p.exists() else initial()
    if not p.exists(): save(p,s)
    save("portfolio_report.json",report(s))
