import json,time,math,os
from datetime import datetime,timezone
from pathlib import Path
import requests
from portfolio import save
from data_quality import assess
from execution import locked

URLS={"kraken":"https://api.kraken.com/0/public/OHLC?pair=XBTUSD&interval=15","coinbase":"https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=900"}
def fetch(source):
    start=time.monotonic()
    for attempt in range(3):
        try:
            r=requests.get(URLS[source],timeout=15,headers={"User-Agent":"TradingRadarResearch/0.8.5"},allow_redirects=False)
            if r.status_code==429 or r.status_code>=500:
                time.sleep(2**attempt);continue
            if r.status_code!=200: raise ValueError("HTTP "+str(r.status_code))
            return r.json(),round((time.monotonic()-start)*1000)
        except requests.RequestException:
            if attempt==2: raise ValueError("transport failure") from None
            time.sleep(2**attempt)
    raise ValueError("retry exhausted")
def normalize(source,data,now):
    if source=="kraken":
        if data["error"]: raise ValueError("provider error")
        rows=next(v for k,v in data["result"].items() if k!="last")
        rows=[(r[0],r[1],r[2],r[3],r[4],r[6]) for r in rows]
    else:
        rows=[(r[0],r[3],r[2],r[1],r[4],r[5]) for r in data]
    out={}
    for t,o,h,l,c,v in rows:
        t=int(t);o,h,l,c,v=map(float,(o,h,l,c,v))
        if t%900 or not all(math.isfinite(x) for x in (o,h,l,c,v)) or not 0<l<=min(o,c)<=max(o,c)<=h or v<0: raise ValueError("invalid bar")
        if t+900<=now.timestamp(): out[t]=(o,h,l,c,v)
    return out
def compare(a,b,now):
    common=sorted(set(a)&set(b))
    if not common: return "no common completed bar"
    t=common[-1]
    if now.timestamp()-t-900>900: return "stale bars"
    if abs(a[t][3]-b[t][3])/min(a[t][3],b[t][3])>.005: return "venue divergence"
    return "research agreement only"
def main():
    now=datetime.now(timezone.utc);health={};bars={}
    for source in URLS:
        try:
            data,ms=fetch(source);bars[source]=normalize(source,data,now)
            if not bars[source]: raise ValueError("empty")
            health[source]={"status":"ok","latency_ms":ms,"completed_bars":len(bars[source]),"age_seconds":round(now.timestamp()-max(bars[source])-900)}
        except Exception as e:
            health[source]={"status":"unavailable","error":type(e).__name__}
        time.sleep(1.1)
    comparison=compare(bars["kraken"],bars["coinbase"],now) if len(bars)==2 else "independent confirmation unavailable"
    # Venue-specific closes are not executable mids; FX and venue-specific liquidity are not confirmed.
    gate=assess("BTC-USD",[],[],{}, {},now)
    report={"version":"0.8.5","time":now.isoformat(),"providers":health,"comparison":comparison,"decision":"NO TRADE","mode":"shadow","quality_gate":gate["reason"],"authorized":False}
    # Public repository: persist diagnostics only, not licensed raw market data.
    p=Path("provider_health_history.json")
    with locked(p):
        history=json.loads(p.read_text()) if p.exists() else []
        history.append(report);save(p,history[-1000:]);save("provider_report.json",report)
    if any(v["status"]!="ok" for v in health.values()) or comparison!="research agreement only": raise SystemExit(1)
if __name__=="__main__": main()
