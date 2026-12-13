"""Manual research probe. No automatic paid requests or executable quotes."""
import os,math
from datetime import datetime,timezone
import requests
from portfolio import save,stamp
from live_reliability import collect,compare
def parse_goldapi(d,now):
    if d.get("metal")!="XAU" or d.get("currency")!="USD":raise ValueError("instrument mismatch")
    price=float(d["price"])
    if not math.isfinite(price) or price<=0:raise ValueError("invalid price")
    t=datetime.fromtimestamp(float(d["timestamp"]),timezone.utc)
    return dict(status="ok",reference_price=price,reference_time=t.isoformat(),received=now.isoformat(),reference_age_seconds=(now-t).total_seconds(),executable=False)
def probe(key):
    if not key:return {"status":"not_configured"}
    try:
        r=requests.get("https://www.goldapi.io/api/XAU/USD",headers={"x-access-token":key,"Accept":"application/json"},timeout=(5,15),allow_redirects=False)
        if r.status_code!=200:return {"status":"http_error","http_status":r.status_code}
        return parse_goldapi(r.json(),datetime.now(timezone.utc))
    except (requests.RequestException,ValueError,KeyError,TypeError,OverflowError) as e:
        return {"status":"unavailable","error":type(e).__name__}
def main():
    a=collect("gold","https://api.gold-api.com/price/XAU")
    b=probe(os.getenv("GOLDAPI_IO_KEY"))
    c=compare(a,b,"reference_price")
    if c["status"]=="research_agreement" and abs((stamp(a["reference_time"])-stamp(b["reference_time"])).total_seconds())>60:
        c={"status":"reference_time_skew","executable":False}
    for x in (a,b):x.pop("reference_price",None)
    save("alternative_gold_report.json",dict(version="0.8.5.5",source_sha=os.getenv("GITHUB_SHA"),providers={"gold_api":a,"goldapi_io":b},comparison=c,authorized=False,decision="NO TRADE",limitations="Manual single request only; no quota enforcement across runs. Free plan entitlement, independence, licensing and executable FX unverified. Twelve Data and MetalpriceAPI documented only; no paid subscriptions."))
    if c["status"]!="research_agreement":raise SystemExit(1)
if __name__=="__main__":main()
