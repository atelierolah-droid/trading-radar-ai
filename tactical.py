import json, os, gzip, hashlib, traceback
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
import pandas as pd
import yfinance as yf

CAPITAL=2000.
FEE=.0015 # per side, includes assumed spread/slippage
ASSETS=["GLD","SLV","SPY","QQQ","NVDA","TSLA","MSFT","AAPL","USO","BTC-USD"]
RULES=["momentum","breakout","reversion","NO TRADE"]
DIAG={}
ARCHIVE=Path("tactical_archive.json.gz")
STORE=json.loads(gzip.decompress(ARCHIVE.read_bytes())) if ARCHIVE.exists() else {}
def bars(symbol):
    f=yf.Ticker(symbol).history(period="60d",interval="15m",auto_adjust=False,raise_errors=True)
    f.index=pd.to_datetime(f.index,utc=True)
    f=f[~f.index.duplicated()].sort_index()
    f=f[f.index+pd.Timedelta(minutes=15)<=pd.Timestamp.now(tz="UTC")-pd.Timedelta(minutes=15)]
    f=f[["Open","High","Low","Close","Volume"]].dropna()
    f=f[(f[["Open","High","Low","Close"]]>0).all(axis=1)]
    f=f[(f.High>=f[["Open","Close","Low"]].max(axis=1)) & (f.Low<=f[["Open","Close","High"]].min(axis=1))]
    old=pd.DataFrame(STORE.get(symbol,[]),columns=["time","Open","High","Low","Close","Volume"])
    old.index=pd.to_datetime(old.pop("time"),utc=True)
    fresh=len(f); last=f.index.max() if fresh else None
    f=pd.concat([old,f]).sort_index(); f=f[~f.index.duplicated(keep="last")]
    f=f[f.index>=pd.Timestamp.now(tz="UTC")-pd.Timedelta(days=365)]
    STORE[symbol]=[[t.isoformat(),*map(float,row)] for t,row in zip(f.index,f.to_numpy())]
    DIAG[symbol]={"fresh_bars":fresh,"archive_bars":len(f),"first":f.index.min().isoformat() if len(f) else None,"last":f.index.max().isoformat() if len(f) else None,"provider_last":last.isoformat() if last is not None else None,"gap_over_15m":int((f.index.to_series().diff()>pd.Timedelta(minutes=15)).sum())}
    if len(f)<200: raise ValueError("insufficient bars")
    return f

def prepare(f,fx):
    c=f.Close
    tr=pd.concat([f.High-f.Low,(f.High-c.shift()).abs(),(f.Low-c.shift()).abs()],axis=1).max(axis=1)
    f["atr"]=tr.rolling(14).mean()
    mean=c.rolling(20).mean();sd=c.rolling(20).std()
    f["momentum"]=((c>c.ewm(span=50).mean())&(c.pct_change(8)>.005)).astype(int)
    f["breakout"]=(c>f.High.rolling(20).max().shift()).astype(int)
    f["reversion"]=((c<mean-2*sd)&(c>c.shift())).astype(int)
    # Only use FX bars completed strictly before asset bar opens.
    f["fx"]=fx.Close.reindex(f.index-pd.Timedelta(minutes=15),method="ffill",tolerance=pd.Timedelta(days=4)).to_numpy()
    f["strength"]=c.pct_change(8).abs()/ (f.atr/c)
    # Completed UTC buckets only; no partial bucket or future close.
    for hours in (1,4):
        grouped=c.resample(f"{hours}h",label="right",closed="left").agg(["last","count"])
        grouped=grouped[grouped["count"]==hours*4]["last"]
        trend=(grouped>grouped.ewm(span=20,min_periods=20).mean()).astype(int)
        f[f"trend{hours}"]=trend.reindex(f.index+pd.Timedelta(minutes=15),method="ffill",tolerance=pd.Timedelta(days=4)).to_numpy()
    vol=f.atr/c
    allowed=(vol>=.0015)&(vol<=.025)&(4*vol>=8*FEE)&(f.trend1==1)&(f.trend4==1)
    for k in RULES[:-1]:
        f[k]=(f[k].astype(bool)&allowed).astype(int)
    f["NO TRADE"]=0
    return f

