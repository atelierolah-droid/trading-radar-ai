import os,json,hashlib
from pathlib import Path
import numpy as np
import pandas as pd
import requests
from macro_risk import simulate
from backtest import bars

# Predeclared mandatory series; no retrospective coverage-based selection.
SERIES=["DFII10","DFF","CPIAUCSL","VIXCLS","UNRATE","INDPRO"]
_last_request=0.0
def fred_get(params):
    global _last_request
    import time
    from email.utils import parsedate_to_datetime
    cache=Path(".fred_cache")
    cache.mkdir(exist_ok=True)
    identity={k:v for k,v in params.items() if k!="api_key"}
    path=cache/(hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()+".json")
    from datetime import date
    historical=params["realtime_end"]<date.today().isoformat()
    if historical and path.exists():
        try:
            d=json.loads(path.read_text())
            if d["identity"]==identity:
                r=requests.Response();r.status_code=200;r._content=json.dumps(d["data"]).encode();return r
        except (ValueError,KeyError,OSError): pass

    import time
    for attempt in range(5):
        time.sleep(max(0,1.1-(time.monotonic()-_last_request)))
        _last_request=time.monotonic()
        delay=2**attempt
        try:
            response=requests.get("https://api.stlouisfed.org/fred/series/observations",params=params,timeout=45)
        except requests.RequestException:
            if attempt==4: raise RuntimeError("FRED transport failure") from None
        else:
            if response.ok:
                if historical:
                    d=response.json()
                    if "observations" in d and "count" in d:
                        tmp=path.with_suffix(".tmp");tmp.write_text(json.dumps({"identity":identity,"data":d}));tmp.replace(path)
                return response
            if response.status_code==429:
                delay=max(60,delay)
                raw=response.headers.get("Retry-After")
                if raw:
                    try: delay=max(delay,float(raw))
                    except ValueError:
                        try: delay=max(delay,parsedate_to_datetime(raw).timestamp()-time.time())
                        except (ValueError,TypeError): pass
                if delay>600: raise RuntimeError("FRED retry window exceeds budget")
            if response.status_code not in (429,500,502,503,504) or attempt==4:
                raise RuntimeError(f"FRED {params['series_id']} mode {params['output_type']} window {params['realtime_start']}: HTTP {response.status_code}")
        time.sleep(delay)
    raise RuntimeError("FRED retry exhausted")

def initial_releases(s,diag):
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
            response=fred_get({"series_id":s,"api_key":key,"file_type":"json","realtime_start":start,"realtime_end":end,"output_type":1,"observation_start":"2015-01-01","limit":100000,"offset":offset})
            if not response.ok:
                try: msg=str(response.json().get("error_message",""))[:300].replace(key,"[redacted]")
                except Exception: msg="Non-JSON response"
                raise RuntimeError(f"FRED {s}: HTTP {response.status_code}: {msg}")
            d=response.json();batch=d["observations"];rows.extend(batch);offset+=len(batch)
            if offset>=int(d["count"]): break
            if not batch: raise ValueError("incomplete vintage pagination")
    diag['downloaded']=len(rows)
    if not rows: raise ValueError('No initial release observations')
    f=pd.DataFrame(rows)
    f["value"]=pd.to_numeric(f.value,errors="coerce")
    f["release"]=pd.to_datetime(f.realtime_start,errors="coerce")
    f["observation"]=pd.to_datetime(f.date)
    diag["missing"]=int(f[["value","release","observation"]].isna().any(axis=1).sum())
    diag["early_release"]=int((f.release<f.observation).sum())
    # Reject early releases rather than shifting them to invented publication dates.
    f=f.dropna(subset=["release","observation"]).sort_values(["observation","release"])
    diag["duplicates"]=int(f.duplicated("observation").sum())
    f=f.drop_duplicates("observation")
    f=f[(f.release>=f.observation)&f.value.notna()]
    # Window boundary can truncate vintage starts: reject ambiguous boundary records.
    f=f[~((f.release.dt.month==1)&(f.release.dt.day==1)&((f.release.dt.year-2015)%3==0))]
    diag["valid"]=len(f)
    for col in ["release","observation"]:
        diag[col+"_first"]=str(f[col].min().date()) if len(f) else None
        diag[col+"_last"]=str(f[col].max().date()) if len(f) else None
    if len(f)<24: raise ValueError("Fewer than 24 valid initial releases")
    # Independent API mode: initial-release-only observations, queried in overlapping vintage windows.
    check=[]
    for year in range(2015,date.today().year+1):
        params={"series_id":s,"api_key":key,"file_type":"json","realtime_start":f"{year}-01-01","realtime_end":min(date(year,12,31),date.today()).isoformat(),"output_type":4,"observation_start":"2015-01-01","limit":100000}
        offset=0
        while True:
            data=fred_get(dict(params,offset=offset)).json()
            batch=data["observations"];check.extend(batch);offset+=len(batch)
            if offset>=int(data["count"]): break
            if not batch: raise ValueError("Audit pagination incomplete")
    q=pd.DataFrame(check)
    q["observation"]=pd.to_datetime(q.date);q["audit_release"]=pd.to_datetime(q.realtime_start);q["audit_value"]=pd.to_numeric(q.value,errors="coerce")
    q=q.sort_values("audit_release").drop_duplicates("observation")
    f=f.merge(q[["observation","audit_release","audit_value"]],on="observation",how="left")
    match=(f.release==f.audit_release)&np.isclose(f.value,f.audit_value,rtol=1e-10,atol=1e-10)
    diag["audit_compared"]=len(f);diag["audit_matched"]=int(match.sum());diag["audit_rejected"]=int((~match).sum())
    f=f[match].sort_values("observation").reset_index(drop=True)
    diag["audit_valid"]=len(f)
    if len(f)<24: raise ValueError("Insufficient audited releases")
    return f


