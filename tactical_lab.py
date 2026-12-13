import numpy as np
from tactical import simulate,benchmark,FEE
from tactical_filter_lab import masks
from tactical_research import metrics,eligible
def raw_candidate(f,family,n):
    c=f.Close
    if family=="momentum": return (c.pct_change(n)>.005)&(c>c.ewm(span=50).mean())
    if family=="breakout": return c>f.High.shift().rolling(n).max()
    return (c<c.rolling(n).mean())&(c>c.shift())
def prepare_candidates(frames):
    out={}
    for family in ("momentum","breakout","pullback"):
        for n in (12,24,48):
            fs={}
            for s,f in frames.items():
                f=f.copy()
                f["reversion"]=(raw_candidate(f,family,n)&masks(f,s).all(axis=1)).astype(int)
                fs[s]=f
            out[f"{family}_{n}"]=fs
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
