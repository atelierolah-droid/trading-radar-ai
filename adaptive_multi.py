"""Daily close signals, next open fills. Research only."""
import os
import numpy as np
import pandas as pd
from backtest import bars
import json
from pathlib import Path

def save(path, result):
    p=Path(path); tmp=p.with_suffix('.tmp')
    tmp.write_text(json.dumps(result,indent=2,allow_nan=False))
    tmp.replace(p)
ASSETS=("GLD","SLV","SPY","QQQ","USO")
GROUP={"GLD":"metal","SLV":"metal","SPY":"equity","QQQ":"equity","USO":"oil"}
FEE=.001
COST=.001 # half spread + slippage assumption per side
def load():
    fx=bars("EURUSD=X").Close
    frames={}
    for s in ASSETS:
        f=bars(s)
        rate=fx.reindex(pd.Index([d-pd.Timedelta(days=1) for d in f.index]),method="ffill",tolerance=pd.Timedelta(days=4)).to_numpy()
        frames[s]=f.div(rate,axis=0).dropna()
    return pd.concat(frames,axis=1,join="inner").sort_index().dropna()
def features(d):
    c=d.xs("Close",axis=1,level=1)
    h=d.xs("High",axis=1,level=1);l=d.xs("Low",axis=1,level=1)
    atr=pd.DataFrame({s:pd.concat([h[s]-l[s],(h[s]-c[s].shift()).abs(),(l[s]-c[s].shift()).abs()],axis=1).max(axis=1).rolling(14).mean() for s in ASSETS})
    trend=c>c.rolling(200).mean()
    mom=c.pct_change(60)
    stress=(c.SPY<c.SPY.rolling(200).mean())
    breakout=c>h.shift().rolling(40).max()
    pullback=(c<c.rolling(20).mean())&(c>c.shift())
    signals={"trend":trend,"momentum":trend&(mom>0),"adaptive":trend&breakout,"pullback":trend&pullback}
    signals["adaptive"].loc[stress,["SPY","QQQ","USO"]]=False
    signals["adaptive"].loc[stress,["GLD","SLV"]]=(trend&pullback).loc[stress,["GLD","SLV"]]
    return {k:v.shift(1).fillna(False).to_numpy(dtype=bool) for k,v in signals.items()},atr.shift().to_numpy(),mom.shift().to_numpy(),c.pct_change().shift()
def simulate(d,feat,a,b,policy,cap=.3,risk=.005,cost=COST):
    sig,atr,mom,returns=feat
    o,h,l,c=[d.xs(k,axis=1,level=1).loc[:,ASSETS].to_numpy() for k in ("Open","High","Low","Close")]
    cash=peak=8000.;qty=np.zeros(len(ASSETS));stop=qty.copy();highest=qty.copy();ready=np.zeros(len(ASSETS),int)
    fees=friction=0.;orders=0;halt=False;curve=[cash];max_exposure=0.
    def sell(j,q,p):
        nonlocal cash,fees,friction,orders
        v=q*p;cash+=v*(1-cost)*(1-FEE);fees+=v*(1-cost)*FEE;friction+=v*cost;qty[j]=max(0,qty[j]-q);orders+=1
    for i in range(a,b):
        eq=cash+qty@o[i];peak=max(peak,eq)
        halt=halt or eq<=peak*.9
        daily_block=eq<=curve[-1]*.98
        exited=set()
        for j in range(len(ASSETS)):
            if qty[j] and (halt or daily_block or o[i,j]<=stop[j] or (policy not in ("passive","cash") and not sig[policy][i,j])):
                sell(j,qty[j],o[i,j]);ready[j]=i+6;exited.add(j)
        # Reduce exposure at observed open, including correlated pairs and groups.
        corr=returns.iloc[max(0,i-119):i+1].corr(min_periods=60).to_numpy()
        def limits(j):
            group=[k for k,s in enumerate(ASSETS) if GROUP[s]==GROUP[ASSETS[j]]]
            related=[k for k in range(len(ASSETS)) if k==j or not np.isfinite(corr[j,k]) or corr[j,k]>=.75]
            return group,related
        for j in range(len(ASSETS)):
            if not qty[j]:continue
            eq=cash+qty@o[i];v=qty*o[i];g,k=limits(j)
            excess=max(0,v.sum()-cap*eq,v[g].sum()-.2*eq,v[k].sum()-.2*eq)
            if excess:sell(j,min(qty[j],excess/(o[i,j]*(1-.3*(cost+FEE)))),o[i,j])
        if not halt and not daily_block and policy!="cash":
            order=sorted(range(len(ASSETS)),key=lambda j:(-np.nan_to_num(mom[i,j],nan=-1e9),j))
            for j in order:
                if qty[j] or j in exited or i<ready[j] or (policy!="passive" and not sig[policy][i,j]):continue
                p=o[i,j];distance=4*atr[i,j]
                if not 0<distance<p:continue
                eq=cash+qty@o[i];v=qty*o[i];g,k=limits(j)
                # Conservative allowance for transaction costs reducing equity.
                room=min(cap*eq-v.sum(),.2*eq-v[g].sum(),.2*eq-v[k].sum(),.1*eq)
                notional=min(room/(1+cap*(cost+FEE+cost*FEE)),cash/(1+cost)/(1+FEE),eq*risk/(distance/p+2*(cost+FEE)+cost*FEE))
                if notional<25:continue
                after=eq-notional*(cost+FEE+cost*FEE)
                if v.sum()+notional>cap*after or v[g].sum()+notional>.2*after or v[k].sum()+notional>.2*after or notional>.1*after:continue
                qty[j]=notional/p;cash-=notional*(1+cost)*(1+FEE);fees+=notional*(1+cost)*FEE;friction+=notional*cost;orders+=1
                stop[j]=p-distance;highest[j]=p
        for j in range(len(ASSETS)):
            if qty[j]:
                if l[i,j]<=stop[j]:
                    sell(j,qty[j],stop[j]);ready[j]=i+6
                else:
                    highest[j]=max(highest[j],h[i,j]);stop[j]=max(stop[j],highest[j]-4*atr[i,j])
        eq=cash+qty@c[i];peak=max(peak,eq);halt=halt or eq<=peak*.9
        max_exposure=max(max_exposure,float(qty@c[i]/eq))
        curve.append(eq)
    for j in range(len(ASSETS)):
        if qty[j]:sell(j,qty[j],c[b-1,j])
    curve[-1]=cash
    v=np.array(curve);ret=v[1:]/v[:-1]-1
    return dict(return_pct=float((v[-1]/8000-1)*100),drawdown_pct=float((v/np.maximum.accumulate(v)-1).min()*100),sharpe=float(ret.mean()/ret.std()*np.sqrt(252)) if ret.std()>0 else 0.,fees_eur=fees,friction_eur=friction,orders=orders,halted=bool(halt),max_close_exposure=max_exposure)
