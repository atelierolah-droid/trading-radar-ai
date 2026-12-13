import os,json,math,time
from datetime import datetime,timezone
from concurrent.futures import ThreadPoolExecutor
import requests
from portfolio import save,stamp
from live_reliability import collect,compare
SOURCES={"gold_api":("https://api.gold-api.com/price/XAU","spot_reference"),"goldprice":("https://api.goldprice.org/dbXRates/USD","spot_reference"),"yahoo_spot":("https://query1.finance.yahoo.com/v8/finance/chart/XAUUSD=X?interval=1m&range=1d","spot_unverified"),"yahoo_futures":("https://query1.finance.yahoo.com/v8/finance/chart/GC=F?interval=1m&range=1d","futures"),"yahoo_etf":("https://query1.finance.yahoo.com/v8/finance/chart/GLD?interval=1m&range=1d","etf")}
def parse_yahoo(d,symbol):
    m=d["chart"]["result"][0]["meta"]
    if m["symbol"]!=symbol or m["currency"]!="USD":raise ValueError("instrument mismatch")
    price=float(m["regularMarketPrice"])
    if not math.isfinite(price) or price<=0:raise ValueError("invalid price")
    return price,datetime.fromtimestamp(m["regularMarketTime"],timezone.utc).isoformat()
def probe(name):
    url,kind=SOURCES[name];start=time.monotonic()
    try:
        if name in ("gold_api","goldprice"):
            x=collect("gold" if name=="gold_api" else "gold_secondary",url)
        else:
            r=requests.get(url,timeout=(5,12),allow_redirects=False,headers={"User-Agent":"TradingRadarResearch/0.8.5.4"})
            r.raise_for_status()
            price,t=parse_yahoo(r.json(),{"yahoo_spot":"XAUUSD=X","yahoo_futures":"GC=F","yahoo_etf":"GLD"}[name])
            now=datetime.now(timezone.utc)
            x={"status":"ok","reference_price":price,"reference_time":t,"received":now.isoformat(),"reference_age_seconds":(now-stamp(t)).total_seconds()}
    except (requests.RequestException,ValueError,KeyError,TypeError,IndexError,OverflowError) as e:
        x={"status":"unavailable","error":type(e).__name__}
    x.update(instrument_class=kind,latency_ms=round((time.monotonic()-start)*1000),executable=False)
    return x
def evaluate(p):
    # Unverified spot symbols and proxy instruments cannot satisfy the gate.
    return compare(p["gold_api"],p["goldprice"],"reference_price")
def main():
    with ThreadPoolExecutor(max_workers=3) as pool:p=dict(zip(SOURCES,pool.map(probe,SOURCES)))
    result=evaluate(p)
    # Store only health metadata in the report pending redistribution review.
    for x in p.values():x.pop("reference_price",None)
    save("gold_probe_report.json",{"version":"0.8.5.4","run_id":os.getenv("GITHUB_RUN_ID"),"source_sha":os.getenv("GITHUB_SHA"),"providers":p,"comparison":result,"authorized":False,"decision":"NO TRADE","limitations":"No executable bid/ask or FX; independence and licensing unverified. Futures and ETF are diagnostic only. Yahoo spot symbol unverified."})
    if result["status"]!="research_agreement":raise SystemExit(1)
if __name__=="__main__":main()
