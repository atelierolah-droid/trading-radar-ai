import json
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
import pandas as pd
import yfinance as yf

CAPITAL=2000.
FEE=.0015 # per side, includes assumed spread/slippage
ASSETS=["GLD","SLV","SPY","QQQ","NVDA","TSLA","MSFT","AAPL","USO","BTC-USD"]
RULES=["momentum","breakout","reversion"]
def bars(symbol):
    f=yf.Ticker(symbol).history(period="60d",interval="15m",auto_adjust=False,raise_errors=True)
    f.index=pd.to_datetime(f.index,utc=True)
    f=f[~f.index.duplicated()].sort_index()
    f=f[f.index+pd.Timedelta(minutes=15)<=pd.Timestamp.now(tz="UTC")-pd.Timedelta(minutes=15)]
    f=f[["Open","High","Low","Close","Volume"]].dropna()
    f=f[(f[["Open","High","Low","Close"]]>0).all(axis=1)]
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
    return f

def simulate(frames,rule,start,end):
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
        if day!=t.date(): day=t.date();day_equity=eq;day_halt=False
        if eq<=day_equity-40: day_halt=True
        if eq<=peak-200: halt=True
        exited=set()
        for s,r,p in valid:
            if s not in positions: continue
            v=positions[s];op=r.Open/r.fx
            if halt or day_halt or op<=v["stop"] or op>=v["target"] or t-v["time"]>=pd.Timedelta(hours=72):
                close(s,min(op,v["target"]) if op>=v["target"] and not(halt or day_halt) else op,t,"open_exit");exited.add(s)
        for s,r,p in sorted(valid,key=lambda x:float(x[2].strength) if np.isfinite(x[2].strength) else -1,reverse=True):
            if halt or day_halt or s in positions or s in exited or len(positions)>=3 or p[rule]!=1: continue
            op=r.Open/r.fx;distance=2*p.atr/r.fx
            if not np.isfinite(distance) or not 0<distance<op: continue
            qty=min(10/(distance+FEE*(2*op-distance)),cash/(op*(1+FEE)),equity()*.35/(op*(1+FEE)))
            if qty*op<25: continue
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

def run():
    fx=bars("EURUSD=X");frames={};errors={};scanner=[]
    for s in ASSETS:
        try:
            f=prepare(bars(s),fx);frames[s]=f
            row=f.iloc[-1];age=(pd.Timestamp.now(tz="UTC")-f.index[-1]).total_seconds()/60
            scanner.append({"asset":s,"as_of":f.index[-1].isoformat(),"price_usd":float(row.Close),"signals":[k for k in RULES if row[k]==1] if age<=60 else [],"status":"recent" if age<=60 else "stale_or_closed"})
        except Exception as e: errors[s]=type(e).__name__
    if len(frames)<3: return {"status":"unavailable","errors":errors,"scanner":scanner}
    start=max(f.index[0] for f in frames.values())+pd.Timedelta(days=2)
    end=min(f.index[-1] for f in frames.values())+pd.Timedelta(minutes=15)
    if end-start<pd.Timedelta(days=20): return {"status":"unavailable","reason":"insufficient common history","errors":errors,"scanner":scanner}
    split=start+(end-start)*.7
    train={k:simulate(frames,k,start,split) for k in RULES}
    selected=max(RULES,key=lambda k:train[k]["return_pct"]+train[k]["drawdown_pct"] if train[k]["closed_trades"]>=5 else -1000)
    evaluation={k:simulate(frames,k,split,end) for k in RULES}
    return {"status":"ok","version":"0.7","capital_eur":CAPITAL,"scanner":scanner,"errors":errors,"start":start.isoformat(),"split":split.isoformat(),"end":end.isoformat(),"selected":selected,"training":train,"evaluation":evaluation,"limitations":"Research only; 60-day Yahoo 15-minute history, delayed data, fixed universe with selection bias, 70/30 chronological split not long-term validation. No live orders. Fees plus assumed slippage 0.15% per side; gaps can exceed risk limits. FX approximate; missing bars and closed markets delay exits. Open positions marked, not liquidated. No leverage. Separate hypothetical sleeve, not additive to existing core simulation."}

if __name__=="__main__":
    try: result=run()
    except Exception as e: result={"status":"unavailable","reason":type(e).__name__}
    result["updated"]=datetime.now(timezone.utc).isoformat()
    Path("tactical.json").write_text(json.dumps(result,allow_nan=False,indent=2))
