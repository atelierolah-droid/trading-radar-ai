from prospective import verify
def report(s):
    verify(s)
    books={}
    for name,b in s["books"].items():
        eq=b.get("last_equity",b["initial"])
        books[name]={"equity_eur":eq,"cash_eur":b["cash"],"return_pct":100*(eq/b["initial"]-1),
                     "drawdown_pct":100*(eq/b["peak"]-1),"positions":len(b["positions"]),
                     "halted":b["halted"],"daily_block":b.get("daily_block",False),"last_mark":b.get("last_mark")}
    return {"version":"0.9.1","authorized":False,"decision":"NO TRADE","books":books,"global_block":s.get("global_block",False),
            "reference":s.get("reference"),"orders":{k:sum(o["status"]==k for o in s["orders"]) for k in ("pending","filled","expired")},
            "observations":sum(e["event"]=="signal_cycle" for e in s["journal"]),
            "journal_hash":s["journal"][-1]["hash"] if s["journal"] else None,
            "limitations":"Experimental paper simulation; no real orders. Equity reflects last completed mark."}
