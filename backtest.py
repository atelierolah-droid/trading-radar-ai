import json
from pathlib import Path
import numpy as np
import pandas as pd
import yfinance as yf
from datetime import datetime, timezone

def bars(symbol):
    d=yf.Ticker(symbol).history(period="10y",interval="1d",auto_adjust=False,timeout=30)
    d.index=pd.Index(d.index.date)
    return d.loc[d.index < datetime.now(timezone.utc).date(),["Open","High","Low","Close"]].sort_index().dropna()

def test():
    g=bars("GC=F")
    fx=bars("EURUSD=X")
    # Use previous available FX close at the simulated gold opening.
    g["fx_open"]=fx.Close.shift(1).reindex(g.index,method="ffill")
    g["fx_close"]=fx.Close.reindex(g.index,method="ffill")
    g=g.dropna()
    g=g[(g.Open>0)&(g.Close>0)&(g.fx_open>0)&(g.fx_close>0)]
    s=g.Close
    ema=lambda n:s.ewm(span=n,adjust=False,min_periods=n).mean()
    delta=s.diff()
    gain=delta.clip(lower=0).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    loss=(-delta.clip(upper=0)).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    rsi=(100-100/(1+gain/loss)).mask((gain==0)&(loss==0),50)
    macd=ema(12)-ema(26)
    hist=macd-macd.ewm(span=9,adjust=False,min_periods=9).mean()
    score=np.sign(ema(50)-ema(200))+np.sign(s-ema(20))+np.sign(hist)+np.where((rsi>50)&(rsi<70),1,np.where((rsi>30)&(rsi<50),-1,0))
    g["score"]=score.shift(1)
    g=g.dropna()
    if len(g)<200: raise ValueError("insufficient history")
    fee=.001
    def simulate(mode):
        cash=10000.;qty=0.;cost=0.;fees=0.;orders=0;closed=[]
        curve=[]
        for i,(date,row) in enumerate(g.iterrows()):
            p=row.Open/row.fx_open
            buy=(mode=="strategy" and row.score>=3) or (mode=="passive" and i==0)
            sell=mode=="strategy" and row.score<=-3
            if buy and qty==0:
                budget=cash*.30
                qty=budget/(p*(1+fee));cost=budget;cash-=budget
                fees+=qty*p*fee;orders+=1
            elif sell and qty>0:
                proceeds=qty*p*(1-fee);cash+=proceeds
                closed.append(proceeds-cost);fees+=qty*p*fee;orders+=1;qty=0
            curve.append(cash+qty*row.Close/row.fx_close)
        v=pd.Series([10000.]+curve)
        ret=v.pct_change().dropna()
        years=(g.index[-1]-g.index[0]).days/365.25
        return {"final_eur":round(curve[-1],2),"net_return_pct":round((curve[-1]/10000-1)*100,2),"cagr_pct":round(((curve[-1]/10000)**(1/years)-1)*100,2),"max_drawdown_pct":round(float((v/v.cummax()-1).min())*100,2),"sharpe_zero_rf":round(float(ret.mean()/ret.std()*np.sqrt(252)),3) if ret.std()>0 else None,"orders":orders,"closed_trades":len(closed),"win_rate_pct":round(100*sum(x>0 for x in closed)/len(closed),2) if closed else None,"fees_eur":round(fees,2),"curve":[round(x,2) for x in curve]}
    return {"status":"ok","instrument":"GC=F proxy","currency":"EUR","initial_eur":10000,"fee_rate":fee,"allocation":.30,"dates":[str(x) for x in g.index],"strategy":simulate("strategy"),"passive":simulate("passive"),"cash":simulate("cash"),"limitations":"Continuous futures price proxy, not actual futures or spot execution; approximate daily FX alignment; no spread, roll costs, slippage, interest or taxes; open positions marked to market; in-sample descriptive test."}

if __name__=="__main__":
    p=Path("dashboard.json");d=json.loads(p.read_text())
    try: d["backtest"]=test()
    except Exception as e: d["backtest"]={"status":"unavailable","error":type(e).__name__}
    p.write_text(json.dumps(d,indent=2,allow_nan=False))
