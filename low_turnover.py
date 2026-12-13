"""Research only. All decisions use completed prior sessions."""
import os
import numpy as np
import pandas as pd
from adaptive_multi import ASSETS,GROUP,FEE,COST,load,features,save
def prepare(d):
    o,h,l,c=[d.xs(k,axis=1,level=1).loc[:,list(ASSETS)].to_numpy(float) for k in ("Open","High","Low","Close")]
    _,atr,_,returns=features(d)
    close=pd.DataFrame(c,index=d.index,columns=ASSETS)
    strength=close.pct_change(120).shift().to_numpy()
    trend=(close>close.rolling(200).mean()).shift().fillna(False).to_numpy(bool)
    defensive=(close.SPY<close.SPY.rolling(200).mean()).shift().fillna(True).to_numpy(bool)
    corr=np.array([returns.iloc[max(0,i-119):i+1].corr(min_periods=60).to_numpy() for i in range(len(d))])
    dates=pd.DatetimeIndex(d.index)
    week=dates.to_period("W");month=dates.to_period("M")
    return o,h,l,c,atr,strength,trend,defensive,corr,{"weekly":np.r_[True,week[1:]!=week[:-1]],"monthly":np.r_[True,month[1:]!=month[:-1]]}
def simulate(f,a,b,period,policy,cap=.3,risk=.005,cost=COST):
    o,h,l,c,atr,strength,trend,defensive,corr,calendar=f
    cash=peak=8000.;q=np.zeros(5);stop=q.copy();ready=np.zeros(5,int)
    fees=friction=turnover=0.;orders=0;halt=False;curve=[cash]
    audit=dict(open_drift_days=0,close_drift_days=0,post_trade_violations=0,entry_risk_violations=0,max_open_exposure=0.,max_close_exposure=0.,max_group=0.,max_related=0.,max_asset=0.,daily_blocks=0)
    def trade(j,n,p):
        nonlocal cash,fees,friction,turnover,orders
        v=abs(n)*p;fill=v*(1+cost if n>0 else 1-cost)
        cash+=(-fill if n>0 else fill)-fill*FEE
        q[j]+=n;fees+=fill*FEE;friction+=v*cost;turnover+=v;orders+=1
        if abs(q[j])<1e-10:q[j]=0.
    for i in range(a,b):
        groups=[np.array([GROUP[s]==g for s in ASSETS]) for g in sorted(set(GROUP.values()))]
        related=[(corr[i,j]>=.75)|~np.isfinite(corr[i,j])|(np.arange(5)==j) for j in range(5)]
        masks=[(np.ones(5,bool),cap)]+[(m,.2) for m in groups+related]+[(np.arange(5)==j,.1) for j in range(5)]
        def ratios(p):
            v=q*p;eq=cash+v.sum()
            return eq,v,[float(v[m].sum()/eq) for m,_ in masks]
        def breach(p):
            return any(x>lim+1e-9 for x,(_,lim) in zip(ratios(p)[2],masks))
        eq,v,rr=ratios(o[i]);audit["max_open_exposure"]=max(audit["max_open_exposure"],rr[0])
        audit["open_drift_days"]+=int(breach(o[i]))
        peak=max(peak,eq);halt=halt or eq<=peak*.9
        daily=eq<=curve[-1]*.98;audit["daily_blocks"]+=int(daily)
        exited=set()
        for j in range(5):
            if q[j] and (halt or daily or o[i,j]<=stop[j]):
                trade(j,-q[j],o[i,j]);ready[j]=i+6;exited.add(j)
        # Mandatory reductions, even outside scheduled rebalances.
        for _ in range(32):
            if not breach(o[i]):break
            for mask,limit in masks:
                eq,v,_=ratios(o[i]);excess=v[mask].sum()-limit*eq
                if excess>1e-8:
                    factor=min(1.,(excess+1e-7)/(v[mask].sum()*(1-limit*(cost+FEE))))
                    for j in np.flatnonzero(mask & (q>0)):trade(j,-q[j]*factor,o[i,j])
        if breach(o[i]):
            for j in np.flatnonzero(q>0):trade(j,-q[j],o[i,j])
            halt=True
        if breach(o[i]):audit["post_trade_violations"]+=1
        if not halt and not daily and policy!="cash" and (i==a or calendar[period][i]):
            ranked=sorted(range(5),key=lambda j:(-np.nan_to_num(strength[i,j],nan=-1e9),j))
            if policy=="reference":selected=list(range(5))
            else:
                selected=[j for j in ranked if trend[i,j] and strength[i,j]>0 and (policy!="adaptive" or not defensive[i] or j<2)][:3]
            for j in range(5):
                if q[j] and j not in selected:trade(j,-q[j],o[i,j]);ready[j]=i+6;exited.add(j)
            for j in selected:
                if q[j] or j in exited or i<ready[j]:continue
                p=o[i,j];distance=4*atr[i,j]
                if not 0<distance<p:continue
                eq,v,_=ratios(o[i])
                entrycost=cost+FEE+cost*FEE
                room=min((lim*eq-v[m].sum())/(float(m[j])+lim*entrycost) for m,lim in masks)
                # Allocate less in defensive regimes, never increase the risk ceiling.
                target=cap/(5 if policy=="reference" else 3)*eq
                if policy=="adaptive" and defensive[i]:target*=.5
                loss=distance/p+2*(cost+FEE)+cost*FEE
                n=min(room,target,cash/(1+entrycost),eq*risk/loss)
                if n<25:continue
                if n*loss>eq*risk+1e-8:audit["entry_risk_violations"]+=1;continue
                trade(j,n/p,p);stop[j]=p-distance
                if breach(o[i]):audit["post_trade_violations"]+=1
        for j in range(5):
            if q[j]:
                if l[i,j]<=stop[j]:trade(j,-q[j],stop[j]);ready[j]=i+6
                else:stop[j]=max(stop[j],h[i,j]-4*atr[i,j])
        eq,v,rr=ratios(c[i]);audit["max_close_exposure"]=max(audit["max_close_exposure"],rr[0])
        audit["max_group"]=max(audit["max_group"],*rr[1:4]);audit["max_related"]=max(audit["max_related"],*rr[4:9]);audit["max_asset"]=max(audit["max_asset"],*rr[9:])
        audit["close_drift_days"]+=int(breach(c[i]))
        peak=max(peak,eq);halt=halt or eq<=peak*.9;curve.append(eq)
    for j in range(5):
        if q[j]:trade(j,-q[j],c[b-1,j])
    curve[-1]=cash
    v=np.asarray(curve);ret=v[1:]/v[:-1]-1
    return dict(return_pct=float((cash/8000-1)*100),drawdown_pct=float((v/np.maximum.accumulate(v)-1).min()*100),sharpe=float(ret.mean()/ret.std()*np.sqrt(252)) if ret.std()>0 else 0.,orders=orders,fees_eur=fees,friction_eur=friction,turnover_eur=turnover,halted=bool(halt),audit=audit)
