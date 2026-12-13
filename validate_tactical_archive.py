import json
import pandas as pd
from tactical import STORE,ASSETS,prepare,simulate,benchmark,RULES
from tactical_research import research
from tactical_diagnostic import diagnostic
from tactical_stability import analyze
from tactical_filter_lab import variant,diagnostics
from tactical_compare import compare

def frame(s):
    f=pd.DataFrame(STORE[s],columns=["time","Open","High","Low","Close","Volume"])
    f.index=pd.to_datetime(f.pop("time"),utc=True)
    return f.sort_index()

fx=frame("EURUSD=X")
frames={s:prepare(frame(s),fx) for s in ASSETS}
start=max(f.index[0] for f in frames.values())+pd.Timedelta(days=7)
end=min(f.index[-1] for f in frames.values())+pd.Timedelta(minutes=15)
assert end-start>=pd.Timedelta(days=20)
edges=[start+(end-start)*x for x in (.4,.55,.7,.85,1)]
folds=[]
for a,b in zip(edges,edges[1:]):
    train={k:simulate(frames,k,start,a) for k in RULES}
    eligible=[k for k in RULES[:-1] if train[k]["closed_trades"]>=10 and train[k]["return_pct"]>0 and not train[k]["halted"] and train[k]["return_pct"]+train[k]["drawdown_pct"]>0]
    selected=max(eligible,key=lambda k:train[k]["return_pct"]+train[k]["drawdown_pct"]) if eligible else "NO TRADE"
    folds.append({"start":a.isoformat(),"end":b.isoformat(),"selected":selected,"evaluation":{selected:simulate(frames,selected,a,b)},"benchmark":benchmark(frames,a,b)})
experiment=research(variant(frames),start,end)
filters=diagnostics(frames,start,end)
result=compare(frames,fx,start,{"folds":folds},experiment)
assert len(result["folds"])==len(filters["folds"])==4
print(json.dumps({"assets":list(frames),"bars":{s:len(f) for s,f in frames.items()},"comparison":result,"optimization_lab":diagnostic(frames,start,end),"stability":analyze(frames,start,end),"experimental":experiment,"filters":filters},allow_nan=False))
