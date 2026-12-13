"""Research fills only; never accesses principal ledger or broker."""
import os,json,math
from pathlib import Path
from datetime import datetime,timezone
import numpy as np
import pandas as pd
import exchange_calendars as xc
from adaptive_multi import load,ASSETS,GROUP,save
from low_turnover import prepare
from shadow import digest
CAP=.25
FEE=COST=.001
RISK=.005
def initial():
    return dict(version="0.9.1",cash=8000.,tactical_cash=2000.,positions={},orders=[],journal=[],pending=None,peak=8000.,halted=False,benchmark=None,cooldown={})
def verify(s):
    prev=""
    for e in s["journal"]:
        if e["previous"]!=prev or digest({k:v for k,v in e.items() if k!="hash"})!=e["hash"]:raise ValueError("journal integrity")
        prev=e["hash"]
    if s["journal"] and s["journal"][-1]["state_hash"]!=digest({k:v for k,v in s.items() if k!="journal"}):raise ValueError("state integrity")
    cash=8000.;pos={}
    for e in s["orders"]:
        a=e["asset"];q=e["qty"];v=q*e["fill"];fee=e["fee"]
        if not all(math.isfinite(z) for z in (q,v,fee)) or q<=0 or v<=0 or fee<0:raise ValueError("invalid fill")
        old,basis=pos.get(a,(0.,0.))
        if e["side"]=="BUY":cash-=v+fee;pos[a]=(old+q,basis+v+fee)
        elif e["side"]=="SELL" and q<=old+1e-9:
            cost=basis*q/old;cash+=v-fee
            if abs(e["realized"]-(v-fee-cost))>1e-6:raise ValueError("realized mismatch")
            if old-q<1e-9:pos.pop(a)
            else:pos[a]=(old-q,basis-cost)
        else:raise ValueError("invalid side or short")
        if cash< -1e-6:raise ValueError("negative cash")
    if abs(cash-s["cash"])>1e-6 or set(pos)!=set(s["positions"]) or s["tactical_cash"]!=2000:raise ValueError("ledger mismatch")
    for a,(q,b) in pos.items():
        if abs(q-s["positions"][a]["qty"])>1e-6 or abs(b-s["positions"][a]["basis"])>1e-6:raise ValueError("position mismatch")
def trade(s,a,q,p,session,reason):
    if not math.isfinite(q) or not math.isfinite(p) or p<=0:raise ValueError("invalid quote or quantity")
    if not q:return
    fill=p*(1+COST if q>0 else 1-COST);v=abs(q)*fill;fee=v*FEE;realized=0.
    if q>0:
        if a in s["positions"] or v+fee>s["cash"]+1e-8:raise ValueError("invalid buy")
        s["cash"]-=v+fee;s["positions"][a]=dict(qty=q,basis=v+fee,stop=0.)
    else:
        x=s["positions"][a];n=-q
        if n>x["qty"]+1e-9:raise ValueError("short")
        basis=x["basis"]*n/x["qty"];realized=v-fee-basis;s["cash"]+=v-fee
        x["qty"]-=n;x["basis"]-=basis
        if x["qty"]<1e-9:del s["positions"][a]
    s["orders"].append(dict(asset=a,qty=abs(q),side="BUY" if q>0 else "SELL",fill=fill,fee=fee,slippage=abs(q)*abs(fill-p),session=session,reason=reason,realized=realized,authorized=False))
