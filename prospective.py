"""Experimental paper ledger only; no broker or production ledger."""
from datetime import datetime, timezone
from shadow import digest
import math

FEE=.001
COST=.001
CAP=.25
RISK=.005

def initial():
    return {"version":"0.9.1","authorized":False,"decision":"NO TRADE",
            "books":{k:{"cash":v,"initial":v,"peak":v,"positions":{},"halted":False}
                     for k,v in (("Core",8000.),("Tactical",2000.))},
            "orders":[],"journal":[]}

def verify(s):
    if s["authorized"] or s["decision"]!="NO TRADE":
        raise ValueError("authorization invariant")
    prev=""
    for e in s["journal"]:
        if e["previous"]!=prev or digest({k:v for k,v in e.items() if k!="hash"})!=e["hash"]:
            raise ValueError("journal integrity")
        prev=e["hash"]
    if s["journal"] and s["journal"][-1]["state_hash"]!=digest({k:v for k,v in s.items() if k!="journal"}):
        raise ValueError("state integrity")

def record(s, event):
    e=dict(event,previous=s["journal"][-1]["hash"] if s["journal"] else "",
           state_hash=digest({k:v for k,v in s.items() if k!="journal"}))
    e["hash"]=digest(e)
    s["journal"].append(e)

def timestamp(t):
    x=datetime.fromisoformat(t)
    if x.tzinfo is None: raise ValueError("timezone required")
    return x.astimezone(timezone.utc)

def queue(s, book, asset, issued, distance, signal):
    verify(s)
    timestamp(issued)
    if signal!="BUY" or not math.isfinite(distance) or distance<=0: return
    if book not in s["books"]: raise ValueError("unknown book")
    key=digest([book,asset,issued,signal])
    if any(o["id"]==key or (o["book"]==book and o["asset"]==asset and o["status"]=="pending") for o in s["orders"]): return
    s["orders"].append(dict(id=key,book=book,asset=asset,issued=issued,distance=distance,status="pending"))
    record(s,dict(event="queued",id=key,issued=issued,book=book,asset=asset))

def fill(s, order_id, bar_time, price, marks):
    verify(s)
    o=next(x for x in s["orders"] if x["id"]==order_id)
    if o["status"]!="pending": return False
    if timestamp(bar_time)<=timestamp(o["issued"]) or (timestamp(bar_time)-timestamp(o["issued"])).total_seconds()>24*3600: return False
    if s["books"][o["book"]].get("last_mark") and timestamp(bar_time)<=timestamp(s["books"][o["book"]]["last_mark"]): return False
    if not math.isfinite(price) or price<=0: raise ValueError("invalid price")
    b=s["books"][o["book"]]
    if s.get("global_mark",{}).get("halted") or s.get("global_block",False): return False
    if b["halted"] or b.get("daily_block") or o["asset"] in b["positions"]: return False
    # Treat all assets as correlated until a validated correlation model is connected.
    values=[v["qty"]*marks[a] for a,v in b["positions"].items()]
    if any(not math.isfinite(v) or v<=0 for v in values): raise ValueError("invalid marks")
    exposure=sum(values); equity=b["cash"]+exposure
    if equity<=.9*b["peak"] or (o["book"]=="Tactical" and (equity<=b["peak"]-200 or len(b["positions"])>=3)): return False
    if not 0<o["distance"]<price: return False
    friction=FEE+COST+FEE*COST
    n=min((.2*equity-exposure)/(1+.2*friction),.1*equity/(1+.1*friction),
          b["cash"]/(1+friction),min(b["initial"],equity)*RISK/(o["distance"]/price+2*friction))
    if n<25: return False
    qty=n/price
    b["cash"]-=n*(1+friction)
    b["positions"][o["asset"]]=dict(qty=qty,entry=price,stop=price-o["distance"],cost=n*(1+friction),entry_time=bar_time)
    o.update(status="filled",bar_time=bar_time,price=price,qty=qty)
    record(s,dict(event="paper_fill",id=order_id,bar_time=bar_time))
    return True

