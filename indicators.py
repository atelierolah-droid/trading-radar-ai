import json
from pathlib import Path
import pandas as pd
import datetime as dt

def analyze(data):
    rows=data.get("decade",[])
    if data.get("status",{}).get("decade")!="ok":
        return {"status":"unavailable","reason":"Historical source unavailable"}
    df=pd.DataFrame(rows)
    if df.empty: return {"status":"unavailable"}
    df["time"]=pd.to_datetime(df["time"],utc=True)
    df=df.sort_values("time").drop_duplicates("time")
    df=df[df.time.dt.date < dt.datetime.now(dt.timezone.utc).date()]
    s=df.close.astype(float)
    if len(s)<200: return {"status":"insufficient_history"}
    ema=lambda n:s.ewm(span=n,adjust=False,min_periods=n).mean()
    delta=s.diff()
    gain=delta.clip(lower=0).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    loss=(-delta.clip(upper=0)).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    rsi=100-100/(1+gain/loss)
    rsi=rsi.mask((gain==0)&(loss==0),50)
    macd=ema(12)-ema(26)
    signal=macd.ewm(span=9,adjust=False,min_periods=9).mean()
    mid=s.rolling(20).mean()
    sd=s.rolling(20).std(ddof=0)
    vals={"close":s,"ema20":ema(20),"ema50":ema(50),"ema200":ema(200),"rsi14":rsi,"macd":macd,"macd_signal":signal,"macd_histogram":macd-signal,"bollinger_upper":mid+2*sd,"bollinger_middle":mid,"bollinger_lower":mid-2*sd}
    out={k:round(float(v.iloc[-1]),4) if pd.notna(v.iloc[-1]) else None for k,v in vals.items()}
    return {"status":"ok","instrument":"GC=F","interval":"1d","as_of":df.time.iloc[-1].isoformat(),"observations":len(s),"values":out,"atr14":None,"atr_note":"Requires high and low prices","trend":"bullish" if out["ema50"]>out["ema200"] else "bearish" if out["ema50"]<out["ema200"] else "neutral"}

if __name__=="__main__":
    p=Path("dashboard.json")
    data=json.loads(p.read_text())
    data["technical"]=analyze(data)
    p.write_text(json.dumps(data,indent=2,allow_nan=False))
