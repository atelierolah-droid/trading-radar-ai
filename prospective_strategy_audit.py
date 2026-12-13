"""Independent chronology audit of experimental strategy execution."""
from prospective import verify,timestamp

def strategy_audit(s):
    verify(s)
    orders={o["id"]:o for o in s["orders"]}
    queued={}
    filled=set()
    for e in s["journal"]:
        if e["event"]=="queued":
            if e["id"] in queued: raise ValueError("duplicate queue")
            queued[e["id"]]=e
        elif e["event"]=="paper_fill":
            k=e["id"]
            if k not in queued or k in filled: raise ValueError("invalid fill sequence")
            o=orders[k]
            if timestamp(e["bar_time"])<=timestamp(queued[k]["issued"]): raise ValueError("look-ahead fill")
            if e["bar_time"]!=o["bar_time"] or o["status"]!="filled": raise ValueError("fill mismatch")
            if (timestamp(e["bar_time"])-timestamp(o["issued"])).total_seconds()>86400: raise ValueError("expired fill")
            filled.add(k)
    if filled!={o["id"] for o in orders.values() if o["status"]=="filled"}: raise ValueError("missing fill journal")
    return {"version":"0.9.5","chronology":"pass","audited_fills":len(filled),"status":"observed_fills" if filled else "awaiting_fills","scope":"Order chronology only; not proof of signal validity or profitability"}
