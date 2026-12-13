from tactical import simulate,benchmark
from tactical_lab import prepare_candidates,raw_candidate
from tactical_filter_lab import masks,FILTERS
from tactical_research import metrics,eligible
import numpy as np
def analyze(frames,start,end):
    candidates=prepare_candidates(frames)
    edges=[start+(end-start)*x for x in (.4,.55,.7,.85,1)]
    folds=[]
    for a,b in zip(edges,edges[1:]):
        rows={}
        for name,fs in candidates.items():
            family,n=name.rsplit("_",1)
            train=simulate(fs,"reversion",start,a)
            inner=[start+(a-start)*x for x in (.5,.75,1)]
            vals=[simulate(fs,"reversion",x,y) for x,y in zip(inner,inner[1:])]
            reasons=[]
            if not eligible(train):reasons.append("training criteria")
            if any(v["closed_trades"]<3 for v in vals):reasons.append("inner trade count")
            if any(v["halted"] for v in vals):reasons.append("inner halt")
            if min(v["return_pct"]+v["drawdown_pct"] for v in vals)<=0:reasons.append("inner score")
            per_asset={s:metrics(simulate({s:f},"reversion",start,a)) for s,f in fs.items()}
            ablation={}
            for k in FILTERS:
                subset={}
                for s,f in frames.items():
                    f=f.copy()
                    f["reversion"]=(raw_candidate(f,family,int(n))&masks(f,s).drop(columns=k).all(axis=1)).astype(int)
                    subset[s]=f
                ablation[k]=metrics(simulate(subset,"reversion",start,a))
            rows[name]={"train":metrics(train),"inner":[metrics(v) for v in vals],"rejection_reasons":reasons,"per_asset_train":per_asset,"filter_ablation_train":ablation,"test_diagnostic":metrics(simulate(fs,"reversion",a,b))}
        folds.append({"train_end":a.isoformat(),"test_end":b.isoformat(),"candidates":rows})
    return {"version":"0.7.4","authorized":False,"folds":folds,"limitations":"Ablations are training-only counterfactuals, never eligible for execution. Per-asset simulations use independent capital and cannot be summed. Test diagnostics retrospective, not selection inputs. Same historical archive and risk engine."}
