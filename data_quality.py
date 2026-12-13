"""Fail-closed quality gate. Provider adapters must supply normalized, trusted observations."""
import json, hashlib, hmac
from datetime import datetime,timezone
from pathlib import Path
from portfolio import dec,stamp,save,equity
from execution import quote,locked,ASSETS

def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def verify_ledger(s):
    if set(s["accounts"])!={"Core","Tactical"} or any(dec(x)<0 for x in s["accounts"].values()): raise ValueError("cash integrity")
    if set(s["positions"])!=set(s["marks"]): raise ValueError("mark integrity")
    ids=set();last=None
    for o in s["orders"]:
        if o["id"] in ids: raise ValueError("duplicate ledger id")
        ids.add(o["id"])
        t=stamp(o["time"])
        if last and t<last: raise ValueError("ledger chronology")
        last=t
        original={k:v for k,v in o.items() if k not in ("digest","realized_eur")}
        if not hmac.compare_digest(digest(original),o["digest"]): raise ValueError("order digest")
    for k,p in s["positions"].items():
        if k.split(":")[0] not in s["accounts"] or dec(p["qty"])<=0 or dec(p["basis"])<0 or dec(s["marks"][k]["eur"])<=0: raise ValueError("position integrity")
        stamp(s["marks"][k]["time"])
    if dec(s["peak"])<10000 or equity(s)>dec(s["peak"]): raise ValueError("peak integrity")
    realized=sum((dec(o["realized_eur"]) for o in s["orders"]),dec(0))
    basis=sum((dec(p["basis"]) for p in s["positions"].values()),dec(0))
    if abs(sum(map(dec,s["accounts"].values()))+basis-10000-realized)>dec(".000001"): raise ValueError("accounting identity")
    return digest(s)

def assess(asset,observations,history,registry,stats,now=None):
    now=now or datetime.now(timezone.utc)
    issues=[];valid=[];seen=set()
    # Registry is operator-controlled; group identifies underlying feed, not brand.
    for q in observations:
        src=q.get("source","unknown")
        if src in seen: issues.append("duplicate source:"+src);continue
        seen.add(src)
        rec=stats.setdefault(src,{"accepted":0,"rejected":0,"comparisons":0,"agreements":0})
        try:
            meta=registry[src]
            if asset not in ASSETS or q["asset"]!=asset or q["instrument"]!=meta["instruments"][asset] or q["currency"]!="USD" or q["price_type"]!="mid" or q["volume_window_seconds"]!=900: raise ValueError("incomparable")
            if not meta["enabled"]: raise ValueError("disabled source")
            quote(q,now)
            valid.append((q,meta));rec["accepted"]+=1
        except (KeyError,ValueError,ArithmeticError,TypeError):
            rec["rejected"]+=1;issues.append("invalid source:"+src)
    def result(reason,selected=None):
        return {"decision":"PASS" if selected else "NO TRADE","reason":reason,"issues":issues,"selected":selected,"time":now.isoformat(),"asset":asset}
    if not valid: return result("no fresh comparable source")
    # Require 15 completed, consecutive 15-minute bars of the same instrument.
    try:
        if len(history)<15: raise ValueError()
        bars=history[-15:];prev=None;tr=[]
        for b in bars:
            t=stamp(b["time"]);hi,lo,c=map(dec,[b["high"],b["low"],b["close"]])
            if b["asset"]!=asset or b["instrument"]!=valid[0][0]["instrument"] or b["currency"]!="USD" or not 0<lo<=c<=hi or (now-t).total_seconds()<900: raise ValueError()
            if prev:
                if (t-prev[0]).total_seconds()!=900: raise ValueError()
                tr.append(max(hi-lo,abs(hi-prev[1]),abs(lo-prev[1])))
            prev=(t,c)
        atr=sum(tr)/len(tr)
        if atr<=0 or (now-prev[0]).total_seconds()>1800: raise ValueError()
    except (KeyError,ValueError,ArithmeticError,TypeError): return result("ATR history invalid or unavailable")
    for q,m in valid:
        if abs(dec(q["mid"])-prev[1])>5*atr: return result("ATR anomaly")
    for i,(a,ma) in enumerate(valid):
        for b,mb in valid[i+1:]:
            if a["instrument"]!=b["instrument"] or ma["group"]==mb["group"]: continue
            if abs((stamp(a["time"])-stamp(b["time"])).total_seconds())>60: continue
            if abs((stamp(a["fx_time"])-stamp(b["fx_time"])).total_seconds())>60: continue
            agree=abs(dec(a["mid"])-dec(b["mid"]))/min(dec(a["mid"]),dec(b["mid"]))<=dec(".005") and abs(dec(a["fx"])-dec(b["fx"]))/min(dec(a["fx"]),dec(b["fx"]))<=dec(".005")
            for q in (a,b):
                rec=stats[q["source"]];rec["comparisons"]+=1;rec["agreements"]+=int(agree)
            if not agree: return result("source disagreement")
    candidates=[]
    for a,ma in valid:
        if any(a["instrument"]==b["instrument"] and ma["group"]!=mb["group"] and abs((stamp(a["time"])-stamp(b["time"])).total_seconds())<=60 and abs((stamp(a["fx_time"])-stamp(b["fx_time"])).total_seconds())<=60 for b,mb in valid):
            candidates.append((a,ma))
    if not candidates: return result("independent confirmation unavailable")
    def rank(pair):
        q,m=pair;v=stats[q["source"]]
        return (m["priority"],-(v["accepted"]+1)/(v["accepted"]+v["rejected"]+2))
    selected=min(candidates,key=rank)[0]
    return result("confirmed",selected)

def append_audit(state,event):
    prev=state["events"][-1]["hash"] if state["events"] else "0"*64
    row={"previous":prev,"event":event};row["hash"]=digest(row);state["events"].append(row)
def verify_audit(state):
    prev="0"*64
    for row in state["events"]:
        if row["previous"]!=prev or row["hash"]!=digest({"previous":prev,"event":row["event"]}): raise ValueError("audit chain broken")
        prev=row["hash"]
def run_gate(path,ledger,asset,observations,history,registry,now=None):
    path=Path(path)
    with locked(path):
        state=json.loads(path.read_text()) if path.exists() else {"events":[],"stats":{},"breaker":False}
        verify_audit(state)
        try:
            fingerprint=verify_ledger(ledger)
            event=assess(asset,observations,history,registry,state["stats"],now)
            event["ledger_sha256"]=fingerprint
        except (ValueError,KeyError,ArithmeticError,TypeError):
            event={"decision":"NO TRADE","reason":"ledger integrity failure","asset":asset}
        if event["decision"]!="PASS": state["breaker"]=True
        if state["breaker"]: event["decision"]="NO TRADE";event["selected"]=None;event["breaker_latched"]=True
        append_audit(state,event);save(path,state)
        return event
if __name__=="__main__":
    ledger=json.loads(Path("portfolio_ledger.json").read_text())
    if ledger["mode"]!="paper_disabled" or not ledger["suspended"]: raise ValueError("must remain disabled")
    # No live provider pair configured yet. Persist a fail-closed diagnostic.
    event=run_gate("quality_audit.json",ledger,"GLD",[],[],{})
    save("quality_report.json",{"version":"0.8.2","mode":"paper_disabled","provider_status":"not configured","gate":event})
