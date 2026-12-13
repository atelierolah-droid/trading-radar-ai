"""Market quality gate; no changes to risk limits."""
import math
import pandas as pd
from prospective import timestamp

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
            valid=completed[cols].apply(lambda col: col.map(lambda v: math.isfinite(float(v)) and float(v)>0)).all(axis=1)
            valid &= (completed.High>=completed[["Open","Close","Low"]].max(axis=1)) & (completed.Low<=completed[["Open","Close","High"]].min(axis=1))
            clean[asset]=completed.loc[valid]
            latest=completed.index[-1] if len(completed) else None
            fresh=latest is not None and end-latest<=pd.Timedelta(minutes=60) and bool(valid.iloc[-1])
            diagnostics[asset]={"status":"fresh" if fresh else "stale_or_invalid","completed":len(completed),"invalid":int((~valid).sum()),"latest":latest.isoformat() if latest is not None else None}
        except (ValueError,TypeError,KeyError,AttributeError) as e:
            diagnostics[asset]={"status":"invalid","reason":str(e)}
    return clean,diagnostics