def simulate(frames,rule,start,end, audit=None):
    def count(k):
        if audit is not None: audit[k]=audit.get(k,0)+1
    if rule=="NO TRADE": return {"return_pct":0.,"equity_eur":CAPITAL,"drawdown_pct":0.,"fees_eur":0.,"closed_trades":0,"win_rate_pct":None,"halted":False,"open_positions":0,"trades":[],"curve":[]}
    # Signals at completed bar, entry at next available bar open. No overnight
    # assumption: gaps execute at actual next open. Portfolio shared across assets.
    events={}
    for s,f in frames.items():
        prev=f[["atr",rule,"strength"]].shift(1)
        for t,row in f.loc[(f.index>=start)&(f.index<end)].iterrows():
            p=prev.loc[t]
            events.setdefault(t,[]).append((s,row,p))
    cash=peak=CAPITAL;positions={};marks={};trades=[];curve=[];fees=0.;halt=False;day=None;day_equity=CAPITAL;day_halt=False
    def equity(): return cash+sum(v["qty"]*marks.get(s,v["entry"]) for s,v in positions.items())
    def close(s,p,t,reason):
        nonlocal cash,fees
        v=positions.pop(s);gross=v["qty"]*p;fee=gross*FEE;cash+=gross-fee;fees+=fee
        trades.append({"asset":s,"entry_time":v["time"].isoformat(),"exit_time":t.isoformat(),"entry_eur":v["entry"],"exit_eur":p,"pnl_eur":gross-fee-v["cost"],"reason":reason})
    for t,rows in sorted(events.items()):
        valid=[(s,r,p) for s,r,p in rows if np.isfinite(r.fx) and r.fx>0]
        for s,r,p in valid: marks[s]=r.Open/r.fx
        eq=equity()
        if day!=t.date(): day=t.date();day_equity=curve[-1][1] if curve else CAPITAL;day_halt=False
        if eq<=day_equity-40: day_halt=True
        if eq<=peak-200: halt=True
        exited=set()
        for s,r,p in valid:
            if s not in positions: continue
            v=positions[s];op=r.Open/r.fx
            if halt or day_halt or op<=v["stop"] or op>=v["target"] or t-v["time"]>=pd.Timedelta(hours=72):
                close(s,min(op,v["target"]) if op>=v["target"] and not(halt or day_halt) else op,t,"open_exit");exited.add(s)
        for s,r,p in rows:
            if p[rule]==1:
                count("next_open_signal")
                if not (np.isfinite(r.fx) and r.fx>0): count("invalid_fx")
        for s,r,p in sorted(valid,key=lambda x:float(x[2].strength) if np.isfinite(x[2].strength) else -1,reverse=True):
            if p[rule]!=1: continue
            if halt or day_halt: count("halt");continue
            if s in positions: count("already_open");continue
            if s in exited: count("same_bar_exit");continue
            if len(positions)>=3: count("position_limit");continue
            op=r.Open/r.fx;distance=2*p.atr/r.fx
            if not np.isfinite(distance) or 2*distance/op<8*FEE: count('entry_cost_or_atr');continue
            if not np.isfinite(distance) or not 0<distance<op: count('invalid_stop');continue
            qty=min(10/(distance+FEE*(2*op-distance)),cash/(op*(1+FEE)),equity()*.35/(op*(1+FEE)))
            if qty*op<25: count('minimum_notional');continue
            count('entered')
            cost=qty*op*(1+FEE);cash-=cost;fees+=qty*op*FEE
            positions[s]={"qty":qty,"entry":op,"cost":cost,"stop":op-distance,"target":op+2*distance,"time":t}
        for s,r,p in valid:
            if s in positions:
                v=positions[s]
                if r.Low/r.fx<=v["stop"]: close(s,v["stop"],t,"stop")
                elif r.High/r.fx>=v["target"]: close(s,v["target"],t,"target")
            marks[s]=r.Close/r.fx
        eq=equity();peak=max(peak,eq)
        if eq<=day_equity-40: day_halt=True
        if eq<=peak-200: halt=True
        curve.append([t.isoformat(),eq])
    vals=np.array([CAPITAL]+[x[1] for x in curve])
    return {"return_pct":float((vals[-1]/CAPITAL-1)*100),"equity_eur":float(vals[-1]),"drawdown_pct":float((vals/np.maximum.accumulate(vals)-1).min()*100),"fees_eur":fees,"closed_trades":len(trades),"win_rate_pct":100*sum(x["pnl_eur"]>0 for x in trades)/len(trades) if trades else None,"halted":halt,"open_positions":len(positions),"trades":trades,"curve":curve[::16]+(curve[-1:] if curve else [])}

def benchmark(frames,start,end):
    # Equal initial allocations, uninvested slices remain cash until first bar.
    pieces=[]
    for f in frames.values():
        g=f.loc[(f.index>=start)&(f.index<end)].dropna(subset=["fx"])
        if g.empty: continue
        entry=g.Open.iloc[0]/g.fx.iloc[0]
        pieces.append((g.Close/g.fx)/entry*(1-FEE)/(1+FEE))
    if not pieces: return {"return_pct":0.,"drawdown_pct":0.}
    v=pd.concat(pieces,axis=1).sort_index().ffill().fillna(1).sum(axis=1)
    v=(v+len(frames)-len(pieces))/len(frames)
    a=np.r_[1.,v.to_numpy()]
    return {"return_pct":float((a[-1]-1)*100),"drawdown_pct":float((a/np.maximum.accumulate(a)-1).min()*100)}

