import numpy as np
import pandas as pd
import tactical_v070 as old

def compare(frames,fx,start,operational,experiment):
    legacy={s:old.prepare(f[["Open","High","Low","Close","Volume"]].copy(),fx) for s,f in frames.items()}
    rows=[]
    for f,e in zip(operational["folds"],experiment["folds"]):
        a,b=pd.Timestamp(f["start"]),pd.Timestamp(f["end"])
        train={k:old.simulate(legacy,k,start,a) for k in old.RULES}
        selected=max(old.RULES,key=lambda k:train[k]["return_pct"]+train[k]["drawdown_pct"] if train[k]["closed_trades"]>=5 else -1000)
        test=old.simulate(legacy,selected,a,b)
        rows.append({"start":f["start"],"end":f["end"],"v070_selected":selected,
                     "v070_pct":test["return_pct"],"v071_pct":f["evaluation"][f["selected"]]["return_pct"],
                     "v072_pct":e["test"]["return_pct"],"buy_hold_pct":f["benchmark"]["return_pct"],"cash_pct":0.0})
    return {"source_v070":"9bb0321e6d5558fa04913139e29ca50aa4771a35",
            "method":"Matched archive and expanding folds; V0.7 historical selection and execution, not original 70/30 split. V0.7.2 experimental only.",
            "folds":rows,"compounded":{k:float((np.prod([1+r[k]/100 for r in rows])-1)*100) for k in ("v070_pct","v071_pct","v072_pct","buy_hold_pct","cash_pct")}}
