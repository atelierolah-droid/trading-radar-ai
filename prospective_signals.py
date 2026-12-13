"""Paper signal adapters; never submit broker orders."""
import math
import pandas as pd
from adaptive_multi import ASSETS
from prospective import queue, timestamp
from low_turnover import prepare
import tactical

def weekly_core(s, data, issued, session_close):
    now=timestamp(issued)
    close=timestamp(session_close)
    if close>=now or (now-close).total_seconds()>96*3600:
        return []
    if not data.index.is_unique or not data.index.is_monotonic_increasing: return []
    if len(data)<250 or pd.Timestamp(data.index[-1]).date()!=close.date():
        return []
    # Append a synthetic index row only to obtain the existing shifted features.
    # No synthetic price is used for an execution.
    next_date=pd.Timestamp(data.index[-1])+pd.Timedelta(days=1)
    extended=pd.concat([data,data.iloc[[-1]].set_axis([next_date])])
    _,_,_,c,atr,_,_,_,_,_=prepare(extended)
    week=now.isocalendar()[:2]
    for e in s["journal"]:
        if e.get("event")=="queued" and e.get("book")=="Core" and timestamp(e["issued"]).isocalendar()[:2]==week:
            return []
    # Reference strategy: equal slices, with existing conservative ledger caps.
    signals=[]
    for j,a in enumerate(ASSETS):
        distance=float(4*atr[-1,j])
        if math.isfinite(distance) and 0<distance<float(c[-2,j]):
            signals.append(dict(asset=a,distance=distance,signal="BUY"))
    return signals

def tactical_signals(report, frames, issued):
    now=pd.Timestamp(timestamp(issued))
    rule=report.get("selected","NO TRADE")
    if report.get("status")!="ok" or rule not in tactical.RULES[:-1]:
        return []
    if set(frames)!=set(tactical.ASSETS): return []
    end=pd.Timestamp(report["end"])
    if end.tzinfo is None or end>now or now-end>pd.Timedelta(days=4): return []
    signals=[]
    for a,f in frames.items():
        if f.empty or not f.index.is_unique or not f.index.is_monotonic_increasing: continue
        t=f.index[-1]+pd.Timedelta(minutes=15)
        if not pd.Timedelta(minutes=15)<=now-t<=pd.Timedelta(minutes=60): continue
        if end>t: continue  # selection must predate or coincide with signal observation
        r=f.iloc[-1]
        if r[rule]!=1 or not math.isfinite(r.strength) or not math.isfinite(r.fx) or r.fx<=0: continue
        distance=float(2*r.atr/r.fx)
        if math.isfinite(distance) and 0<distance<float(r.Close/r.fx):
            signals.append(dict(asset=a,distance=distance,signal="BUY",strength=float(r.strength)))
    return sorted(signals,key=lambda x:x["strength"],reverse=True)
