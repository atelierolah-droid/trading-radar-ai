import itertools
import numpy as np

def lab(g,keys):
    fee=.001
    configs=list(itertools.product(keys,[2,3,4,5,6],[.0025,.005],[.15,.20,.30],[0,3,5,10]))
    prices=g[["Open","High","Low","Close","atr_prev"]].to_numpy(dtype=float)/g.fx.to_numpy()[:,None]
    signals={k:g[k].to_numpy() for k in keys}
    def sim(cfg,a,b):
        key,m,risk,cap,wait=cfg
        cash=peak=10000.;qty=stop=highest=0.;fees=0.;halt=False;ready=0;orders=0
        curve=[cash]
        for i in range(a,b):
            p,hi,lo,cl,atr=prices[i];sig=signals[key][i];exited=False
            eq=cash+qty*p
            if eq<=peak*.9: halt=True
            def sell(q,price):
                nonlocal cash,qty,fees,orders
                cash+=q*price*(1-fee);qty=max(0.,qty-q);fees+=q*price*fee;orders+=1
            if qty:
                if halt or p<=stop or sig==-1:
                    stopped=p<=stop
                    sell(qty,p);exited=True
                    if stopped: ready=i+wait+1
                elif qty*p>cap*eq:
                    excess=(qty*p-cap*eq)/(1-cap*fee)
                    sell(min(qty,excess/p),p)
            if not qty and not halt and not exited and i>=ready and sig==1 and 0<m*atr<p:
                notional=min(cash*risk/(1+fee-(1-m*atr/p)*(1-fee)),cash*cap/(1+cap*fee),cash/(1+fee))
                qty=notional/p;cash-=notional*(1+fee);fees+=notional*fee;orders+=1
                stop=p-m*atr;highest=p
            if qty:
                if lo<=stop:
                    sell(qty,stop);ready=i+wait+1
                else:
                    highest=max(highest,hi);stop=max(stop,highest-m*atr)
            eq=cash+qty*cl;peak=max(peak,eq)
            if eq<=peak*.9: halt=True
            curve.append(eq)
        v=np.asarray(curve);ret=v[1:]/v[:-1]-1
        dd=float(np.min(v/np.maximum.accumulate(v)-1))
        return {"return_pct":float((v[-1]/10000-1)*100),"drawdown_pct":dd*100,"sharpe":float(ret.mean()/ret.std()*np.sqrt(252)) if ret.std()>0 else 0.,"fees_eur":fees,"orders":orders,"halted":halt}
    # Expanding training, non-overlapping subsequent test windows.
    n=len(g);edges=[int(n*x) for x in [.4,.55,.70,.85,1]]
    def score(v):
        return v["return_pct"]+v["drawdown_pct"]+2*v["sharpe"] if v["orders"]>=4 else -1000
    rows=[{"strategy":c[0],"atr":c[1],"risk_pct":c[2]*100,"exposure_pct":c[3]*100,"cooldown":c[4],"tests":[]} for c in configs]
    folds=[]
    for a,b in zip(edges,edges[1:]):
        train=[sim(c,0,a) for c in configs]
        winner=max(range(len(configs)),key=lambda i:score(train[i]))
        for i,c in enumerate(configs): rows[i]["tests"].append(sim(c,a,b))
        folds.append({"train_end":str(g.index[a-1].date()),"test_start":str(g.index[a].date()),"test_end":str(g.index[b-1].date()),"selected":{k:v for k,v in rows[winner].items() if k!="tests"},"train":train[winner],"test":rows[winner]["tests"][-1]})
    for row in rows:
        t=row["tests"];rr=np.array([v["return_pct"] for v in t])
        row["return_pct"]=float((np.prod(1+rr/100)-1)*100)
        row["worst_drawdown_pct"]=min(v["drawdown_pct"] for v in t)
        row["mean_sharpe"]=float(np.mean([v["sharpe"] for v in t]))
        row["positive_folds"]=int(sum(rr>0))
        row["stability_pct"]=float(rr.std())
        row["fees_eur"]=sum(v["fees_eur"] for v in t)
        row["orders"]=sum(v["orders"] for v in t)
        row["score"]=row["return_pct"]+row["worst_drawdown_pct"]+2*row["mean_sharpe"]-row["stability_pct"] if row["orders"]>=8 else -1000
    rows.sort(key=lambda x:x["score"],reverse=True)
    return {"status":"ok","count":len(rows),"folds":folds,"ranking":rows,"selected_walk_forward_return_pct":float((np.prod([1+x["test"]["return_pct"]/100 for x in folds])-1)*100),"limitations":"Retrospective ranking across test folds is exploratory, not independent validation. Fold portfolios reset to cash; cooldown permits persistent BUY after N full sessions. Daily OHLC and previous-date FX; no spread or slippage. Training score uses return + negative drawdown + 2 Sharpe; ranking additionally penalizes fold return dispersion. No live trading."}
