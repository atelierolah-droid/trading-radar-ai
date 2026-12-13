import numpy as np
import pandas as pd
from macro_risk import simulate
SERIES=("DFII10","DFF","CPIAUCSL","VIXCLS","UNRATE","INDPRO")
WEIGHTS={"equal":(1,1,1,1,1,1),"rates":(3,3,1,1,1,1),"stress":(1,1,1,3,2,2),"inflation":(2,1,3,1,1,1)}
WEIGHTS.update({"only_"+s:tuple(int(i==j) for i in range(6)) for j,s in enumerate(SERIES)})
def build(g,m,regime):
    votes=np.column_stack([m.DFII10_change<=0,m.DFF_change<=0,m.CPIAUCSL_change>=3,m.VIXCLS_value>=25,m.UNRATE_change>=.3,m.INDPRO_change<0]).astype(float)
    known=m.notna().all(axis=1).to_numpy()
    trend=g.trend.to_numpy()
    signals={"trend":trend,"NO TRADE":np.zeros(len(g))}
    for name,w in WEIGHTS.items():
        score=(votes@np.array(w))/sum(w)
        for threshold in (.5,.67):
            for policy in ("weighted","adaptive"):
                ok=score>=threshold
                if policy=="adaptive":
                    ok &= np.where(regime.isin(["stress","expansion_or_mixed"]).to_numpy(dtype=bool),g.breakout.fillna(False).to_numpy(dtype=bool),np.where((regime=="inflation").to_numpy(dtype=bool),g.pullback.fillna(False).to_numpy(dtype=bool),True)).astype(bool)
                signals[f"{name}_{threshold}_{policy}"]=np.where(trend==-1,-1,np.where((trend==1)&known&ok,1,0))
    return signals
def score(v):return v["return_pct"]+v["drawdown_pct"]+2*v["sharpe"]
def eligible(v):return v["orders"]>=4 and v["return_pct"]>0 and score(v)>0 and not v["halted"]
def choose(trials):
    valid=[x for x in trials if x["eligible"]]
    return max(valid,key=lambda x:x["score"]) if valid else None
def benchmark(prices,a,b,cap):
    fee=.001;notional=10000*cap/(1+fee);qty=notional/prices[a,0]
    cash=10000-notional*(1+fee)
    v=np.r_[10000.,cash+qty*prices[a:b,3]]
    exitfee=qty*prices[b-1,3]*fee;v[-1]-=exitfee
    return {"return_pct":float((v[-1]/10000-1)*100),"drawdown_pct":float((v/np.maximum.accumulate(v)-1).min()*100),"fees_eur":notional*fee+exitfee}
def optimize(g,m,regime,prices,baseline):
    signals=build(g,m,regime);folds=[]
    edges=[int(len(g)*x) for x in (.4,.55,.7,.85,1)]
    for i,(a,b) in enumerate(zip(edges,edges[1:])):
        # Fixed conservative risk grid, no larger risk or exposure than V0.6.5.2.
        # Select both policy and risk settings using only inner training windows.
        trials=[];inner=[int(a*x) for x in (.5,.75,1)]
        for key in signals:
            if key=="NO TRADE":continue
            for atr in (3,4,5):
                for cap in (.15,.2,.3):
                    cfg=(key,atr,.005,cap,5)
                    train=simulate(cfg,0,a,prices,signals)
                    vals=[simulate(cfg,x,y,prices,signals) for x,y in zip(inner,inner[1:])]
                    ok=eligible(train) and all(eligible(v) for v in vals)
                    if key!="trend":ok=ok and float((regime.iloc[:a]!="unknown").mean())>=.8
                    trials.append({"config":cfg,"eligible":ok,"score":min(map(score,vals)),"train":train,"inner":vals})
        cash=("NO TRADE",4,.005,.2,5)
        winners={}
        for label,subset in (("technical",[t for t in trials if t["config"][0]=="trend"]),("macro",[t for t in trials if t["config"][0]!="trend"])):
            w=choose(subset);cfg=w["config"] if w else cash
            winners[label]={"config":cfg,"test":simulate(cfg,a,b,prices,signals)}
        folds.append({"test_start":str(g.index[a]),"test_end":str(g.index[b-1]),"trials":trials,"selected":winners,"previous_technical":baseline[i]["technical"]["test"],"previous_combined":baseline[i]["combined"]["test"],"buy_hold_full":benchmark(prices,a,b,1),"buy_hold_30pct":benchmark(prices,a,b,.3)})
    return {"version":"0.6.6.1","authorized":False,"folds":folds,"returns":{k:float((np.prod([1+f["selected"][k]["test"]["return_pct"]/100 for f in folds])-1)*100) for k in ("technical","macro")},"limitations":"Previously inspected history; no pristine holdout. Fixed weights and thresholds selected only on inner training. All six macro series mandatory. Same risk engine. 30% benchmark is initial allocation, not continuously capped."}
