"""Independent random control. Only the paper ledger can execute orders."""
from copy import deepcopy
from secrets import choice

import pandas as pd
from prospective import initial, verify, record, queue, close
from prospective_market import execute
from prospective_audit import audit, global_risk, synchronized_risk


def advance(previous, frames, quality, issued, ai, assets, errors, pick=choice):
    s = initial() if previous is None else deepcopy(previous)
    verify(s)
    global_risk(s)
    if previous is not None and s.get("last_draw") and all(
            a in frames and len(frames[a]) and frames[a].index[-1] + pd.Timedelta(minutes=15) <= pd.Timestamp(s["last_draw"])
            for a in assets):
        return s
    audit(s)
    risk = synchronized_risk(s, frames, issued)
    s["global_block"] = bool(errors or risk["status"] != "ok" or risk.get("halted"))
    record(s, dict(event="global_gate", time=issued, blocked=s["global_block"]))
    execute(s, frames, issued, quality)
    risk = synchronized_risk(s, frames, issued)
    # Only draw on a new common completed bar. Never redraw on retry.
    valid = [a for a in assets if a in frames and quality.get(a, {}).get("status") == "fresh"]
    if valid and len(valid) == len(assets) and not s["global_block"] and risk["status"] == "ok" and not risk.get("halted"):
        t = max(frames[a].index[-1] for a in valid)
        valid = [a for a in valid if frames[a].index[-1] == t]
        end = t + pd.Timedelta(minutes=15)
        aligned = all(not b["positions"] or pd.Timestamp(b.get("last_mark")) == end
                      for b in s["books"].values())
        if aligned and len(valid) == len(assets) and end > pd.Timestamp(s.get("last_draw", "1970-01-01T00:00:00Z")):
            s["last_draw"] = end.isoformat()
            record(s, dict(event="random_cycle", time=issued, bar=end.isoformat()))
            for name, book in s["books"].items():
                pending = s.get("sell_"+name)
                if pending and t > pd.Timestamp(pending["issued"]):
                    asset = pending["asset"]
                    if asset in valid and asset in book["positions"] and t-pd.Timestamp(pending["issued"]) <= pd.Timedelta(days=1):
                        row = frames[asset].loc[t]
                        close(s, name, asset, end.isoformat(), float(row.Close/row.fx), "random")
                    del s["sell_"+name]
                    record(s, dict(event="sell_processed", book=name, time=issued))
                if book["halted"] or book.get("daily_block") or s.get("sell_"+name):
                    continue
                side = pick(["BUY", "SELL", "HOLD"])
                held = sorted(set(book["positions"]).intersection(valid))
                asset = pick(held if side == "SELL" and held else sorted(valid))
                record(s, dict(event="draw", time=issued, book=name, asset=asset, side=side))
                if side == "SELL" and asset in held:
                    s["sell_"+name] = dict(asset=asset, issued=issued)
                    record(s, dict(event="sell_requested", time=issued, book=name, asset=asset))
                elif side == "BUY" and not book["positions"] and not any(
                        o["book"] == name and o["status"] == "pending" for o in s["orders"]):
                    row = frames[asset].loc[t]
                    distance = float((4 if name == "Core" else 2)*row.atr/row.fx)
                    queue(s, name, asset, issued, distance, "BUY")
            if ai.get("status") == "ok" and ai.get("time") == end.isoformat() and (
                    not risk.get("bar_open_time") or risk["time"] == ai["time"]):
                record(s, dict(event="comparison", time=ai["time"], ai=ai["equity_eur"],
                               random=risk["equity_eur"]))
    audit(s)
    verify(s)
    return s
