"""Bounded recovery; never fabricate prices or reset portfolio."""
import time

def retry(call, attempts=3, pause=time.sleep):
    for i in range(attempts):
        try:
            return call()
        except Exception:
            if i+1==attempts: raise
            pause(2**i)

def health(quality, errors, expected, now=None):
    missing=sorted(set(expected)-set(quality))
    invalid=sorted(a for a,d in quality.items() if d["status"]=="invalid" or d.get("latest_valid") is False)
    stale=sorted(a for a,d in quality.items() if d["status"]=="stale_or_invalid")
    # Classify stale observations separately from the unchanged trading gate.
    session={}
    if now is not None:
        import pandas as pd
        import exchange_calendars as xc
        t=pd.Timestamp(now)
        cal=xc.get_calendar("XNYS")
        for a in stale:
            if a in invalid:
                session[a]="invalid_latest_bar"
            elif a=="BTC-USD":
                session[a]="continuous_market_stale"
            else:
                # Provider has up to 60 minutes from session open to deliver a completed bar.
                recent=cal.schedule.loc[(t-pd.Timedelta(days=7)).date().isoformat():t.date().isoformat()]
                active=any(o+pd.Timedelta(minutes=60)<=t<c for o,c in zip(recent["open"],recent["close"]))
                session[a]="open_market_stale" if active else "closed_or_opening_grace"
    return {"session_diagnostics":session,"version":"0.9.6","status":"degraded" if missing or invalid or errors or (now is None and stale) or any(v.endswith("market_stale") for v in session.values()) else "waiting_for_market" if stale else "healthy","missing":missing,"invalid":invalid,"stale":stale,"errors":errors}
