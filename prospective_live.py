"""Market quality gate; no changes to risk limits."""
import math
import pandas as pd
from prospective import timestamp

def fresh_conversion(row, opening, end):
    # Legacy direct quotes have no carry. Prepared market frames always track lag.
    lag=float(row.get("fx_lag_seconds",0.))
    return math.isfinite(lag) and lag>=0 and 0<=(end-opening).total_seconds()+lag<=3600

def validate_frames(frames, now):
    end=pd.Timestamp(timestamp(now))
    clean={}
    diagnostics={}
    for asset,f in frames.items():
        try:
            if not isinstance(f.index,pd.DatetimeIndex) or f.index.tz is None or not f.index.is_unique or not f.index.is_monotonic_increasing:
                raise ValueError("invalid timestamps")
            cols=["Open","High","Low","Close","fx"]
            completed=f.loc[f.index+pd.Timedelta(minutes=30)<=end]
            finite=completed[cols].apply(lambda col: col.map(lambda v: math.isfinite(float(v)) and float(v)>0))
            ohlc=finite[cols[:4]].all(axis=1)
            geometry= (completed.High>=completed[["Open","Close","Low"]].max(axis=1)) & (completed.Low<=completed[["Open","Close","High"]].min(axis=1))
            valid=ohlc & geometry & finite["fx"]
            bad_fx=completed.index[~finite["fx"]]
            clean[asset]=completed.loc[valid]
            latest=completed.index[-1] if len(completed) else None
            fx_fresh=latest is not None and bool(finite["fx"].iloc[-1]) and fresh_conversion(completed.iloc[-1],latest,end)
            fresh=fx_fresh and latest is not None and end-latest<=pd.Timedelta(minutes=60) and bool(valid.iloc[-1])
            diagnostics[asset]={"latest_fx_fresh":fx_fresh,"status":"fresh" if fresh else "stale_or_invalid","latest_valid":bool(valid.iloc[-1]) if len(valid) else None,"completed":len(completed),"invalid":int((~valid).sum()),"recovered_fx":int(completed["fx_recovered"].sum()) if "fx_recovered" in completed else 0,"invalid_fx":int((~finite["fx"]).sum()),"fx_missing_first":bad_fx[0].isoformat() if len(bad_fx) else None,"fx_missing_last":bad_fx[-1].isoformat() if len(bad_fx) else None,"invalid_ohlc":int((~ohlc | ~geometry).sum()),"latest":latest.isoformat() if latest is not None else None}
        except (ValueError,TypeError,KeyError,AttributeError) as e:
            diagnostics[asset]={"status":"invalid","reason":str(e)}
    return clean,diagnostics
