import numpy as np
from tactical import simulate,benchmark,FEE
from tactical_filter_lab import variant
from tactical_research import metrics,eligible
def prepare_candidates(frames):
    out={}
    for family in ("momentum","breakout","pullback"):
        for n in (12,24,48):
            fs={}
            for s,f in frames.items():
                f=f.copy();c=f.Close
                if family=="momentum": raw=(c.pct_change(n)>.005)&(c>c.ewm(span=50).mean())
                elif family=="breakout": raw=c>f.High.shift().rolling(n).max()
                else: raw=(c<c.rolling(n).mean())&(c>c.shift())
                vol=f.atr/c
                f["reversion"]=(raw&(vol>=.0015)&(vol<=.025)&(4*vol>=8*FEE)&(f.trend1==1)&(f.trend4==1)).astype(int)
                fs[s]=f
            out[f"{family}_{n}"]=variant(fs)
    return out
def choose(trials):
    valid=[t for t in trials if t["eligible"]]
    return max(valid,key=lambda t:t["score"])["name"] if valid else "NO TRADE"
def lab(frames,start,end):
    candidates=prepare_candidates(frames);folds=[]
    edges=[start+(end-start)*x for x in (.4,.55,.7,.85,1)]
    for a,b in zip(edges,edges[1:]):
        inner=[start+(a-start)*x for x in (.5,.75,1)]
        trials=[]
        for name,fs in candidates.items():
            train=simulate(fs,"reversion",start,a)
            vals=[simulate(fs,"reversion",x,y) for x,y in zip(inner,inner[1:])]
            score=min(v["return_pct"]+v["drawdown_pct"] for v in vals)
            trials.append(dict(name=name,score=score,eligible=eligible(train) and score>0 and all(v["closed_trades"]>=3 and not v["halted"] for v in vals),train=metrics(train),inner=[metrics(v) for v in vals]))
        selected=choose(trials)
        test=simulate(candidates.get(selected,frames),"NO TRADE" if selected=="NO TRADE" else "reversion",a,b)
        folds.append(dict(start=a.isoformat(),end=b.isoformat(),selected=selected,trials=trials,test=metrics(test),benchmark=metrics(benchmark(frames,a,b))))
    return dict(version="0.7.3",mode="research",authorized=False,folds=folds,return_pct=float((np.prod([1+f["test"]["return_pct"]/100 for f in folds])-1)*100),limitations="Previously inspected archive, no pristine holdout; same execution and risk engine; independent fold capital resets.")
