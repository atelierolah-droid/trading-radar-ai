import json
import math
from pathlib import Path
from datetime import datetime, timezone
import pandas as pd
import exchange_calendars as xc
import tactical
from adaptive_multi import load, ASSETS
from prospective_cycle import load_state,save_state,cycle,net_reference
from prospective_market import execute
from prospective_dashboard import report
from prospective import record,FEE,COST
from prospective_signals import tactical_diagnostics
from prospective_performance import performance
from prospective_live import validate_frames
from prospective_reliability import retry,health
from prospective_release import readiness
from prospective_strategy_audit import strategy_audit
from prospective_audit import audit,global_risk,synchronized_risk

def completed_session(now):
    cal=xc.get_calendar("XNYS",start=(now-pd.Timedelta(days=30)).date().isoformat(),end=(now+pd.Timedelta(days=30)).date().isoformat())
    schedule=cal.schedule
    closes=pd.to_datetime(schedule["close"],utc=True)
    completed=closes[closes<now]
    if completed.empty: raise ValueError("no completed session")
    last=completed.index[-1]
    last_close=completed.iloc[-1]
    return last,last_close

def reconcile_close(s, frames, last_close, issued):
    """Catch up an existing benchmark at the exact completed Core session close."""
    ref=s.get("reference") or {}
    core=s["books"]["Core"]
    if not ref.get("time") or not core.get("last_mark"):
        return False
    if (pd.Timestamp(core["last_mark"])!=last_close or pd.Timestamp(ref["time"])>=last_close
            or last_close+pd.Timedelta(minutes=15)>pd.Timestamp(issued)):
        return False
    opening=last_close-pd.Timedelta(minutes=15)
    prices={}
    for asset in ASSETS:
        # Only exact rows from validate_frames. No forward fill or substitute bar.
        if asset not in frames or opening not in frames[asset].index:
            return False
        row=frames[asset].loc[opening]
        if not all(math.isfinite(x) and x>0 for x in (row.Close,row.fx)):
            return False
        prices[asset]=float(row.Close/row.fx)
    net_reference(s,last_close.isoformat(),prices)
    record(s,dict(event="reference_reconciliation",time=issued,session_close=last_close.isoformat()))
    return True

def resume_existing(state_path="prospective_state.json", report_path="prospective_report.json"):
    """Scheduled observations must never bootstrap a missing or inconsistent ledger."""
    if not Path(state_path).is_file():
        raise FileNotFoundError(state_path)
    s=load_state(state_path)
    if not s["journal"]:
        raise ValueError("Empty prospective ledger")
    previous=json.loads(Path(report_path).read_text())
    expected=report(s)
    for key in ("journal_hash","observations","orders"):
        if previous.get(key)!=expected[key]:
            raise ValueError("Prospective state/report mismatch: "+key)
    return s, previous

