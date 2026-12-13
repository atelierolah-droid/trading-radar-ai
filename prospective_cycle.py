"""Experimental cycle. Inputs must be completed, timestamped market observations."""
import json
from pathlib import Path
from prospective import initial,verify,record,queue,fill,mark,expire,timestamp,FEE,COST
from prospective_signals import weekly_core,tactical_signals
from adaptive_multi import ASSETS
import math

def cycle(s, issued, daily, session_close, tactical_report, frames):
    verify(s)
    timestamp(issued)
    expire(s,issued)
    for book, signals in (("Core",weekly_core(s,daily,issued,session_close)),
                          ("Tactical",tactical_signals(tactical_report,frames,issued))):
        if s["books"][book]["halted"] or s["books"][book].get("daily_block"): continue
        for x in signals:
            if x["asset"] not in s["books"][book]["positions"]:
                queue(s,book,x["asset"],issued,x["distance"],x["signal"])
    record(s,dict(event="signal_cycle",time=issued))
    return s

def net_reference(s, bar_time, prices):
    verify(s)
    t=timestamp(bar_time)
    if set(prices)!=set(ASSETS) or any(not math.isfinite(p) or p<=0 for p in prices.values()):
        raise ValueError("invalid reference prices")
    if not s.get("reference"):
        if not s["journal"] or t<=timestamp(s["journal"][0].get("issued",s["journal"][0].get("time",bar_time))):
            return None
        s["reference"]={"cash":6000.,"qty":{a:400/p/(1+FEE)/(1+COST) for a,p in prices.items()}}
    b=s["reference"]
    if b.get("time") and t<=timestamp(b["time"]): return b["equity"]
    b["time"]=bar_time
    b["equity"]=b["cash"]+sum(b["qty"][a]*p*(1-FEE)*(1-COST) for a,p in prices.items())
    record(s,dict(event="reference_mark",time=bar_time,equity=b["equity"]))
    return b["equity"]

def load_state(path="prospective_state.json"):
    p=Path(path)
    s=json.loads(p.read_text()) if p.exists() else initial()
    verify(s)
    return s

def save_state(s,path="prospective_state.json"):
    verify(s)
    p=Path(path)
    tmp=p.with_suffix(".tmp")
    tmp.write_text(json.dumps(s,allow_nan=False,indent=2))
    tmp.replace(p)
