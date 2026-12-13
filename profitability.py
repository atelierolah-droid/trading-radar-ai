"""Retrospective research only, no orders or live authorization."""
import numpy as np
from macro_risk import simulate
from macro_optimization import eligible,score,benchmark
def build(g):
    c=g.Close
    trend=g.trend.to_numpy()
    signals={"trend":trend,"NO TRADE":np.zeros(len(g))}
    for n in (20,40,60):
        high=g.High.shift(1).rolling(n).max()
        ema=c.ewm(span=n,adjust=False,min_periods=n).mean()
        rules={"breakout":c>high,"pullback":(c<ema)&(c>c.shift()),"momentum":(c.pct_change(n)>0)&(c>ema)}
        for name,rule in rules.items():
            ok=rule.shift(1).fillna(False).to_numpy(dtype=bool)
            signals[f"{name}_{n}"]=np.where(trend==-1,-1,np.where((trend==1)&ok,1,0))
    return signals
def research(g,prices,baseline):
    signals=build(g);folds=[]
    edges=[int(len(g)*x) for x in (.4,.55,.7,.85,1)]
    for i,(a,b) in enumerate(zip(edges,edges[1:])):
        inner=[int(a*x) for x in (.4,.6,.8,1)]
        trials=[]
        for key in signals:
            if key=="NO TRADE":continue
            for atr in (3,4,5):
                for cap in (.15,.2,.3):
                    for risk in (.0025,.005):
                        cfg=(key,atr,risk,cap,5)
                        train=simulate(cfg,0,a,prices,signals)
                        vals=[simulate(cfg,x,y,prices,signals) for x,y in zip(inner,inner[1:])]
                        ok=eligible(train) and all(eligible(v) for v in vals)
                        trials.append(dict(config=cfg,eligible=ok,score=min(map(score,vals)),train=train,inner=vals))
        valid=[x for x in trials if x["eligible"]]
        winner=max(valid,key=lambda x:x["score"]) if valid else None
        cfg=winner["config"] if winner else ("NO TRADE",4,.005,.2,5)
        folds.append(dict(test_start=str(g.index[a]),test_end=str(g.index[b-1]),selected=cfg,test=simulate(cfg,a,b,prices,signals),eligible_count=len(valid),trials=trials,baseline_technical=baseline[i]["technical"]["test"],baseline_macro=baseline[i]["combined"]["test"],benchmark_30pct=benchmark(prices,a,b,.3)))
    def compound(key):return float((np.prod([1+f[key]["return_pct"]/100 for f in folds])-1)*100)
    return dict(version="0.8.7",authorized=False,decision="NO TRADE",folds=folds,returns={k:compound(k) for k in ("test","baseline_technical","baseline_macro","benchmark_30pct")},limitations="Previously inspected history; no pristine holdout. GC futures proxy, approximate FX, fees 0.1% each side; no spread, rollover or slippage. Independent fold capital resets. Core-only research; no shared ledger or Tactical integration.")