def run():
    fx=bars("EURUSD=X");frames={};errors={};scanner=[]
    for s in ASSETS:
        try:
            f=prepare(bars(s),fx);frames[s]=f
            row=f.iloc[-1];age=(pd.Timestamp.now(tz="UTC")-f.index[-1]-pd.Timedelta(minutes=15)).total_seconds()/60
            DIAG[s].update({"fx_coverage":float(f.fx.notna().mean()),"trend1_coverage":float(f.trend1.notna().mean()),"trend4_coverage":float(f.trend4.notna().mean()),"filtered_signals":{k:int(f[k].sum()) for k in RULES[:-1]}})
            scanner.append({"asset":s,"as_of":f.index[-1].isoformat(),"price_usd":float(row.Close),"age_minutes":age,"signals":[k for k in RULES[:-1] if row[k]==1] if age<=60 else [],"status":"recent" if age<=60 else "stale_or_closed"})
        except Exception as e: errors[s]=type(e).__name__
    if len(frames)!=len(ASSETS): return {"status":"unavailable","reason":"incomplete fixed universe","errors":errors,"scanner":scanner}
    start=max(f.index[0] for f in frames.values())+pd.Timedelta(days=7)
    end=min(f.index[-1] for f in frames.values())+pd.Timedelta(minutes=15)
    if end-start<pd.Timedelta(days=20): return {"status":"unavailable","reason":"insufficient common history","errors":errors,"scanner":scanner}
    edges=[start+(end-start)*x for x in [.4,.55,.7,.85,1]]
    folds=[]
    for a,b in zip(edges,edges[1:]):
        train={k:simulate(frames,k,start,a) for k in RULES}
        eligible=[k for k in RULES[:-1] if train[k]["closed_trades"]>=10 and train[k]["return_pct"]>0 and not train[k]["halted"] and train[k]["return_pct"]+train[k]["drawdown_pct"]>0]
        selected=max(eligible,key=lambda k:train[k]["return_pct"]+train[k]["drawdown_pct"]) if eligible else "NO TRADE"
        test={k:simulate(frames,k,a,b) for k in RULES}
        folds.append({"start":a.isoformat(),"end":b.isoformat(),"selected":selected,"training":train,"evaluation":test,"benchmark":benchmark(frames,a,b)})
    compounded=float((np.prod([1+x["evaluation"][x["selected"]]["return_pct"]/100 for x in folds])-1)*100)
    return {"status":"ok","capital_eur":CAPITAL,"scanner":scanner,"errors":errors,"start":start.isoformat(),"end":end.isoformat(),"folds":folds,"selected":folds[-1]["selected"],"walk_forward_return_pct":compounded,"limitations":"Research only. Four expanding folds, independently reset capital, no pristine holdout. Fixed universe, historical Yahoo data may be revised; archive retains latest provider values, not point-in-time vintages. UTC complete 1h/4h buckets omit partial sessions; FX approximate; gaps can exceed limits. Benchmark equal weight, fractional positions, entry cost and estimated exit cost, no dividends. Strategy marks open positions without exit fee. No live orders or persistent paper positions. Archive rolling 365 days."}

if __name__=="__main__":
    try: result=run()
    except Exception as e:
        traceback.print_exc()
        result={"status":"unavailable","reason":type(e).__name__}
    if result.get("status")=="ok":
        try:
            # Import the running module, not a second copy of the archive.
            import sys
            sys.modules["tactical"]=sys.modules[__name__]
            from tactical_research import research
            from tactical_filter_lab import diagnostics, variant
            fx=pd.DataFrame(STORE["EURUSD=X"],columns=["time","Open","High","Low","Close","Volume"])
            fx.index=pd.to_datetime(fx.pop("time"),utc=True)
            frames={}
            for s in ASSETS:
                f=pd.DataFrame(STORE[s],columns=["time","Open","High","Low","Close","Volume"])
                f.index=pd.to_datetime(f.pop("time"),utc=True)
                frames[s]=prepare(f,fx)
            start,end=pd.Timestamp(result["start"]),pd.Timestamp(result["end"])
            from tactical_compare import compare
            experiment=research(variant(frames),start,end)
            result["experimental"]={"status":"ok","research":experiment,
                "filters":diagnostics(frames,start,end),
                "comparison":compare(frames,fx,start,result,experiment)}
        except Exception as e:
            traceback.print_exc()
            result["experimental"]={"status":"unavailable","reason":type(e).__name__}
    raw=json.dumps(STORE,allow_nan=False,separators=(",",":")).encode()
    ARCHIVE.write_bytes(gzip.compress(raw,mtime=0))
    result.update({"version":"0.7.1","updated":datetime.now(timezone.utc).isoformat(),"diagnostics":DIAG,"provenance":{"run_id":os.getenv("GITHUB_RUN_ID"),"run_attempt":os.getenv("GITHUB_RUN_ATTEMPT"),"source_sha":os.getenv("GITHUB_SHA"),"archive_sha256":hashlib.sha256(ARCHIVE.read_bytes()).hexdigest(),"source":"Yahoo Finance via yfinance"}})
    Path("tactical.json").write_text(json.dumps(result,allow_nan=False,indent=2))