def align(g,f,s):
    v=f.value
    if s=="CPIAUCSL": change=v.pct_change(12,fill_method=None)*100; lag=12
    elif s=="INDPRO": change=v.pct_change(12,fill_method=None)*100; lag=12
    elif s=="UNRATE": change=v.diff(3); lag=3
    else: change=v.diff(20); lag=20
    if s in ["CPIAUCSL","INDPRO","UNRATE"]:
        months=f.observation.dt.year*12+f.observation.dt.month
        lookup=pd.Series(v.to_numpy(),index=months)
        releases=pd.Series(f.release.to_numpy(),index=months)
        prior=pd.Series(lookup.reindex(months-lag).to_numpy(),index=f.index)
        prior_release=pd.Series(releases.reindex(months-lag).to_numpy(),index=f.index)
        change=v-prior if s=="UNRATE" else (v/prior-1)*100
    else:
        prior_release=f.release.shift(lag)
    events=pd.DataFrame({"release":pd.concat([f.release,prior_release],axis=1).max(axis=1),"observation":f.observation,"value":v,"change":change}).dropna().sort_values(["release","observation"])
    events=events[events.observation==events.observation.cummax()].drop_duplicates("release",keep="last")
    left=pd.DataFrame({"date":pd.to_datetime(g.index,utc=True).tz_convert(None).normalize().astype("datetime64[ns]")})
    events["release"]=events.release.astype("datetime64[ns]")
    x=pd.merge_asof(left,events,left_on="date",right_on="release",allow_exact_matches=False)
    valid=(x.date-x.observation).dt.days <= (100 if s in ["CPIAUCSL","UNRATE","INDPRO"] else 45)
    return pd.DataFrame({"value":x.value.where(valid).to_numpy(),"change":x.change.where(valid).to_numpy()},index=g.index)

def economic_snapshot():
    url="https://atelierolah-droid.github.io/economic-radar/data.json"
    try:
        r=requests.get(url,timeout=30);r.raise_for_status();d=r.json()
        return {"status":"ok","url":url,"retrieved_utc":pd.Timestamp.now(tz="UTC").isoformat(),"sha256":hashlib.sha256(r.content).hexdigest(),"source_updated":d.get("updated"),"data":d,"historical_model_use":False}
    except Exception as e: return {"status":"unavailable","url":url,"error":type(e).__name__,"historical_model_use":False}

