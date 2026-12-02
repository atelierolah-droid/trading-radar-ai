import os, json, time, datetime as dt, lzma
import requests
import yfinance as yf

report = {"version":"0.1","utc":dt.datetime.now(dt.timezone.utc).isoformat(),"sources":{}}
def probe(name, fn):
    start=time.monotonic()
    try:
        report["sources"][name]={"status":"ok",**fn()}
    except Exception as e:
        report["sources"][name]={"status":"failed","error_type":type(e).__name__}
    report["sources"][name]["seconds"]=round(time.monotonic()-start,3)
    print(name,report["sources"][name]["status"],flush=True)

def get(url, **kwargs):
    r=requests.get(url,timeout=25,**kwargs)
    r.raise_for_status()
    return r

def yahoo(symbol,period,interval):
    df=yf.Ticker(symbol).history(period=period,interval=interval,timeout=20)
    if df.empty: raise ValueError("empty")
    return {"symbol":symbol,"interval":interval,"rows":len(df),"first":str(df.index[0]),"last":str(df.index[-1]),"missing_close":int(df.Close.isna().sum())}

def gold():
    d=get("https://api.gold-api.com/price/XAU").json()
    assert float(d["price"])>0
    return {"symbol":"XAU","timestamp":d.get("updatedAt"),"valid_price":True}

def fred(series):
    rows=get("https://fred.stlouisfed.org/graph/fredgraph.csv",params={"id":series}).text.strip().splitlines()
    assert len(rows)>1 and series in rows[0]
    valid=[r for r in rows[1:] if r.split(",")[-1] not in ("",".")]
    return {"series":series,"rows":len(rows)-1,"valid_rows":len(valid),"last_valid_date":valid[-1].split(",")[0] if valid else None}

def twelve(interval):
    key=os.getenv("TWELVE_DATA_API_KEY")
    if not key: return {"status":"needs_key"}
    d=get("https://api.twelvedata.com/time_series",params={"symbol":"XAU/USD","interval":interval,"outputsize":100,"apikey":key}).json()
    if not d.get("values"): return {"status":"unavailable","provider_code":d.get("code")}
    return {"rows":len(d["values"]),"latest":d["values"][0]["datetime"],"oldest":d["values"][-1]["datetime"]}

def dukascopy():
    day=dt.datetime.now(dt.timezone.utc).date()-dt.timedelta(days=7)
    while day.weekday()>4: day-=dt.timedelta(days=1)
    url=f"https://datafeed.dukascopy.com/datafeed/XAUUSD/{day.year}/{day.month-1:02}/{day.day:02}/12h_ticks.bi5"
    r=get(url)
    raw=lzma.decompress(r.content)
    assert len(raw)>0 and len(raw)%20==0
    return {"sample_date":str(day),"tick_records":len(raw)//20,"compressed_bytes":len(r.content)}

def ecb():
    r=get("https://data-api.ecb.europa.eu/service/data/EXR/D.USD.EUR.SP00.A",params={"lastNObservations":5,"format":"csvdata"})
    assert "OBS_VALUE" in r.text
    return {"rows":len(r.text.strip().splitlines())-1}

def economic():
    r=get("https://atelierolah-droid.github.io/economic-radar/")
    return {"http":r.status_code,"bytes":len(r.content),"status":"website_only"}

probe("gold_api",gold)
for interval,period in [("15m","5d"),("1h","1mo"),("1d","10y")]:
    probe("yahoo_gold_futures_"+interval,lambda i=interval,p=period:yahoo("GC=F",p,i))
    probe("twelve_spot_"+interval,lambda i=interval:twelve(i))
probe("yahoo_eurusd",lambda:yahoo("EURUSD=X","1mo","1d"))
probe("dukascopy_tick_sample",dukascopy)
for series in ["DFII10","DFF","DTWEXBGS","CPIAUCSL","VIXCLS"]:
    probe("fred_"+series,lambda s=series:fred(s))
probe("ecb_eurusd",ecb)
probe("economic_radar",economic)
with open("diagnostic_trading.json","w",encoding="utf-8") as f:
    json.dump(report,f,indent=2,allow_nan=False)
