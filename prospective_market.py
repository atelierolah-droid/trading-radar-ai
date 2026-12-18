"""Completed intraday observations only. No broker integration."""
import pandas as pd
import math
from prospective import verify,fill,mark,expire,timestamp

def trailing_distances(s, book):
    # Reuse the validated entry risk distance in EUR; never widen a stop.
    # mark evaluates the existing stop first and ratchets only at bar close.
    return {a: next(o["distance"] for o in reversed(s["orders"])
                    if o["book"]==book and o["asset"]==a and o["status"]=="filled")
            for a in s["books"][book]["positions"]}

def execute(s, frames, now, quality=None):
    verify(s)
    end=pd.Timestamp(timestamp(now))
    # Only synchronized, completed bars; missing data freezes the affected book.
    for book,b in s["books"].items():
        pending=[o for o in s["orders"] if o["book"]==book and o["status"]=="pending"]
        assets=set(b["positions"]) or {o["asset"] for o in pending}
        if not assets or not assets.issubset(frames): continue
        common=None
        for a in assets:
            f=frames[a]
            idx=f.index[(f.index+pd.Timedelta(minutes=30)<=end)]
            common=idx if common is None else common.intersection(idx)
        if common is None or common.empty: continue
        # Replay completed intermediate bars for existing positions only.
        # New entries remain restricted to the newest fresh observation.
        newest=common.max()
        for t in common.sort_values():
            opened=t.isoformat()
            closed=(t+pd.Timedelta(minutes=15)).isoformat()
            if b.get("last_mark") and timestamp(closed)<=timestamp(b["last_mark"]): continue
            if not b["positions"] and (t!=newest or end-t>pd.Timedelta(minutes=60)): continue
            rows={a:frames[a].loc[t] for a in assets}
            if any(not all(math.isfinite(float(r[k])) and float(r[k])>0 for k in ("Open","Close","Low","High","fx")) for r in rows.values()): continue
            opens={a:float(r.Open/r.fx) for a,r in rows.items()}
            closes={a:float(r.Close/r.fx) for a,r in rows.items()}
            # Existing positions are evaluated first; use adverse observed low for stop breaches.
            adverse={a:min(opens[a],float(rows[a].Low/rows[a].fx)) if float(rows[a].Low/rows[a].fx)<=v["stop"] else closes[a] for a,v in b["positions"].items()}
            if b["positions"]:
                mark(s,book,closed,adverse,trailing_distances(s,book))
                # No new entries on a bar already used for risk evaluation.
                continue
            for o in pending:
                if o["asset"] not in opens: continue
                if quality is not None and (quality.get(o["asset"],{}).get("status")!="fresh" or quality[o["asset"]].get("latest")!=opened): continue
                fill(s,o["id"],opened,opens[o["asset"]],opens)
            if b["positions"]:
                adverse={a:min(opens[a],float(rows[a].Low/rows[a].fx)) if float(rows[a].Low/rows[a].fx)<=v["stop"] else closes[a] for a,v in b["positions"].items()}
                mark(s,book,closed,adverse,trailing_distances(s,book))
    expire(s,now)
    return s