def classify(m):
    valid=m.notna().all(axis=1)
    contraction=(m["INDPRO_change"]<0)&(m["UNRATE_change"]>=.3)
    inflation=m["CPIAUCSL_change"]>=3
    stress=m["VIXCLS_value"]>=30
    return pd.Series(np.select([~valid,stress,contraction&inflation,contraction,inflation],["unknown","stress","stagflation","contraction","inflation"],default="expansion_or_mixed"),index=m.index)

def run():
    g=bars("GC=F");fx=bars("EURUSD=X")
    g["fx"]=fx.Close.reindex(g.index-pd.Timedelta(days=1),method="ffill",tolerance=pd.Timedelta(days=4)).to_numpy()
    c=g.Close
    tr=pd.concat([g.High-g.Low,(g.High-c.shift()).abs(),(g.Low-c.shift()).abs()],axis=1).max(axis=1)
    g["atr_prev"]=tr.ewm(alpha=1/14,adjust=False,min_periods=14).mean().shift()
    g["trend"]=np.sign(c.ewm(span=50,min_periods=50,adjust=False).mean()-c.ewm(span=200,min_periods=200,adjust=False).mean()).shift()
    g["breakout"]=(c>g.High.shift(1).rolling(20).max()).shift(1).fillna(False)
    g["pullback"]=((c<c.ewm(span=20,adjust=False).mean())&(c>c.shift())).shift(1).fillna(False)
    g=g.iloc[200:].dropna()
    diag={};m=pd.DataFrame(index=g.index)
    for s in SERIES:
        diag[s]={}
        try:
            x=align(g,initial_releases(s,diag[s]),s)
            for k in x: m[s+"_"+k]=x[k]
        except Exception as e:
            diag[s]["error"]=type(e).__name__
            if isinstance(e,RuntimeError): diag[s]["detail"]=str(e)
            for k in ["value","change"]: m[s+"_"+k]=np.nan
    regime=classify(m)
    # Macro blocks entries only; existing technical exits preserved.
    for name,allowed in {"regime_defensive":["stress","contraction","stagflation"],"regime_broad":["stress","contraction","stagflation","inflation","expansion_or_mixed"]}.items():
        ok=regime.isin(allowed)&(m.DFII10_change<=0)
        g[name]=np.where(g.trend==-1,-1,np.where((g.trend==1)&ok,1,0))
    # Each filter is tested against the same fold-specific technical configuration.
    filters={"DFII10":m.DFII10_change<=0,"DFF":m.DFF_change<=0,"CPIAUCSL":m.CPIAUCSL_change>=3,"VIXCLS":m.VIXCLS_value>=25,"UNRATE":m.UNRATE_change>=.3,"INDPRO":m.INDPRO_change<0}
    for k,ok in filters.items():
        g["only_"+k]=np.where(g.trend==-1,-1,np.where((g.trend==1)&ok,1,0))
    # Predeclared regime policies; no fitting on evaluation periods.
    breakout=g.breakout
    pullback=g.pullback
    policies={
      "adaptive": ((regime=="stress")&breakout)|((regime=="contraction")&(m.DFF_change<=0))|((regime=="stagflation")&(m.DFII10_change<=0))|((regime=="inflation")&pullback&(m.DFII10_change<=0))|((regime=="expansion_or_mixed")&breakout),
      "adaptive_defensive": ((regime=="stress")&breakout)|((regime.isin(["contraction","stagflation"]))&(m.DFII10_change<=0)&(m.DFF_change<=0))
    }
    for k,ok in policies.items(): g[k]=np.where(g.trend==-1,-1,np.where((g.trend==1)&ok,1,0))
    g["NO TRADE"]=0
    prices=g[["Open","High","Low","Close","atr_prev"]].to_numpy(dtype=float)/g.fx.to_numpy()[:,None]
    signals={k:g[k].to_numpy() for k in ["trend","regime_defensive","regime_broad","NO TRADE",*policies,*["only_"+k for k in filters]]}
    import itertools
    params=list(itertools.product([2,3,4,5,6],[.0025,.005],[.15,.20,.30],[0,3,5,10]))
    def select(keys,a):
        candidates=[]
        for k in keys:
            for p in params:
                cfg=(k,*p);v=simulate(cfg,0,a,prices,signals)
                score=v["return_pct"]+v["drawdown_pct"]+2*v["sharpe"]
                if v["orders"]>=4 and v["return_pct"]>0 and score>0 and not v["halted"]: candidates.append((score,cfg,v))
        if candidates: return max(candidates,key=lambda x:x[0])[1:]
        cfg=("NO TRADE",4,.005,.2,5)
        return cfg,simulate(cfg,0,a,prices,signals)
    folds=[];edges=[int(len(g)*x) for x in [.4,.55,.7,.85,1]]
    for a,b in zip(edges,edges[1:]):
        coverage={s:float(m[[s+"_value",s+"_change"]].iloc[:a].notna().all(axis=1).mean()) for s in SERIES}
        joint=float((regime.iloc[:a]!="unknown").mean())
        tech,tt=select(["trend"],a)
        comb,ct=select(["regime_defensive","regime_broad",*policies] if joint>=.8 else [],a)
        ablation={k:{"train":simulate(("only_"+k,*tech[1:]),0,a,prices,signals),"test":simulate(("only_"+k,*tech[1:]),a,b,prices,signals)} for k in filters}
        v=np.r_[10000.,10000./(prices[a,0]*1.001)*prices[a:b,3]];v[-1]*=.999
        benchmark={"return_pct":float((v[-1]/10000-1)*100),"drawdown_pct":float((v/np.maximum.accumulate(v)-1).min()*100),"fees_eur":float(10000/1.001*.001+v[-1]/.999*.001)}
        folds.append({"individual_filters":ablation,"buy_hold":benchmark,"train_end":str(g.index[a-1]),"test_start":str(g.index[a]),"test_end":str(g.index[b-1]),"train_coverage":coverage,"joint_train_coverage":joint,"test_coverage":{s:float(m[[s+"_value",s+"_change"]].iloc[a:b].notna().all(axis=1).mean()) for s in SERIES},"joint_test_coverage":float((regime.iloc[a:b]!="unknown").mean()),"technical":{"config":tech,"train":tt,"test":simulate(tech,a,b,prices,signals)},"combined":{"config":comb,"train":ct,"test":simulate(comb,a,b,prices,signals)},"regimes":regime.iloc[a:b].value_counts().to_dict()})
    from macro_optimization import optimize
    optimization=optimize(g,m,regime,prices,folds)
    from profitability import research
    profitability=research(g,prices,folds)
    return {"profitability":profitability,"optimization":optimization,"status":"ok" if all(x["joint_train_coverage"]>=.8 and x["joint_test_coverage"]>=.8 for x in folds) else "macro_coverage_insufficient","folds":folds,"diagnostics":diag,"latest_regime":regime.iloc[-1],"returns":{k:float((np.prod([1+x[k]["test"]["return_pct"]/100 for x in folds])-1)*100) for k in ["technical","combined"]},"limitations":"ALFRED output_type 1 vintage intervals, earliest returned record; boundary records excluded conservatively. Cross-check against output_type 4; agreement is API consistency, not independent source authentication. Individual filters use technical fold parameters, not causal attribution. Buy and hold is full exposure, unlike capped strategies. Fixed mandatory series, strict prior calendar release date, training-only coverage gate. Regimes are experimental proxies, not official recession dates. Economic Radar current snapshot only, no historical use without timestamped archives. Same V0.6.2 risk engine and grid, reset capital each fold, no pristine holdout, futures proxy, approximate FX, no spread or rollover."}

if __name__=="__main__":
    try: result=run()
    except Exception as e:
        print("Macro validation failed:",type(e).__name__)
        result={"status":"unavailable","error":type(e).__name__}
    result.update(version="0.6.6.1",run_id=os.getenv("GITHUB_RUN_ID"),source_sha=os.getenv("GITHUB_SHA"),economic_radar=economic_snapshot())
    Path("macro_validation.json").write_text(json.dumps(result,indent=2,allow_nan=False))
    if result["status"]!="ok": raise SystemExit(1)