def eligible(v):
    return v["orders"]>=4 and v["return_pct"]>0 and v["drawdown_pct"]>=-10 and not v["halted"] and not v["audit"]["post_trade_violations"] and not v["audit"]["entry_risk_violations"]
def score(v):
    return v["return_pct"]+v["drawdown_pct"]+2*v["sharpe"]-.1*v["turnover_eur"]/8000
def research(d):
    f=prepare(d);edges=[int(len(d)*x) for x in (.4,.55,.7,.85,1)];folds=[]
    for a,b in zip(edges,edges[1:]):
        inner=[max(200,int(a*x)) for x in (.4,.6,.8,1)];trials=[]
        for period in ("weekly","monthly"):
            for policy in ("relative","adaptive"):
                for cap in (.15,.2,.3):
                    for risk in (.0025,.005):
                        cfg=(period,policy,cap,risk)
                        train=simulate(f,200,a,*cfg)
                        vals=[simulate(f,x,y,*cfg) for x,y in zip(inner,inner[1:])]
                        stress=[simulate(f,x,y,*cfg,cost=.002) for x,y in zip(inner,inner[1:])]
                        trials.append(dict(config=cfg,eligible=eligible(train) and all(map(eligible,vals+stress)),score=min(map(score,vals+stress)),train=train,inner=vals,stress=stress))
        valid=[x for x in trials if x["eligible"]]
        cfg=max(valid,key=lambda x:x["score"])["config"] if valid else ("monthly","cash",.3,.005)
        folds.append(dict(start=str(d.index[a]),end=str(d.index[b-1]),selected=cfg,trials=trials,test=simulate(f,a,b,*cfg),cost_stress=simulate(f,a,b,*cfg,cost=.002),weekly_reference=simulate(f,a,b,"weekly","reference"),monthly_reference=simulate(f,a,b,"monthly","reference"),cash=simulate(f,a,b,"monthly","cash")))
    keys=("test","cost_stress","weekly_reference","monthly_reference","cash")
    return dict(version="0.8.7.2",authorized=False,decision="NO TRADE",folds=folds,returns={k:float((np.prod([1+x[k]["return_pct"]/100 for x in folds])-1)*100) for k in keys},limitations="Research only; reused history, unadjusted ETFs without distributions, approximate FX. Risk caps enforced at observed opens and audited at closes; gaps and intraday drift cannot be prevented with daily bars. Reference uses same risk engine, not pure buy-and-hold. No shared Tactical ledger. Fold resets.")
if __name__=="__main__":
    d=load()
    if len(d)<1500 or not np.isfinite(d.to_numpy()).all() or (d<=0).any().any():raise ValueError("invalid history")
    result=research(d);result["source_sha"]=os.getenv("GITHUB_SHA")
    save("low_turnover_report.json",result)
