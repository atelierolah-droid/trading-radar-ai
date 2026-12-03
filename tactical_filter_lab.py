"""Experimental filter diagnostics, isolated from the operational risk engine."""
from collections import Counter
import numpy as np
import pandas as pd
from tactical import simulate, FEE, RULES

FILTERS=("vol_min","vol_max","cost","trend1","trend4","fresh1","fresh4","fx")
def masks(f, symbol):
    c=f.Close
    vol=f.atr/c
    out={"vol_min":vol>=.0015,"vol_max":vol<=.025,"cost":4*vol>=8*FEE,
         "trend1":f.trend1==1,"trend4":f.trend4==1,"fx":np.isfinite(f.fx)&(f.fx>0)}
    # Match the original completed UTC buckets, but expire confirmations by
    # elapsed time. Conservative across overnight/weekend gaps; not a calendar.
    for h in (1,4):
        g=c.resample(f"{h}h",label="right",closed="left").agg(["last","count"])
        g=g[g["count"]==h*4]["last"]
        completed=pd.Series(g.index,index=g.index)
        at=f.index+pd.Timedelta(minutes=15)
        last=completed.reindex(at,method="ffill")
        age=pd.Series(at-last.array,index=f.index).dt.total_seconds()/60
        out[f"fresh{h}"]=age.between(0,h*60+15)
    return pd.DataFrame(out,index=f.index).fillna(False).astype(bool)

def raw_signals(f):
    c=f.Close
    return {"momentum":(c>c.ewm(span=50).mean())&(c.pct_change(8)>.005),
            "breakout":c>f.High.rolling(20).max().shift(),
            "reversion":(c<c.rolling(20).mean()-2*c.rolling(20).std())&(c>c.shift())}

def variant(frames, omit=None):
    out={}
    for s,original in frames.items():
        f=original.copy()
        m=masks(f,s)
        allowed=m[[k for k in FILTERS if k!=omit]].all(axis=1)
        for k,raw in raw_signals(f).items():
            f[k]=(raw&allowed).astype(int)
        out[s]=f
    return out

def summary(r):
    return {k:v for k,v in r.items() if k not in ("trades","curve")}

def diagnostics(frames,start,end):
    edges=[start+(end-start)*x for x in (.4,.55,.7,.85,1)]
    variants={k:variant(frames,None if k=="all" else k) for k in ("all",)+FILTERS}
    folds=[]
    for a,b in zip(edges,edges[1:]):
        ablation={}
        for name,fs in variants.items():
            ablation[name]={k:summary(simulate(fs,k,a,b)) for k in RULES[:-1]}
        per_asset={}
        rejected={}
        for s,f in frames.items():
            m=masks(f,s)
            # Attribute signal at its close, not at the following execution bar.
            window=(f.index+pd.Timedelta(minutes=15)>=a)&(f.index+pd.Timedelta(minutes=15)<b)
            per_asset[s]={k:summary(simulate({s:variants["all"][s]},k,a,b)) for k in RULES[:-1]}
            rejected[s]={}
            for k,raw in raw_signals(f).items():
                candidates=m.loc[window&raw.fillna(False)]
                failures=~candidates
                counts={name:int(failures[name].sum()) for name in FILTERS}
                combinations=Counter(",".join(name for name in FILTERS if row[name]) for _,row in failures.iterrows() if row.any())
                rejected[s][k]={"candidates":len(candidates),"passed":int(candidates.all(axis=1).sum()),
                    "rejected":int(failures.any(axis=1).sum()),"by_filter":counts,"combinations":dict(combinations)}
        folds.append({"start":a.isoformat(),"end":b.isoformat(),"ablation":ablation,
                      "per_asset":per_asset,"signal_rejections":rejected})
    return {"version":"0.7.2","experimental":True,"folds":folds,
            "limitations":["Ablations are retrospective, not eligible for operational selection.",
            "Risk and execution filters remain active even when a signal filter is omitted.",
            "FX ablation cannot bypass execution FX requirements.",
            "Single asset simulations each start with full capital; not additive.",
            "Freshness uses elapsed time, not exchange calendars; may reject valid session transitions.",
            "Rejection counts cover signal filters, not execution-level cash, position or risk rejections.",
            "Overlapping failure counts are not additive."]}