def main():
    s,old=resume_existing()
    prefix=tuple(e["hash"] for e in s["journal"])
    frames={}
    errors={}
    try: fx=retry(lambda: tactical.bars("EURUSD=X"))
    except Exception as e:
        fx=None
        errors["EURUSD=X"]=type(e).__name__
    for a in tactical.ASSETS:
        try:
            if fx is None: continue
            frames[a]=tactical.prepare(retry(lambda: tactical.bars(a)),fx)
        except Exception as e: errors[a]=type(e).__name__
    try: daily=retry(load)
    except Exception as e:
        errors["daily"]=type(e).__name__
        daily=pd.DataFrame(index=pd.DatetimeIndex([]))
    now=pd.Timestamp.now(tz="UTC")
    last,last_close=completed_session(now)
    daily=daily.loc[pd.DatetimeIndex(daily.index).date<=last.date()]
    # Tactical remains disabled unless fresh walk-forward selection is available.
    tr={"status":"unavailable","selected":"NO TRADE"}
    if len(frames)==len(tactical.ASSETS):
        try: tr=retry(tactical.run)
        except Exception as e: errors["tactical"]=type(e).__name__
    issued=datetime.now(timezone.utc).isoformat()
    frames,quality=validate_frames(frames,issued)
    pre=synchronized_risk(s,frames,issued)
    s["global_block"]=pre["status"]!="ok" or pre.get("halted",False) or bool(errors)
    record(s,dict(event="global_gate",time=issued,blocked=s["global_block"]))
    execute(s,frames,issued,quality)
    if not s["global_block"]:
        cycle(s,issued,daily,last_close.isoformat(),tr,frames)
    reconcile_close(s,frames,last_close,issued)
    if set(ASSETS).issubset(frames) and all(quality.get(a,{}).get('status')=='fresh' for a in ASSETS):
        common=frames[ASSETS[0]].index
        for a in ASSETS: common=common.intersection(frames[a].index)
        common=common[common+pd.Timedelta(minutes=30)<=pd.Timestamp(issued)]
        if len(common):
            t=common[-1]
            if pd.Timestamp(issued)-t<=pd.Timedelta(minutes=60) and all(quality[a]['latest']==t.isoformat() for a in ASSETS):
                prices={a:float(frames[a].loc[t,"Close"]/frames[a].loc[t,"fx"]) for a in ASSETS}
                net_reference(s,(t+pd.Timedelta(minutes=15)).isoformat(),prices)
    record(s,dict(event="provider_diagnostic",time=issued,errors=errors,tactical_status=tr.get("status")))
    synced=synchronized_risk(s,frames,issued)
    reconciliation=audit(s)
    output=report(s)
    output["observation_time"]=issued
    output['accounting_audit']=reconciliation
    output['global_risk_audit']=global_risk(s)
    output['synchronized_risk']=synced
    output['performance']=performance(s,synced)
    output['live_validation']={'version':'0.9.4','quality':quality,'benchmark_initialized':bool(s.get('reference')),'virtual_fills':output['orders']['filled']}
    output['strategy_audit']=strategy_audit(s)
    output['reliability']=health(quality,errors,tactical.ASSETS,issued)
    candidates,asset_diagnostics=tactical_diagnostics(tr,frames,issued)
    output['tactical_diagnostics']={'status':tr.get('status'),'selected':tr.get('selected','NO TRADE'),'reason':tr.get('reason'),'global_block':s['global_block'],'scanner':tr.get('scanner',[]),'eligible_signals':candidates,'asset_diagnostics':asset_diagnostics,'training':[{ 'selected':f['selected'],'rules':{k:{m:v[m] for m in ('closed_trades','return_pct','drawdown_pct','halted')} for k,v in f['training'].items()}} for f in tr.get('folds',[])], 'scope':'Diagnostic only; no risk or signal changes'}
    output['position_marks']=[]
    if synced.get('status')=='ok' and synced.get('bar_open_time'):
        t=pd.Timestamp(synced['bar_open_time'])
        for book,b in s['books'].items():
            for asset,p in b['positions'].items():
                row=frames[asset].loc[t]
                price=float(row.Close/row.fx)
                net=p['qty']*price*(1-FEE)*(1-COST)
                output['position_marks'].append(dict(book=book,asset=asset,price_eur=price,net_value_eur=net,pnl_eur=net-p['cost'],time=synced['time']))
    # Keep the control outside the AI state and its journal.
    try:
        from prospective_random import advance
        previous=old.get("random_control")
        if "random_control" in old and not previous:
            raise ValueError("missing random ledger")
        output["random_control"]=advance(previous,frames,quality,issued,synced,tactical.ASSETS,errors)
    except Exception as exc:
        if "random_control" in old:
            output["random_control"]=old["random_control"]
        output["random_error"]=type(exc).__name__
        print("Random control failed:",repr(exc))
    output['release_readiness']=readiness(output)
    if len(s["journal"])<=len(prefix) or tuple(e["hash"] for e in s["journal"][:len(prefix)])!=prefix:
        raise ValueError("Prospective ledger must be append-only")
    serialized=json.dumps(output,allow_nan=False,indent=2)
    save_state(s)
    Path("prospective_report.json").write_text(serialized)
if __name__=="__main__": main()
