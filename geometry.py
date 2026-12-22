"""BTC/EUR paper-only experiment. No credentials or order endpoints."""
import json
import math
import random
import time
from pathlib import Path

STEP = 900
PSI = 1.324717957244746
COST = .005  # assumed fee and slippage per side
MODES = ("Geometry", "Geometry ψ", "Random", "Momentum")


def candles(data, now):
    if data["error"]:
        raise ValueError(data["error"])
    # Kraken's final row is still forming.
    rows = []
    for raw in data["result"]["XXBTZEUR"][:-1]:
        t = int(raw[0])
        o,h,l,c = map(float, raw[1:5])
        if (t % STEP or (rows and t != rows[-1][0]+STEP)
                or not all(math.isfinite(v) and v>0 for v in (o,h,l,c))
                or not l<=min(o,c)<=max(o,c)<=h):
            raise ValueError("invalid or discontinuous candles")
        rows.append((t,o,h,l,c))
    if len(rows)<60 or not 0<=now-rows[-1][0]-STEP<=STEP:
        raise ValueError("stale or insufficient Kraken data")
    return rows


def signal(mode, window):
    c = [r[4] for r in window]
    if mode=="Random":
        return random.Random(window[-1][0]).choice(("BUY","SELL","HOLD"))
    if mode=="Momentum":
        change = c[-1]/c[-9]-1
        return "BUY" if change>.005 else "SELL" if change<-.005 else "HOLD"
    # Two equal time intervals, using log-price slopes (scale independent).
    first = math.log(c[-6]/c[-11])
    last = math.log(c[-1]/c[-6])
    ratio = PSI if mode=="Geometry ψ" else 1.
    if last>ratio*abs(first) and c[-1]>max(c[-21:-1]):
        return "BUY"
    return "SELL" if last<0 and c[-1]<min(c[-11:-1]) else "HOLD"


def account():
    return dict(cash=10000., equity=10000., peak=10000., qty=0., halt=False,
                day=-1, pending="HOLD", trades=[], max_dd=0.)


def tick(a,row):
    t,o,h,l,c = row
    if a["day"]!=t//86400:
        a.update(day=t//86400, start=a["equity"], blocked=False)
    def value(p):
        return a["cash"]+a["qty"]*p*(1-COST)
    def sell(p,reason):
        a["trades"].append([t,reason,p,a["qty"]])
        a.update(cash=value(p),qty=0.)
    if a["qty"] and a["pending"]=="SELL":
        sell(o,"SELL")
    elif not a["qty"] and a["pending"]=="BUY" and not a["blocked"] and not a["halt"]:
        capital = min(a["cash"],10000.)
        size = min(.09*capital,.005*capital/(.02+2*COST))
        a["qty"] = size/o
        a["cash"] -= size*(1+COST)
        a.update(stop=.98*o,target=1.04*o)
        a["trades"].append([t,"BUY",o,a["qty"]])
    if a["qty"]:
        if l<=a["stop"]:
            sell(min(o,a["stop"]),"STOP")
        elif h>=a["target"]:
            sell(a["target"],"TARGET")
        else:
            a["stop"]=max(a["stop"],.98*c)
    eq=value(c)
    a["peak"]=max(a["peak"],eq)
    a["max_dd"]=max(a["max_dd"],1-eq/a["peak"])
    a["halt"] |= eq<=.9*a["peak"]
    a["blocked"] |= eq<=.98*a["start"]
    if a["qty"] and (a["halt"] or a["blocked"]):
        sell(c,"RISK")
    a.update(equity=eq,pending="HOLD")


def replay(rows,mode):
    a=account()
    curve=[]
    for i in range(20,len(rows)):
        tick(a,rows[i])
        a["pending"]=signal(mode,rows[i-20:i+1])
        curve.append(round(a["equity"],2))
    return dict(curve=curve,orders=len(a["trades"]),drawdown=a["max_dd"])


def advance(a,rows,now):
    last=rows[-1][0]
    if a is None:
        a=account()
        a["last"]=last
    else:
        if a["last"]==last:
            return a
        if last<a["last"] or rows[0][0]>a["last"]+STEP:
            raise ValueError("missing paper history")
        for r in rows:
            if r[0]<=a["last"]:
                continue
            # A decision may only execute on an opening after it was observed.
            if r[0]<=a["issued"]:
                pending=a["pending"]
                a["pending"]="HOLD"
                tick(a,r)
                a["pending"]=pending
            else:
                if r[0]-a["issued"]>3600:
                    a["pending"]="HOLD"
                tick(a,r)
            a["last"]=r[0]
        # A run every 15 minutes must not overwrite an unexecutable order.
        if a["pending"]!="HOLD" and last<=a["issued"]:
            return a
    a.update(issued=now,pending=signal("Geometry",rows[-21:]))
    return a


if __name__=="__main__":
    now=int(time.time())
    rows=candles(json.loads(Path("/tmp/bars.json").read_text()),now)
    path=Path("geometry.json")
    old=json.loads(path.read_text())["paper"]
    if not old:
        raise ValueError("missing ledger")
    paper=advance(old,rows,now)
    result=dict(authorized=False,pair="BTC/EUR",paper=paper,
                history={mode:replay(rows,mode) for mode in MODES},
                prices=[[r[0]+STEP,r[4]] for r in rows[20:]])
    path.write_text(json.dumps(result,allow_nan=False,ensure_ascii=False)+"\n")
    print("Kraken completed",len(rows),paper["equity"],paper["pending"])
