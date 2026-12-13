import json, math, hashlib
from pathlib import Path
from datetime import datetime, timezone
from portfolio import save, stamp
from execution import locked

# No producer is approved until its provenance and prospective validation are reviewed.
APPROVED = {}
def weights(records, sources, cutoff, asset, horizon, account):
    scores={}
    for source in sources:
        rows=[r for r in records if r["source"]==source and (r["asset"],r["horizon"],r["account"])==(asset,horizon,account) and stamp(r["issued"])<stamp(r["resolved"])<cutoff]
        rows=sorted(rows,key=lambda r:stamp(r["resolved"]))[-120:]
        if len(rows)<30: continue
        values=[float(r["net_return"]) for r in rows]
        if not all(math.isfinite(v) for v in values): continue
        scores[source]=max(0,sum(values)/len(values))
    total=sum(scores.values())
    return {k:v/total for k,v in scores.items() if v>0} if total else {}

def decide(signals, records, asset, horizon, account, now, approved=None):
    approved=APPROVED if approved is None else approved
    accepted={}; rejected=[]
    for s in signals:
        try:
            src=s["source"]
            if approved.get(src)!=s["version"] or src not in approved: raise ValueError("unvalidated")
            if (s["asset"],s["horizon"],s["account"])!=(asset,horizon,account): raise ValueError("incomparable")
            if not stamp(s["issued"])<=now<stamp(s["expires"]): raise ValueError("expired or future")
            if (stamp(s["expires"])-stamp(s["issued"])).total_seconds()>86400: raise ValueError("excessive lifetime")
            score=float(s["score"]);confidence=float(s["confidence"])
            if not -1<=score<=1 or not 0<=confidence<=1: raise ValueError("invalid score")
            if s.get("regime") not in ("inflation","stress","contraction","stagflation","expansion_or_mixed","unknown"): raise ValueError("invalid regime")
            if src in accepted: raise ValueError("duplicate source")
            accepted[src]=s
        except (ValueError,KeyError,TypeError) as e:
            rejected.append({"source":s.get("source"),"reason":str(e)})
    w=weights(records,accepted,now,asset,horizon,account)
    score=sum(w[k]*float(accepted[k]["score"])*float(accepted[k]["confidence"]) for k in w)
    conflict=any(float(accepted[k]["score"])>=.6 for k in w) and any(float(accepted[k]["score"])<=-.6 for k in w)
    regimes={accepted[k]["regime"] for k in w}
    reason="insufficient validated evidence" if len(w)<2 else "conflicting signals" if conflict else "uncertain regime" if len(regimes)!=1 or "unknown" in regimes else "aggregated"
    candidate=("BUY" if score>=.6 else "SELL" if score<=-.6 else "HOLD") if reason=="aggregated" else "HOLD"
    return dict(asset=asset,horizon=horizon,account=account,time=now.isoformat(),score=score,weights=w,rejected=rejected,regimes=sorted(regimes),candidate=candidate,decision="NO TRADE",reason=reason,mode="shadow",authorized=False)

def walk_forward(records, cases, approved):
    # Each decision uses only outcomes resolved strictly before its timestamp.
    return [decide(c["signals"],records,c["asset"],c["horizon"],c["account"],stamp(c["time"]),approved) for c in sorted(cases,key=lambda c:stamp(c["time"]))]

def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,allow_nan=False,separators=(",",":")).encode()).hexdigest()

def journal(path, decisions):
    path=Path(path)
    with locked(path):
        rows=json.loads(path.read_text()) if path.exists() else []
        prev="0"*64
        for row in rows:
            if row["previous"]!=prev or row["hash"]!=digest({"previous":prev,"decision":row["decision"]}): raise ValueError("journal integrity")
            prev=row["hash"]
        for d in decisions:
            row={"previous":prev,"decision":d};row["hash"]=digest(row);rows.append(row);prev=row["hash"]
        save(path,rows)

if __name__=="__main__":
    now=datetime.now(timezone.utc)
    decisions=[decide([],[],a,h,c,now) for a,h,c in [("GLD","daily","Core"),("GLD","15m","Tactical"),("SPY","15m","Tactical"),("BTC-USD","15m","Tactical")]]
    decisions.sort(key=lambda d:abs(d["score"]),reverse=True)
    journal("signal_journal.json",decisions)
    save("signal_report.json",{"version":"0.8.4","mode":"shadow","approved_sources":APPROVED,"decisions":decisions,"data_status":"no validated producer connected"})
