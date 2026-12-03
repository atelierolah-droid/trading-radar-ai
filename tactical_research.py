"""V0.7.2 experimental research; never changes operational selection."""
from itertools import product
import numpy as np
import pandas as pd
from tactical import simulate, CAPITAL, FEE

GRID = tuple(product((15,20,30),(1.5,2.,2.5),(30,40)))
BASE = (20,2.,None)

def candidate(frames, params):
    window, sigma, rsi_max = params
    out = {}
    for symbol, original in frames.items():
        f = original.copy()
        c = f.Close
        mean = c.rolling(window).mean()
        sd = c.rolling(window).std()
        raw = (c < mean-sigma*sd) & (c > c.shift())
        if rsi_max is not None:
            delta = c.diff()
            gain = delta.clip(lower=0).rolling(14).mean()
            loss = (-delta.clip(upper=0)).rolling(14).mean()
            rsi = 100*gain/(gain+loss).replace(0,np.nan)
            raw &= rsi <= rsi_max
        vol = f.atr/c
        allowed = (vol>=.0015)&(vol<=.025)&(4*vol>=8*FEE)&(f.trend1==1)&(f.trend4==1)
        from tactical_filter_lab import masks
        allowed &= masks(f, symbol).all(axis=1)
        f["reversion"] = (raw & allowed).astype(int)
        out[symbol] = f
    return out

def metrics(result):
    return {k:v for k,v in result.items() if k not in ("trades","curve")}

def eligible(r):
    return (r["closed_trades"]>=10 and r["return_pct"]>0
            and not r["halted"] and r["return_pct"]+r["drawdown_pct"]>0)

def research(frames, start, end):
    """Expanding outer folds; choose parameters on two inner validation windows.
    No test results are used for selection. Risk and execution reuse V0.7.1.
    """
    edges = [start+(end-start)*x for x in (.4,.55,.7,.85,1)]
    folds = []
    prepared = {p:candidate(frames,p) for p in (BASE,)+GRID}
    for a,b in zip(edges,edges[1:]):
        inner = [start+(a-start)*x for x in (.5,.75,1)]
        trials = []
        for p, fs in prepared.items():
            results = [simulate(fs,"reversion",x,y) for x,y in zip(inner,inner[1:])]
            full = simulate(fs,"reversion",start,a)
            score = min(r["return_pct"]+r["drawdown_pct"] for r in results)
            ok = eligible(full) and all(r["closed_trades"]>=3 and not r["halted"] for r in results) and score>0
            trials.append({"params":list(p),"score":score,"eligible":ok,
                           "train":metrics(full),"inner":[metrics(r) for r in results]})
        valid = [t for t in trials if t["eligible"]]
        winner = max(valid,key=lambda t:t["score"]) if valid else None
        selected = tuple(winner["params"]) if winner else None
        test = simulate(prepared[selected] if selected else frames,
                        "reversion" if selected else "NO TRADE",a,b)
        baseline = simulate(frames,"reversion",a,b)
        folds.append({"start":a.isoformat(),"end":b.isoformat(),
                      "selected":list(selected) if selected else "NO TRADE",
                      "trials":trials,"test":metrics(test),"baseline":metrics(baseline)})
    return {"version":"0.7.2","experimental":True,"capital_eur":CAPITAL,
            "folds":folds,"return_pct":float((np.prod([1+f["test"]["return_pct"]/100 for f in folds])-1)*100),
            "limitations":"Research only; same risk engine and stricter signal freshness filters. Inner windows reset capital; no pristine holdout. RSI and Bollinger grid fixed in advance; no ATR or risk tuning."}
