import json
from pathlib import Path
import numpy as np
import pandas as pd
from backtest import bars
from risk import simulate_risk, CONFIG
from dynamic_risk import simulate_dynamic
from optimization import lab
from macro_intelligence import macro_test
import os

def compare():
    g=bars("GC=F")
    fx=bars("EURUSD=X")
    # Strictly earlier dated FX close for both valuations: approximate, not synchronized.
    fx.index=pd.to_datetime(fx.index)
    g.index=pd.to_datetime(g.index)
    g["fx"]=fx.Close.reindex(g.index-pd.Timedelta(days=1),method="ffill").to_numpy()
    g=g.dropna()
    g=g[(g.Open>0)&(g.Close>0)&(g.fx>0)]
    s=g.Close
    tr=pd.concat([g.High-g.Low,(g.High-s.shift(1)).abs(),(g.Low-s.shift(1)).abs()],axis=1).max(axis=1)
    g['atr_prev']=tr.ewm(alpha=1/14,adjust=False,min_periods=14).mean().shift(1)
    ema=lambda n:s.ewm(span=n,adjust=False,min_periods=n).mean()
    delta=s.diff()
    gain=delta.clip(lower=0).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    loss=(-delta.clip(upper=0)).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    rsi=(100-100/(1+gain/loss)).mask((gain==0)&(loss==0),50)
    macd=ema(12)-ema(26)
    hist=macd-macd.ewm(span=9,adjust=False,min_periods=9).mean()
    mid=s.rolling(20).mean()
    lower=mid-2*s.rolling(20).std(ddof=0)
    momentum=s.pct_change(20)
    score=np.sign(ema(50)-ema(200))+np.sign(s-ema(20))+np.sign(hist)+np.where((rsi>50)&(rsi<70),1,np.where((rsi>30)&(rsi<50),-1,0))
    rules={
      "trend":(ema(50)>ema(200),ema(50)<ema(200)),
      "mean_reversion":((s<lower)&(rsi<35), (s>=mid)|(rsi>60)),
      "breakout":(s>s.rolling(20).max().shift(1),s<s.rolling(10).min().shift(1)),
      "momentum":((momentum>0)&(rsi>55),(momentum<0)|(rsi<45)),
      "hybrid":(score>=3,score<=-3)}
    # Regime uses only information available at signal close.
    vol=s.pct_change().rolling(20).std()*np.sqrt(252)
    bullish=(ema(50)>ema(200))&(s>ema(200))
    bearish=(ema(50)<ema(200))&(s<ema(200))
    lateral=~bullish&~bearish
    high_vol=vol>.25
    adaptive_buy=~high_vol&((bullish&(score>=3))|(lateral&rules["mean_reversion"][0]))
    adaptive_sell=high_vol|bearish|(bullish&(score<=-3))|(lateral&rules["mean_reversion"][1])
    rules["adaptive"]=(adaptive_buy&~adaptive_sell,adaptive_sell)
    for k,(buy,sell) in rules.items():
        g[k]=pd.Series(np.select([buy,sell],[1,-1],default=0),index=g.index).shift(1)
    g=g.iloc[200:].dropna()
    if len(g)<500: raise ValueError("insufficient history")
    split=int(len(g)*.7)
    def simulate(frame,key):
        cash=10000.;qty=0.;cost=0.;fees=0.;orders=0;closed=[];curve=[]
        for i,(_,row) in enumerate(frame.iterrows()):
            p=row.Open/row.fx
            signal=1 if key=="passive" and i==0 else 0 if key in ("passive","cash") else row[key]
            if signal==1 and qty==0:
                budget=cash*.3;qty=budget/(p*1.001);cost=budget;cash-=budget;fees+=qty*p*.001;orders+=1
            elif signal==-1 and qty>0:
                proceeds=qty*p*.999;cash+=proceeds;closed.append(proceeds-cost);fees+=qty*p*.001;orders+=1;qty=0
            curve.append(cash+qty*row.Close/row.fx)
        v=pd.Series([10000.]+curve);ret=v.pct_change().dropna()
        years=(frame.index[-1]-frame.index[0]).days/365.25
        return {"final_eur":round(curve[-1],2),"return_pct":round((curve[-1]/10000-1)*100,2),"cagr_pct":round(((curve[-1]/10000)**(1/years)-1)*100,2),"drawdown_pct":round(float((v/v.cummax()-1).min())*100,2),"sharpe":round(float(ret.mean()/ret.std()*np.sqrt(252)),3) if ret.std()>0 else None,"orders":orders,"closed_trades":len(closed),"win_rate_pct":round(100*sum(x>0 for x in closed)/len(closed),2) if closed else None,"fees_eur":round(fees,2),"curve":[round(x,2) for x in curve]}
    result={"status":"ok","rules":{"trend":"EMA50 vs EMA200","mean_reversion":"Below lower Bollinger and RSI <35; exit at middle band or RSI >60","breakout":"20-day closing high / 10-day closing low","momentum":"20-day return positive and RSI >55; exit negative return or RSI <45","hybrid":"V0.4 score +/-3","adaptive":"Bullish: hybrid; mixed trend: mean reversion; bearish or annualized 20-day volatility >25%: exit to cash"},"limitations":"Futures proxy; previous-date FX close; 0.1% each side; 30% entry allocation, no leverage; no spread, rollover, taxes or slippage. Previously inspected history means evaluation is not a pristine holdout. Each segment starts in cash."}
    result["risk_config"]=CONFIG
    result["risk_limitations"]="Daily OHLC, stop-first on ambiguous bars; gap stops at open; target gaps at target; drawdown checked at open/close, liquidation next open after close breach; exposure checked at entry/open, not continuously; approximate previous-day FX; no slippage or spread."
    for label,frame in [("development",g.iloc[:split]),("evaluation",g.iloc[split:]),("full",g)]:
        result[label]={"dates":[x.date().isoformat() for x in frame.index],"strategies":{k:simulate(frame,k) for k in [*rules,"passive","cash"]}}
        result[label]["risk_strategies"]={k:simulate_risk(frame,k) for k in rules}
        result[label]["dynamic_strategies"]={k:simulate_dynamic(frame,k) for k in rules}
    result["dynamic_config"]={"atr_period":14,"atr_multiplier":2,"take_profit":None,"signal_reset":True,"risk":.005,"exposure":.30,"halt":.10}
    if os.getenv('RUN_OPTIMIZATION')=='1': result['optimization']=lab(g,list(rules))
    if os.getenv('RUN_OPTIMIZATION')=='1':
        try: result['macro_intelligence']=macro_test(g)
        except Exception as e: result['macro_intelligence']={'status':'unavailable','error':type(e).__name__,'reason':str(e) if isinstance(e,(RuntimeError,ValueError,TypeError,pd.errors.MergeError,KeyError)) else 'Check FRED_API_KEY and initial-release data availability'}
    return result

if __name__=="__main__":
    p=Path("dashboard.json");d=json.loads(p.read_text())
    try:
        previous=d.get("multi_backtest",{}).get("optimization")
        previous_macro=d.get("multi_backtest",{}).get("macro_intelligence")
        d["multi_backtest"]=compare()
        if previous and "optimization" not in d["multi_backtest"]: d["multi_backtest"]["optimization"]=previous
        if previous_macro and "macro_intelligence" not in d["multi_backtest"]: d["multi_backtest"]["macro_intelligence"]=previous_macro
    except Exception as e:
        print("Multi backtest failed:",type(e).__name__)
        d["multi_backtest"]={"status":"unavailable","error":type(e).__name__}
    p.write_text(json.dumps(d,indent=2,allow_nan=False))
