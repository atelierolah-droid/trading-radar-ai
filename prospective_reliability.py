"""Bounded recovery; never fabricate prices or reset portfolio."""
import time

def retry(call, attempts=3, pause=time.sleep):
    for i in range(attempts):
        try:
            return call()
        except Exception:
            if i+1==attempts: raise
            pause(2**i)

def health(quality, errors, expected):
    missing=sorted(set(expected)-set(quality))
    invalid=sorted(a for a,d in quality.items() if d["status"]=="invalid")
    stale=sorted(a for a,d in quality.items() if d["status"]=="stale_or_invalid")
    return {"version":"0.9.6","status":"degraded" if missing or invalid or errors else "waiting_for_market" if stale else "healthy","missing":missing,"invalid":invalid,"stale":stale,"errors":errors}
