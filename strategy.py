import json
from pathlib import Path
from datetime import datetime, timezone

def decide(data):
    t=data.get("technical",{})
    out={"mode":"shadow_only","execution_enabled":False,"signal":"HOLD","score":None,"reasons":[],"instrument":"GC=F","as_of":t.get("as_of")}
    if t.get("status")!="ok" or data.get("status",{}).get("decade")!="ok":
        out["reasons"]=["Technical data unavailable"]
        return out
    try:
        age=(datetime.now(timezone.utc)-datetime.fromisoformat(t["as_of"])).total_seconds()/3600
        if not 0<=age<=96: raise ValueError()
        v=t["values"]
        rules=[("EMA50 vs EMA200",1 if v["ema50"]>v["ema200"] else -1 if v["ema50"]<v["ema200"] else 0),("Close vs EMA20",1 if v["close"]>v["ema20"] else -1 if v["close"]<v["ema20"] else 0),("MACD histogram",1 if v["macd_histogram"]>0 else -1 if v["macd_histogram"]<0 else 0),("RSI momentum",1 if 50<v["rsi14"]<70 else -1 if 30<v["rsi14"]<50 else 0)]
        score=sum(x[1] for x in rules)
        out.update(score=score,signal="BUY" if score>=3 else "SELL" if score<=-3 else "HOLD",reasons=[{"rule":k,"vote":v} for k,v in rules])
    except (ValueError,TypeError,KeyError):
        out["reasons"]=["Invalid or stale indicators"]
    return out

if __name__=="__main__":
    p=Path("dashboard.json")
    data=json.loads(p.read_text())
    data["decision"]=decide(data)
    p.write_text(json.dumps(data,indent=2,allow_nan=False))
