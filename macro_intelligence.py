import io
import requests
import pandas as pd
import numpy as np
from dynamic_risk import simulate_dynamic

# ALFRED initial-release vintages, not today's revised observations.
SERIES={"DFII10":.30,"DTWEXBGS":.25,"DFF":.15,"CPIAUCSL":.10,"VIXCLS":.10}

def initial_releases(s):
    url="https://alfred.stlouisfed.org/graph/alfredgraph.csv"
    # Vintage-date CSV alone is not a release history. Use FRED API output_type=4.
    import os
    key=os.getenv("FRED_API_KEY","").strip()
    if not key: raise RuntimeError("FRED_API_KEY required for initial-release history")
    from datetime import date
    rows=[]
    # Restrict both observation and vintage windows. Keep the earliest release
    # across all windows, including delayed observations.
    for year in range(2015,date.today().year+1,3):
        start=f"{year}-01-01"
        end=min(date(year+2,12,31),date.today()).isoformat()
        offset=0
        while True:
            response=requests.get("https://api.stlouisfed.org/fred/series/observations",params={"series_id":s,"api_key":key,"file_type":"json","realtime_start":start,"realtime_end":end,"output_type":4,"observation_start":"2015-01-01","limit":10000,"offset":offset},timeout=45)
            if not response.ok:
                try: msg=str(response.json().get("error_message",""))[:300].replace(key,"[redacted]")
                except Exception: msg="Non-JSON response"
                raise RuntimeError(f"FRED {s}: HTTP {response.status_code}: {msg}")
            d=response.json();batch=d["observations"];rows.extend(batch);offset+=len(batch)
            if offset>=int(d["count"]): break
            if not batch: raise ValueError("incomplete vintage pagination")
    f=pd.DataFrame(rows)
    f["value"]=pd.to_numeric(f.value,errors="coerce")
    f["release"]=pd.to_datetime(f.realtime_start,errors="coerce")
    f["observation"]=pd.to_datetime(f.date)
    f=f.dropna(subset=["value","release"]).sort_values(["observation","release"]).drop_duplicates("observation")
    if len(f)<24 or (f.release<f.observation).any(): raise ValueError("invalid initial releases")
    return f

def macro_test(g):
    votes={};coverage={};excluded={}
    weights=dict(SERIES)
    for s,w in SERIES.items():
        try: f=initial_releases(s)
        except RuntimeError as e:
            if "does not exist in ALFRED" not in str(e): raise
            excluded[s]="No ALFRED vintage history";weights.pop(s);continue
        # Compare initial releases in observation order, then publish only after
        # both observations were released. CPI compares year-on-year inflation.
        v=f.value
        if s=="CPIAUCSL":
            inflation=v.pct_change(12)
            change=inflation.diff(3)
            available=pd.concat([f.release,f.release.shift(3),f.release.shift(12),f.release.shift(15)],axis=1).max(axis=1)
        else:
            lag=20
            change=v.diff(lag)
            available=pd.concat([f.release,f.release.shift(lag)],axis=1).max(axis=1)
        events=pd.DataFrame({"release":available,"observation":f.observation,"vote":np.sign(change)*(1 if s in ("CPIAUCSL","VIXCLS") else -1)}).dropna().sort_values(["release","observation"])
        # Ignore late releases of older observations, use only newest known signal.
        events=events[events.observation==events.observation.cummax()].drop_duplicates("release",keep="last")
        left=pd.DataFrame({"date":pd.to_datetime(g.index,utc=True).tz_convert(None).normalize().astype("datetime64[ns]")})
        events["release"]=pd.to_datetime(events["release"],utc=True).dt.tz_convert(None).astype("datetime64[ns]")
        events=events.sort_values("release")
        if not left.date.is_monotonic_increasing: raise ValueError("Unsorted trading dates")
        aligned=pd.merge_asof(left,events,left_on="date",right_on="release",direction="backward",allow_exact_matches=False)
        max_age=100 if s=="CPIAUCSL" else 45
        valid=(aligned.date-aligned.release).dt.days<=max_age
        votes[s]=pd.Series(aligned.vote.where(valid).to_numpy(),index=g.index)
        coverage[s]=float(votes[s].notna().mean())
    matrix=pd.DataFrame(votes)
    if len(weights)<3: raise RuntimeError("Insufficient vintage-backed macro series")
    score=matrix.mul(pd.Series(weights)).sum(axis=1,min_count=len(weights))/sum(weights.values())
    frame=g.copy()
    # Existing technical signals already lagged one session; macro release must
    # precede execution date. Missing macro blocks entries, not technical exits.
    frame["combined"]=np.select([(frame.trend==-1)|(score<=-.35),(frame.trend==1)&(score>=0)],[-1,1],default=0)
    frame["combined_strict"]=np.select([(frame.trend==-1)|(score<=-.35),(frame.trend==1)&(score>=.35)],[-1,1],default=0)
    n=len(frame);edges=[int(n*x) for x in [.4,.55,.70,.85,1]]
    folds=[]
    def metrics(a,b,k):
        v=simulate_dynamic(frame.iloc[a:b],k)
        return {x:y for x,y in v.items() if x!="curve"}
    for a,b in zip(edges,edges[1:]):
        candidates=["combined","combined_strict"]
        train={k:metrics(0,a,k) for k in candidates}
        winner=max(candidates,key=lambda k:train[k]["return_pct"]+train[k]["drawdown_pct"]+2*(train[k]["sharpe"] or 0) if train[k]["closed_trades"]>=2 else -1000)
        folds.append({"train_end":str(frame.index[a-1].date()),"test_start":str(frame.index[a].date()),"test_end":str(frame.index[b-1].date()),"selected":winner,"technical":metrics(a,b,"trend"),"combined":metrics(a,b,winner)})
    return {"status":"ok","coverage":coverage,"weights":{k:v/sum(weights.values()) for k,v in weights.items()},"excluded":excluded,"folds":folds,"latest_score":float(score.iloc[-1]) if pd.notna(score.iloc[-1]) else None,"technical_return_pct":float((np.prod([1+x["technical"]["return_pct"]/100 for x in folds])-1)*100),"combined_return_pct":float((np.prod([1+x["combined"]["return_pct"]/100 for x in folds])-1)*100),"limitations":"Initial releases only, strict prior calendar release date, no intraday publication assumptions. Available vintage-backed series normalized to 100%; unavailable ALFRED series and banking data excluded. CPI and VIX directions are experimental. Same V0.6.1 risk engine for both arms; reset cash each fold. Previously inspected history, no pristine holdout."}