def eligible(v):return v["orders"]>=4 and v["return_pct"]>0 and not v["halted"] and v["drawdown_pct"]>=-10
def score(v):return v["return_pct"]+v["drawdown_pct"]+2*v["sharpe"]
def research(d):
    f=features(d);edges=[int(len(d)*x) for x in (.4,.55,.7,.85,1)];folds=[]
    for a,b in zip(edges,edges[1:]):
        inner=[int(a*x) for x in (.4,.6,.8,1)];trials=[]
        for policy in f[0]:
            for cap in (.15,.2,.3):
                for risk in (.0025,.005):
                    cfg=(policy,cap,risk)
                    train=simulate(d,f,200,a,*cfg)
                    vals=[simulate(d,f,x,y,*cfg) for x,y in zip(inner,inner[1:])]
                    trials.append(dict(config=cfg,eligible=eligible(train) and all(map(eligible,vals)),score=min(map(score,vals)),train=train,inner=vals))
        valid=[x for x in trials if x["eligible"]]
        cfg=max(valid,key=lambda x:x["score"])["config"] if valid else ("cash",.3,.005)
        folds.append(dict(start=str(d.index[a]),end=str(d.index[b-1]),selected=cfg,trials=trials,test=simulate(d,f,a,b,*cfg),cost_stress=simulate(d,f,a,b,*cfg,cost=.002),benchmark=simulate(d,f,a,b,"passive"),cash=simulate(d,f,a,b,"cash")))
    return dict(version="0.8.7.1",authorized=False,decision="NO TRADE",assets=ASSETS,folds=folds,returns={k:float((np.prod([1+x[k]["return_pct"]/100 for x in folds])-1)*100) for k in ("test","cost_stress","benchmark","cash")},limitations="ETF unadjusted daily prices; distributions omitted, approximate prior-day FX, common dates only, reused history. Exposure checked at open, may drift intraday; gaps can exceed stop risk. Passive comparator uses identical risk engine, momentum ordering, stops and reentry, not pure buy and hold. Daily loss check at open only. No live execution or shared Tactical ledger.")
if __name__=="__main__":
    d=load()
    if len(d)<1500 or not np.isfinite(d.to_numpy()).all() or (d<=0).any().any():raise ValueError("invalid history")
    result=research(d);result["source_sha"]=os.getenv("GITHUB_SHA")
    save("adaptive_multi_report.json",result)
