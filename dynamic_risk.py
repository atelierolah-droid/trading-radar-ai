import numpy as np
import pandas as pd

CONFIG={"risk":.005,"exposure":.30,"stop":.02,"target":.04,"halt":.10,"fee":.001}

def simulate_dynamic(frame,key):
    c=CONFIG; f=c["fee"]
    cash=10000.;qty=0.;entry=0.;cost=0.;peak=10000.;fees=0.;orders=0
    closed=[];curve=[];halted=False;pending=False;reasons={};halt_date=None;armed=True;stop=0.;highest=0.
    def exit_position(p,reason):
        nonlocal cash,qty,fees,orders
        proceeds=qty*p*(1-f);cash+=proceeds;fees+=qty*p*f;orders+=1
        closed.append(proceeds-cost);qty=0.
        reasons[reason]=reasons.get(reason,0)+1
    for date,row in frame.iterrows():
        p,hi,lo,close=[float(row[k])/row.fx for k in ("Open","High","Low","Close")]
        if not (0<lo<=min(p,close)<=max(p,close)<=hi): raise ValueError("invalid OHLC")
        signal=row[key];exited=False
        atr=float(row.atr_prev)/row.fx
        if signal!=1: armed=True
        equity=cash+qty*p
        if equity<=peak*(1-c["halt"]):
            halted=True
            if halt_date is None: halt_date=date.date().isoformat()
        if qty:
            if halted or pending: exit_position(p,"drawdown");exited=True
            elif p<=stop: exit_position(p,"stop_gap");exited=True
            elif signal==-1: exit_position(p,"signal");exited=True
            elif qty*p>equity*c["exposure"]: exit_position(p,"exposure");exited=True
        if not qty and not halted and not exited and signal==1 and armed and 0<2*atr<p:
            # Exact round-trip loss at stop, per euro of notional.
            loss_fraction=1+f-(1-2*atr/p)*(1-f)
            notional=min(cash*c["risk"]/loss_fraction,cash*c["exposure"]/(1+c["exposure"]*f),cash/(1+f))
            qty=notional/p;entry=p;stop=p-2*atr;highest=p;armed=False;cost=notional*(1+f);cash-=cost;fees+=notional*f;orders+=1
        if qty:
            if lo<=stop: exit_position(stop,"stop")
            else:
                highest=max(highest,hi)
                stop=max(stop,highest-2*atr)
        equity=cash+qty*close
        peak=max(peak,equity)
        if equity<=peak*(1-c["halt"]):
            halted=True;pending=True
            if halt_date is None: halt_date=date.date().isoformat()
        curve.append(equity)
    v=pd.Series([10000.]+curve);ret=v.pct_change().dropna()
    years=(frame.index[-1]-frame.index[0]).days/365.25
    return {"final_eur":round(curve[-1],2),"return_pct":round((curve[-1]/10000-1)*100,2),"cagr_pct":round(((curve[-1]/10000)**(1/years)-1)*100,2),"drawdown_pct":round(float((v/v.cummax()-1).min())*100,2),"sharpe":round(float(ret.mean()/ret.std()*np.sqrt(252)),3) if ret.std()>0 else None,"orders":orders,"closed_trades":len(closed),"win_rate_pct":round(100*sum(x>0 for x in closed)/len(closed),2) if closed else None,"fees_eur":round(fees,2),"curve":[round(x,2) for x in curve],"halted":halted,"halt_date":halt_date,"exit_reasons":reasons}
