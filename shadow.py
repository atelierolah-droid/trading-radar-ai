"""Research only. Never imports or writes the execution ledger."""
import os,json,hashlib
from datetime import datetime,timezone
from pathlib import Path
import numpy as np
from adaptive_multi import load,ASSETS,save
from low_turnover import prepare
CAP=.25
RISK=.005
FEE=.001
COST=.001
def digest(d):
    return hashlib.sha256(json.dumps(d,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def initial():
    return dict(version="0.9",core_cash=8000.,tactical_cash=2000.,positions={},journal=[],peak=8000.,halted=False,benchmark=None)
def verify(s):
    prev=""
    for e in s["journal"]:
        if e["previous"]!=prev or digest({k:v for k,v in e.items() if k!="hash"})!=e["hash"]:raise ValueError("journal integrity")
        prev=e["hash"]
    if s["journal"] and s["journal"][-1]["state_hash"]!=digest({k:v for k,v in s.items() if k!="journal"}):raise ValueError("state integrity")
def advance(s,d,now):
    verify(s)
    f=prepare(d);o,h,l,c,atr,strength,trend,defensive,corr,calendar=f
    date=str(d.index[-1])[:10]
    if date>=now.date().isoformat():raise ValueError("incomplete daily session")
    if s["journal"] and date<=s["journal"][-1]["session"]:return s
    if len(d)<250 or not np.isfinite(d.to_numpy()).all() or (d<=0).any().any():raise ValueError("invalid history")
    if np.any(h<np.maximum(o,c)) or np.any(l>np.minimum(o,c)):raise ValueError("invalid OHLC")
    prices=dict(zip(ASSETS,map(float,c[-1])))
    # Observational signals only: no synthetic fills from already known prices.
    # Record a proposed allocation, then evaluate its subsequent price movement.
    prev=s["journal"][-1] if s["journal"] else None
    outcome=None
    if prev:
        outcome={a:prices[a]/prev["prices"][a]-1 for a in ASSETS}
    equity=s["core_cash"]+sum(p["qty"]*prices[a] for a,p in s["positions"].items())
    s["peak"]=max(s["peak"],equity)
    s["halted"]=s["halted"] or equity<=.9*s["peak"]
    # No executable quotes: virtual balances remain cash. Track a separate passive
    # research reference using first observed close, not an executable fill.
    if s["benchmark"] is None:s["benchmark"]={a:8000*CAP/5/prices[a] for a in ASSETS}
    benchmark=8000*(1-CAP)+sum(s["benchmark"][a]*prices[a] for a in ASSETS)
    signals={}
    for j,a in enumerate(ASSETS):
        distance=4*float(atr[-1,j])
        budget=min(8000*CAP/5,8000*RISK/(distance/prices[a]+2*(FEE+COST))) if 0<distance<prices[a] else 0.
        signals[a]={"candidate":"OBSERVE" if budget>=25 and not s["halted"] else "NO TRADE","notional_ceiling_eur":budget,"stop_distance_eur":distance,"authorized":False}
    e=dict(session=date,issued_utc=now.isoformat(),prices=prices,signals=signals,previous_outcome=outcome,core_equity=equity,tactical_equity=s["tactical_cash"],passive_reference=benchmark,decision="NO TRADE",authorized=False,previous=prev["hash"] if prev else "",state_hash=digest({k:v for k,v in s.items() if k!="journal"}))
    e["hash"]=digest(e);s["journal"].append(e);return s
def main():
    p=Path("shadow_state.json")
    s=json.loads(p.read_text()) if p.exists() else initial()
    s=advance(s,load(),datetime.now(timezone.utc))
    save(p,s)
    save("shadow_report.json",dict(version="0.9",authorized=False,decision="NO TRADE",sessions=len(s["journal"]),journal=s["journal"],core_cash=s["core_cash"],tactical_cash=s["tactical_cash"],limitations=["Daily reference data, not executable quotes","No simulated fills until prospective fill model validated","Tactical remains cash","Passive reference excludes costs","No historical backfill"]))
if __name__=="__main__":main()
