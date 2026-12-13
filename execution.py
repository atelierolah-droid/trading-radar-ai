"""Manual paper execution model; no broker or order polling."""
from portfolio import dec,stamp,apply,equity,save,initial,report
from datetime import datetime,timezone
from pathlib import Path
import copy,json,fcntl
from contextlib import contextmanager
import exchange_calendars as xc
import pandas as pd

ASSETS={"GLD":"XNYS","SLV":"XNYS","SPY":"XNYS","QQQ":"XNYS","NVDA":"XNYS","TSLA":"XNYS","MSFT":"XNYS","AAPL":"XNYS","USO":"XNYS","BTC-USD":"24/7"}
def fresh(t,now):
    age=(now-stamp(t)).total_seconds()
    if not 0<=age<=900: raise ValueError("stale or future quote")
def session(asset,t):
    venue=ASSETS[asset]
    if venue=="24/7": return True
    return xc.get_calendar(venue).is_open_on_minute(pd.Timestamp(t).floor("min"),ignore_breaks=False)
def quote(q,now):
    fresh(q["time"],now);fresh(q["fx_time"],now)
    mid,fx,volume=map(dec,[q["mid"],q["fx"],q["volume"]])
    if min(mid,fx,volume)<=0: raise ValueError("invalid quote")
    return mid,fx,volume
def model(order,q,now=None):
    now=now or datetime.now(timezone.utc)
    mid,fx,volume=quote(q,now)
    if order["asset"]!=q["asset"] or not session(q["asset"],stamp(q["time"])) or not session(q["asset"],now): raise ValueError("market closed or asset mismatch")
    qty=dec(order["qty"]);side=order["side"];kind=order["type"]
    if qty<=0 or qty>volume*dec(".01") or side not in ("BUY","SELL"): raise ValueError("liquidity or side")
    # Conservative configurable assumptions, not measured order-book costs.
    spread=dec(".001");slip=dec(".0005")+qty/volume*dec(".05")
    sign=1 if side=="BUY" else -1
    touch=mid*(1+sign*spread/2);price=touch*(1+sign*slip)
    if kind=="LIMIT":
        limit=dec(order["limit"])
        if limit<=0: raise ValueError("invalid limit")
        if sign*(price-limit)>0: return None
    elif kind=="STOP":
        stop=dec(order["stop"])
        if stop<=0: raise ValueError("invalid stop")
        if sign*(touch-stop)<0: return None
    elif kind!="MARKET": raise ValueError("unknown order type")
    fee=qty*price*fx*dec(".001")
    return {**order,"time":q["time"],"price":str(price),"fx_eur_per_quote":str(fx),"fee_eur":str(fee),"execution_model":{"mid":str(mid),"spread":str(spread),"slippage":str(slip),"volume":str(volume),"fx_time":q["fx_time"]}}
def revalue(s,quotes,now=None):
    now=now or datetime.now(timezone.utc);s=copy.deepcopy(s)
    for k in s["positions"]:
        asset=k.split(":",1)[1];q=quotes[asset]
        if q["asset"]!=asset: raise ValueError("asset mismatch")
        mid,fx,_=quote(q,now)
        if stamp(q["time"])<stamp(s["marks"][k]["time"]): raise ValueError("out of order mark")
        s["marks"][k]={"eur":str(mid*fx),"time":q["time"]}
    eq=equity(s);s["peak"]=str(max(dec(s["peak"]),eq))
    if eq<=dec(s["peak"])*dec(".9"): s["suspended"]=True
    s["history"].append({"time":now.isoformat(),"equity_eur":str(eq)})
    return s
@contextmanager
def locked(path):
    with open(str(path)+".lock","a") as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        try: yield
        finally: fcntl.flock(f,fcntl.LOCK_UN)
def transact(path,order,q,*,authorized=False,observations=None,history=None,registry=None,returns=None):
    if not authorized: raise ValueError("manual authorization required")
    with locked(path):
        s=json.loads(Path(path).read_text())
        if s["suspended"] or s["mode"]!="paper_manual": raise ValueError("disabled")
        # Never execute an already-used client id, even with a new quote.
        if any(o["id"]==order["id"] for o in s["orders"]): raise ValueError("duplicate order")
        from data_quality import run_gate
        from global_risk import preflight
        event=run_gate(Path(path).with_name("quality_audit.json"),s,order["asset"],observations or [],history or [],registry or {})
        if event["decision"]!="PASS": raise ValueError("NO TRADE: quality gate")
        fill=model(order,event["selected"])
        if fill is None: return None
        if returns is None: raise ValueError("risk history required")
        preflight(s,fill,returns)
        if returns is None: raise ValueError("NO TRADE: risk history unavailable")
        preflight(s,fill,returns)
        s=apply(s,fill,authorized=True);save(path,s);return s
def mark_file(path,quotes):
    with locked(path):
        s=revalue(json.loads(Path(path).read_text()),quotes);save(path,s);return s
if __name__=="__main__":
    p=Path("portfolio_ledger.json")
    with locked(p):
        s=json.loads(p.read_text()) if p.exists() else initial()
        s["version"]="0.8.1"
        if s["mode"]!="paper_disabled" or not s["suspended"]: raise ValueError("validation must remain disabled")
        save(p,s);out=report(s);out["version"]="0.8.1";save("portfolio_report.json",out)
