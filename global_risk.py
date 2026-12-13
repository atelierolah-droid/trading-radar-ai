import numpy as np
import pandas as pd
from portfolio import dec,equity,stamp,save
from datetime import datetime,timezone
from execution import ASSETS
GROUPS={"metals":["GLD","SLV"],"equities":["SPY","QQQ","NVDA","TSLA","MSFT","AAPL"],"oil":["USO"],"crypto":["BTC-USD"]}
def exposures(s):
    out={}
    for k,p in s["positions"].items():
        a=k.split(":",1)[1]
        if a not in ASSETS: raise ValueError("unknown asset")
        out[a]=out.get(a,0)+float(dec(p["qty"])*dec(s["marks"][k]["eur"]))
    return out
def metrics(s,returns):
    x=exposures(s);eq=float(equity(s))
    if eq<=0: raise ValueError("invalid equity")
    if len(returns)<60 or not np.isfinite(returns.to_numpy()).all(): raise ValueError("insufficient returns")
    corr=returns.corr()
    if any(a not in returns for a in x): raise ValueError("missing held asset history")
    pnl=sum((returns[a]*v for a,v in x.items()),pd.Series(0.,index=returns.index))
    losses=-pnl.to_numpy();var=max(0.,float(np.quantile(losses,.95)))
    es=max(0.,float(np.mean(np.sort(losses)[-max(1,int(np.ceil(len(losses)*.05))):])))
    groups={g:sum(x.get(a,0) for a in aa) for g,aa in GROUPS.items()}
    stress={}
    for g,shock in [("equities",.3),("crypto",.5),("metals",.2),("oil",.4)]:
        stress[g]=groups[g]*shock
    stress["usd_down"]=sum(x.values())*.1
    stress["combined"]=sum(groups[g]*v for g,v in [("equities",.3),("crypto",.5),("metals",.2),("oil",.4)])+sum(x.values())*.1
    return {"equity":eq,"exposure":sum(x.values()),"assets":x,"groups":groups,"correlation":corr.astype(object).where(pd.notna(corr),None).to_dict(),"var95_eur":var,"es95_eur":es,"stress_loss_eur":stress,"observations":len(returns)}
def preflight(s,fill,returns,now=None):
    now=now or datetime.now(timezone.utc)
    if fill["side"]=="SELL": return
    m=metrics(s,returns);eq=m["equity"];a=fill["asset"]
    if a not in returns or returns[a].std()<=0: raise ValueError("missing volatility")
    for mark in s["marks"].values():
        if not 0<=(now-stamp(mark["time"])).total_seconds()<=900: raise ValueError("stale mark")
    value=float(dec(fill["qty"])*dec(fill["price"])*dec(fill["fx_eur_per_quote"]))
    fee=float(dec(fill["fee_eur"]));eq-=fee
    if eq<=0 or m["exposure"]+value>.3*eq: raise ValueError("global exposure")
    for g,aa in GROUPS.items():
        if a in aa and m["groups"][g]+value>.2*eq: raise ValueError("group concentration")
    correlated=[b for b in m["assets"] if b==a or returns[a].corr(returns[b])>=.75]
    if value+sum(m["assets"][b] for b in correlated)>.2*eq: raise ValueError("correlated concentration")
    account=fill["account"]
    sub=float(dec(s["accounts"][account]))+sum(float(dec(p["qty"])*dec(s["marks"][k]["eur"])) for k,p in s["positions"].items() if k.startswith(account+":"))
    # Volatility budget, not guaranteed stop-loss risk.
    if value*max(.01,2*float(returns[a].std()))+fee>.005*sub: raise ValueError("position risk budget")
    today=now.date()
    earlier=[h for h in s["history"] if stamp(h["time"]).date()<today]
    baseline=float(earlier[-1]["equity_eur"]) if earlier else 10000.
    if eq<=.98*baseline or eq<=.9*float(dec(s["peak"])): raise ValueError("loss limit")
def historical():
    import yfinance as yf
    from datetime import timedelta
    end=datetime.now(timezone.utc).date()
    raw=yf.download(list(ASSETS)+["EURUSD=X"],start=str(end-timedelta(days=365)),end=str(end),auto_adjust=True,progress=False,threads=False)["Close"]
    raw=raw.dropna()
    eur=raw[list(ASSETS)].div(raw["EURUSD=X"],axis=0)
    if (eur<=0).any().any(): raise ValueError("invalid prices")
    return eur.pct_change().dropna().tail(120)
if __name__=="__main__":
    import json
    from pathlib import Path
    s=json.loads(Path("portfolio_ledger.json").read_text())
    try:
        ret=historical();out=metrics(s,ret);out.update(status="ok",last_date=str(ret.index[-1]),source="Yahoo Finance adjusted daily closes; common dates; EUR conversion")
    except Exception as e:
        out={"status":"unavailable","error":type(e).__name__}
    out.update(version="0.8.3.1",mode="paper_disabled")
    save("global_risk_report.json",out)
    if out["status"]!="ok": raise SystemExit(1)
