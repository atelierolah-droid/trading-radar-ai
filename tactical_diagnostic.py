from collections import Counter
import hashlib,os
import pandas as pd
from tactical import simulate,ARCHIVE
from tactical_lab import raw_candidate,prepare_candidates,lab
from tactical_filter_lab import masks,variant,FILTERS
def diagnostic(frames,start,end):
    fixed=prepare_candidates(frames)
    old=variant(frames)
    edges=[start+(end-start)*x for x in (.4,.55,.7,.85,1)]
    folds=[]
    for a,b in zip(edges,edges[1:]):
        trials={}
        for name,fs in fixed.items():
            family,n=name.rsplit("_",1);n=int(n)
            assets={}
            for symbol,f in frames.items():
                window=(f.index>=start)&(f.index<a)
                raw=raw_candidate(f,family,n)&window
                m=masks(f,symbol).loc[raw]
                passed=m.all(axis=1)
                assets[symbol]={"raw":len(m),"passed":int(passed.sum()),"rejected_by_filter":{k:int((~m[k]).sum()) for k in FILTERS},"sole_blocker":{k:int((~m[k]&m.drop(columns=k).all(axis=1)).sum()) for k in FILTERS},"old_signal_count":int(old[symbol].loc[window,"reversion"].sum()),"new_signal_count":int(fs[symbol].loc[window,"reversion"].sum())}
                assert assets[symbol]["passed"]==assets[symbol]["new_signal_count"]
            audit=Counter()
            result=simulate(fs,"reversion",start,a,audit=audit)
            assert audit["next_open_signal"]==sum(v for k,v in audit.items() if k!="next_open_signal")
            assert audit["entered"]==result["closed_trades"]+result["open_positions"]
            trials[name]={"assets":assets,"execution":dict(audit),"closed_trades":result["closed_trades"],"open_positions":result["open_positions"],"return_pct":result["return_pct"],"drawdown_pct":result["drawdown_pct"],"fees_eur":result["fees_eur"]}
        folds.append({"train_end":a.isoformat(),"test_end":b.isoformat(),"trials":trials})
    return {"version":"0.7.3.1","authorized":False,"mode":"research","archive_sha256":hashlib.sha256(ARCHIVE.read_bytes()).hexdigest(),"source_sha":os.getenv("GITHUB_SHA"),"run_id":os.getenv("GITHUB_RUN_ID"),"folds":folds,"corrected_lab":lab(frames,start,end),"limitations":"Overlapping rejection counts are not additive. Signal counts use bar opens; execution counts use shifted signals including pre-window signals. Historical archive previously inspected. No risk limits changed."}