def advance(s,d,now):
    verify(s)
    if len(d)<250 or not d.index.is_unique or not d.index.is_monotonic_increasing or not np.isfinite(d.to_numpy()).all() or (d<=0).any().any():raise ValueError("invalid data")
    o,h,l,c,atr,strength,trend,defensive,corr,calendar=prepare(d)
    if np.any(h<np.maximum(o,c)) or np.any(l>np.minimum(o,c)):raise ValueError("OHLC")
    cal=xc.get_calendar("XNYS")
    date=pd.Timestamp(d.index[-1]);session=date.date().isoformat()
    if not cal.is_session(date) or cal.session_close(date).to_pydatetime()>=now:raise ValueError("incomplete session")
    if s["journal"] and session<=s["journal"][-1]["session"]:return s
    nxt=cal.next_session(date);target=nxt.date().isoformat()
    prices=dict(zip(ASSETS,map(float,c[-1])))
    def equity(p):return s["cash"]+sum(x["qty"]*p[a] for a,x in s["positions"].items())
    p=s["pending"];status="initial";start=len(s["orders"])
    if p:
        if p["target"]!=session:raise ValueError("missed session: freeze, no backfill")
        if datetime.fromisoformat(p["issued"])>=cal.session_open(date).to_pydatetime():raise ValueError("late signal")
        op=dict(zip(ASSETS,map(float,o[-1])));eq=equity(op)
        s["peak"]=max(s["peak"],eq);s["halted"]|=eq<=.9*s["peak"]
        daily=eq<=.98*s["journal"][-1]["equity"]
        for a,x in list(s["positions"].items()):
            if s["halted"] or daily or op[a]<=x["stop"]:
                trade(s,a,-x["qty"],op[a],session,"risk_exit");s["cooldown"][a]=session
        def limits():
            masks=[(set(ASSETS),CAP)]
            masks += [(set(a for a in ASSETS if GROUP[a]==g),.2) for g in set(GROUP.values())]
            masks += [(set(a for j,a in enumerate(ASSETS) if j==i or p["related"][i][j]),.2) for i in range(5)]
            masks += [({a},.1) for a in ASSETS]
            return masks
        def exposure(mask):return sum(x["qty"]*op[a] for a,x in s["positions"].items() if a in mask)
        # Conservative liquidation rather than permitting an observed open breach.
        if any(exposure(m)>lim*equity(op)+1e-8 for m,lim in limits()):
            for a,x in list(s["positions"].items()):trade(s,a,-x["qty"],op[a],session,"concentration_exit");s["cooldown"][a]=session
            daily=True
        if p["weekly"] and not s["halted"] and not daily:
            for a in ASSETS:
                if a in s["positions"]:continue
                last=s["cooldown"].get(a)
                if last and len(cal.sessions_in_range(pd.Timestamp(last),date))<=6:continue
                eq=equity(op);dist=p["distance"][a]
                if not 0<dist<op[a]:continue
                k=COST+FEE+COST*FEE
                room=min((lim*eq-exposure(m))/(int(a in m)+lim*k) for m,lim in limits())
                n=min(room,CAP*eq/5,s["cash"]/(1+k),RISK*eq/(dist/op[a]+2*(FEE+COST)+COST*FEE))
                if n<25:continue
                trade(s,a,n/op[a],op[a],session,"weekly_entry");s["positions"][a]["stop"]=op[a]-dist
                if any(exposure(m)>lim*equity(op)+1e-7 for m,lim in limits()):raise ValueError("post fill risk")
        for a,x in list(s["positions"].items()):
            j=ASSETS.index(a)
            if l[-1,j]<=x["stop"]:
                trade(s,a,-x["qty"],x["stop"],session,"stop");s["cooldown"][a]=session
            else:x["stop"]=max(x["stop"],float(h[-1,j])-p["distance"][a])
        if s["benchmark"] is None:
            n=8000*CAP/5
            s["benchmark"]={"cash":8000-5*n*(1+COST)*(1+FEE),"qty":{a:n/op[a] for a in ASSETS}}
        status="evaluated"
    eq=equity(prices);net_eq=s["cash"]+sum(x["qty"]*prices[a]*(1-COST)*(1-FEE) for a,x in s["positions"].items());s["peak"]=max(s["peak"],eq);s["halted"]|=eq<=.9*s["peak"]
    # New plan uses only data available at issue time, including today's completed bar.
    tr=np.maximum(h-l,np.maximum(abs(h-np.vstack([c[0],c[:-1]])),abs(l-np.vstack([c[0],c[:-1]]))))
    dist=dict(zip(ASSETS,map(float,4*tr[-14:].mean(axis=0))))
    rr=pd.DataFrame(c).pct_change().tail(120).corr(min_periods=60).to_numpy()
    related=((rr>=.75)|~np.isfinite(rr)).tolist()
    s["pending"]=dict(target=target,issued=now.isoformat(),weekly=date.to_period("W")!=nxt.to_period("W"),distance=dist,related=related)
    if now>=cal.session_open(nxt).to_pydatetime():raise ValueError("cannot issue prospective plan after next open")
    bench=s["benchmark"];bv=8000. if bench is None else bench["cash"]+sum(q*prices[a]*(1-COST)*(1-FEE) for a,q in bench["qty"].items())
    e=dict(session=session,issued=now.isoformat(),status=status,equity=eq,net_equity=net_eq,benchmark=bv,net_excess=net_eq-bv,drawdown=eq/s["peak"]-1,exposure=sum(x["qty"]*prices[a] for a,x in s["positions"].items())/eq,actions=[{"asset":a,"action":([x["side"] for x in s["orders"][start:] if x["asset"]==a] or ["HOLD"])} for a in ASSETS],decision="NO TRADE",authorized=False,previous=s["journal"][-1]["hash"] if s["journal"] else "",state_hash=digest({k:v for k,v in s.items() if k!="journal"}))
    e["hash"]=digest(e);s["journal"].append(e);verify(s);return s
def main():
    p=Path("prospective_state.json");s=json.loads(p.read_text()) if p.exists() else initial()
    s=advance(s,load(),datetime.now(timezone.utc));save(p,s)
    save("prospective_report.json",dict(version="0.9.1",source_sha=os.getenv("GITHUB_SHA"),authorized=False,decision="NO TRADE",state=s,limitations=["Research fills inferred from daily OHLC, not executable quotes","Missed sessions freeze rather than backfill","Weekly reference variant liquidates on concentration breach instead of partial trimming","Tactical cash only","Passive reference same initial allocation, no stops","Daily gaps and drift can exceed risk limits"]))
if __name__=="__main__":main()
