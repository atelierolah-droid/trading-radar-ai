import math,json,time
from datetime import datetime,timezone
import requests
from portfolio import save
from live_data import main as base
URLS={"kraken":"https://api.kraken.com/0/public/Ticker?pair=XBTUSD","coinbase":"https://api.exchange.coinbase.com/products/BTC-USD/ticker","gold":"https://api.gold-api.com/price/XAU","fx":"https://api.frankfurter.dev/v1/latest?base=EUR&symbols=USD"}
def quote(source,d):
    if source=="kraken":
        if d["error"]: raise ValueError("provider error")
        x=next(iter(d["result"].values()));b,a=float(x["b"][0]),float(x["a"][0])
    else: b,a=float(d["bid"]),float(d["ask"])
    if not all(math.isfinite(x) for x in (b,a)) or not 0<b<=a: raise ValueError("invalid spread")
    return {"bid":b,"ask":a,"mid":(a+b)/2,"spread_bps":10000*(a-b)/((a+b)/2)}
def compare(a,b):
    return abs(a["mid"]-b["mid"])/min(a["mid"],b["mid"])<=.005
def main():
    report={"version":"0.8.5.1","mode":"shadow","decision":"NO TRADE","authorized":False,"providers":{}}
    for source,url in URLS.items():
        t=time.monotonic()
        try:
            r=requests.get(url,timeout=15,allow_redirects=False);r.raise_for_status();d=r.json()
            if source in ("kraken","coinbase"): x=quote(source,d);x["provider_trade_time"]=d.get("time")
            elif source=="gold": x={"reference_price":float(d["price"]),"provider_time":d.get("updatedAt")}
            else: x={"reference_fx":float(d["rates"]["USD"]),"reference_date":d["date"]}
            x.update(status="ok",received=datetime.now(timezone.utc).isoformat(),latency_ms=round((time.monotonic()-t)*1000))
        except Exception as e: x={"status":"unavailable","error":type(e).__name__}
        report["providers"][source]=x;time.sleep(1.1)
    p=report["providers"];report["btc_agreement"]=all(p[k]["status"]=="ok" for k in ("kraken","coinbase")) and compare(p["kraken"],p["coinbase"])
    report["limitations"]="Venue-specific bid/ask snapshots; Kraken has no quote timestamp, Coinbase time is last trade. Reference FX is not executable. No independent gold or equity confirmation. No execution authorization."
    save("provider_extension_report.json",report)
    if not report["btc_agreement"]: raise SystemExit(1)
if __name__=="__main__":main()
