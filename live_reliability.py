"""Research snapshots only; never manufacture executable quote timestamps or FX."""
import json,math,time,os
from datetime import datetime,timezone
from pathlib import Path
import requests
from portfolio import save,stamp
from data_quality import assess
from live_extension import quote,URLS
SOURCES={**URLS,"gold_secondary":"https://api.goldprice.org/dbXRates/USD"}
def positive(v):
    v=float(v)
    if not math.isfinite(v) or v<=0: raise ValueError("invalid value")
    return v
def freshness(value,now):
    if not value:return None
    age=(now-stamp(value)).total_seconds()
    return age
def collect(source,url):
    started=time.monotonic()
    for attempt in range(3):
        try:
            r=requests.get(url,timeout=15,allow_redirects=False)
            if r.status_code==429 or r.status_code>=500:
                if attempt<2:
                    time.sleep(2**attempt);continue
            r.raise_for_status()
            d=r.json();now=datetime.now(timezone.utc)
            x={"status":"ok","received":now.isoformat(),"latency_ms":round((time.monotonic()-started)*1000),"quote_time":None}
            if source in ("kraken","coinbase"):
                x.update(quote(source,d));x["trade_time"]=d.get("time")
            elif source=="gold":
                x.update(reference_price=positive(d["price"]),reference_time=d.get("updatedAt"))
            elif source=="gold_secondary":
                # Provider schema and provenance must be verified before use.
                row=next(v for v in d["items"] if v["curr"]=="USD")
                x.update(reference_price=positive(row["xauPrice"]),reference_time=datetime.fromtimestamp(positive(d["ts"])/1000,timezone.utc).isoformat())
            else:
                x.update(reference_fx=positive(d["rates"]["USD"]),reference_date=d["date"])
            x["reference_age_seconds"]=freshness(x.get("reference_time"),now)
            x["quote_age_seconds"]=None
            return x
        except (requests.RequestException,ValueError,KeyError,TypeError,IndexError,StopIteration,OverflowError) as e:
            if isinstance(e,requests.ConnectionError) and attempt<2:
                time.sleep(2**attempt);continue
            return {"status":"unavailable","error":type(e).__name__,"latency_ms":round((time.monotonic()-started)*1000)}
def compare(a,b,key):
    if any(x.get("status")!="ok" or key not in x for x in (a,b)):return {"status":"unavailable"}
    if key=="reference_price" and any(x.get("reference_age_seconds") is None or not 0<=x["reference_age_seconds"]<=900 for x in (a,b)):return {"status":"stale_or_unknown_reference","executable":False}
    delta=abs(a[key]-b[key])/min(a[key],b[key])
    skew=abs((stamp(a["received"])-stamp(b["received"])).total_seconds())
    return {"status":"research_agreement" if delta<=.005 and skew<=60 else "research_disagreement","relative_difference":delta,"receipt_skew_seconds":skew,"executable":False}
def archive(path,row):
    path=Path(path)
    rows=json.loads(path.read_text()) if path.exists() else []
    rows=[x for x in rows if x["run_id"]!=row["run_id"]]+[row]
    rows=rows[-2880:]
    save(path,rows)
    return rows
def main():
    p={}
    for source,url in SOURCES.items():
        p[source]=collect(source,url);time.sleep(1.1)
    now=datetime.now(timezone.utc)
    # No adapter currently has independently verified quote timestamps, executable
    # FX and 15-minute liquidity. Do not pass incomplete observations as valid.
    gates={a:assess(a,[],[],{}, {},now) for a in ("BTC-USD","GLD")}
    comparisons={"btc":compare(p["kraken"],p["coinbase"],"mid"),"gold":compare(p["gold"],p["gold_secondary"],"reference_price")}
    row={"version":"0.8.5.3","run_id":os.getenv("GITHUB_RUN_ID",now.isoformat())+":"+os.getenv("GITHUB_RUN_ATTEMPT","1"),"source_sha":os.getenv("GITHUB_SHA"),"time":now.isoformat(),"providers":p,"comparisons":comparisons,"quality":gates,"authorized":False,"decision":"NO TRADE"}
    # Persist health metadata only, not raw market prices pending redistribution review.
    health={k:{a:v for a,v in x.items() if a not in ("bid","ask","mid","reference_price","reference_fx")} for k,x in p.items()}
    rows=archive("reliability_history.json",{"run_id":row["run_id"],"time":row["time"],"providers":health})
    row["health"]={k:{"samples":len(rows),"available":sum(x["providers"].get(k,{}).get("status")=="ok" for x in rows)} for k in SOURCES}
    row["limitations"]="Receipt skew is not quote-time skew. Gold secondary is experimental and feed independence unverified. FX reference only. No executable observations, no ledger mutation. Rolling 2880 samples; scheduled cadence best effort."
    save("reliability_report.json",row)
    if any(v["status"]!="research_agreement" for v in comparisons.values()):raise SystemExit(1)
if __name__=="__main__":main()
