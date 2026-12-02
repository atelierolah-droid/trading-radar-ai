import json, datetime as dt, math
from pathlib import Path
import requests
import yfinance as yf
p=Path("dashboard.json")
try: data=json.loads(p.read_text())
except FileNotFoundError: data={}
data.update({"version":"0.2","updated":dt.datetime.now(dt.timezone.utc).isoformat(),"portfolio":{"cash_eur":10000,"gold_oz":0,"trades":0},"status":{}})
def run(name,fn):
    try:
        data[name]=fn()
        data["status"][name]="ok"
    except Exception as e:
        data["status"][name]="stale" if name in data else "unavailable"
        print(name,type(e).__name__)
def gold():
    r=requests.get("https://api.gold-api.com/price/XAU",timeout=20);r.raise_for_status()
    d=r.json();v=float(d["price"])
    if not math.isfinite(v) or v<=0: raise ValueError()
    return {"usd":v,"timestamp":d.get("updatedAt")}
def history(symbol,period,interval):
    df=yf.Ticker(symbol).history(period=period,interval=interval,timeout=20)
    rows=[{"time":t.isoformat(),"close":float(v)} for t,v in df.Close.items() if math.isfinite(float(v)) and float(v)>0]
    if not rows: raise ValueError()
    return rows
run("spot",gold)
run("fx",lambda:history("EURUSD=X","5d","1h")[-1])
for label,period,interval in [("day","5d","15m"),("month","1mo","1h"),("year","1y","1d"),("decade","10y","1d")]:
    run(label,lambda p=period,i=interval:history("GC=F",p,i))
def macro():
    out={}
    for s in ["DFII10","DFF","DTWEXBGS","CPIAUCSL","VIXCLS"]:
        try:
            r=requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv",params={"id":s},timeout=20);r.raise_for_status()
            rows=[x.split(",") for x in r.text.strip().splitlines()[1:] if x.split(",")[-1] not in ("",".")]
            out[s]={"date":rows[-1][0],"value":float(rows[-1][1])}
        except Exception: out[s]=None
    return out
run("macro",macro)
p.write_text(json.dumps(data,indent=2,allow_nan=False))
