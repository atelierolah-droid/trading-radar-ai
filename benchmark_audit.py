from low_turnover import prepare,simulate
from adaptive_multi import load
import numpy as np
def investigate():
    d=load()
    if len(d)<1500 or not np.isfinite(d.to_numpy()).all() or (d<=0).any().any():raise ValueError("invalid history")
    f=prepare(d);edges=[int(len(d)*x) for x in (.4,.55,.7,.85,1)]
    folds=[]
    for a,b in zip(edges,edges[1:]):
        row={"start":str(d.index[a]),"end":str(d.index[b-1])}
        for period in ("weekly","monthly"):
            for cost in (.001,.002):
                key=f"{period}_{cost}"
                row[key]=simulate(f,a,b,period,"reference",cap=.3,risk=.005,cost=cost)
        folds.append(row)
    keys=[k for k in folds[0] if k not in ("start","end")]
    return {"folds":folds,"returns":{k:float((np.prod([1+x[k]["return_pct"]/100 for x in folds])-1)*100) for k in keys},"post_trade_violations":sum(x[k]["audit"]["post_trade_violations"] for x in folds for k in keys),"close_drift_days":sum(x[k]["audit"]["close_drift_days"] for x in folds for k in keys),"authorized":False,"limitations":"Retrospective reference investigation on newly fetched history; not identical frozen data or prospective validation. Daily price drift cannot be prevented; mandatory reductions at next observed open."}
