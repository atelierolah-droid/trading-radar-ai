import numpy as np

def simulate(cfg,a,b,prices,signals):
    fee=.001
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