def mark(s, book, bar_time, marks, distances):
    verify(s)
    t=timestamp(bar_time)
    b=s["books"][book]
    if b.get("last_mark") and t<=timestamp(b["last_mark"]): return False
    entries={}
    for a,v in b["positions"].items():
        if a not in marks or not math.isfinite(marks[a]) or marks[a]<=0:
            raise ValueError("missing or invalid mark")
        entry=next(o for o in reversed(s["orders"]) if o["book"]==book and o["asset"]==a and o["status"]=="filled")
        if t<=timestamp(entry["bar_time"]): raise ValueError("mark precedes entry")
        entries[a]=entry
    def net():
        return b["cash"]+sum(v["qty"]*marks[a]*(1-COST)*(1-FEE) for a,v in b["positions"].items())
    eq=net()
    prior=b.get("last_equity",b["initial"])
    b["peak"]=max(b["peak"],eq)
    b["halted"]=b["halted"] or eq<=.9*b["peak"] or (book=="Tactical" and eq<=b["peak"]-200)
    day=t.date().isoformat()
    if b.get("risk_day")!=day:
        b["risk_day"]=day
        b["day_start_equity"]=prior
        b["daily_block"]=False
    daily=b.get("daily_block",False) or eq<=.98*b["day_start_equity"] or (book=="Tactical" and eq<=b["day_start_equity"]-40)
    b["daily_block"]=daily
    exits=[]
    g=s.get("global_mark",{})
    global_exit=g.get("halted",False) and (not g.get("halt_time") or t>timestamp(g["halt_time"]))
    for a,v in list(b["positions"].items()):
        entry=entries[a]
        p=marks[a]
        timeout=book=="Tactical" and (t-timestamp(entry["bar_time"])).total_seconds()>=72*3600
        target=book=="Tactical" and p>=v["entry"]+2*entry["distance"]
        if target and not (global_exit or b["halted"] or daily or timeout): p=v["entry"]+2*entry["distance"]
        if global_exit or b["halted"] or daily or p<=v["stop"] or timeout or target:
            proceeds=v["qty"]*p*(1-COST)*(1-FEE)
            b["cash"]+=proceeds
            exits.append(dict(asset=a,price=p,pnl=proceeds-v["cost"],reason="global_risk" if global_exit else "risk" if b["halted"] or daily else "timeout" if timeout else "target" if target else "stop"))
            del b["positions"][a]
        elif a in distances and math.isfinite(distances[a]) and distances[a]>0:
            v["stop"]=max(v["stop"],p-distances[a])
    b["last_mark"]=bar_time
    b["last_equity"]=net()
    record(s,dict(event="mark",book=book,time=bar_time,equity=b["last_equity"],exits=exits))
    return True

def equity(book, marks):
    return book["cash"]+sum(v["qty"]*marks[a]*(1-COST)*(1-FEE) for a,v in book["positions"].items())

def close(s, book, asset, bar_time, price, reason):
    verify(s)
    t=timestamp(bar_time)
    b=s["books"][book]
    v=b["positions"].get(asset)
    if not v: return False
    entry=next(o for o in reversed(s["orders"]) if o["book"]==book and o["asset"]==asset and o["status"]=="filled")
    if t<=timestamp(entry["bar_time"]): return False
    if b.get("last_mark") and t<timestamp(b["last_mark"]): return False
    if not math.isfinite(price) or price<=0: raise ValueError("invalid exit")
    proceeds=v["qty"]*price*(1-COST)*(1-FEE)
    b["cash"]+=proceeds
    del b["positions"][asset]
    record(s,dict(event="paper_exit",book=book,asset=asset,bar_time=bar_time,price=price,
                  pnl_eur=proceeds-v["cost"],reason=reason))
    return True

def expire(s, now, max_hours=24):
    verify(s)
    t=timestamp(now)
    for o in s["orders"]:
        if o["status"]=="pending" and (t-timestamp(o["issued"])).total_seconds()>max_hours*3600:
            o["status"]="expired"
            record(s,dict(event="expired",id=o["id"],time=now))
