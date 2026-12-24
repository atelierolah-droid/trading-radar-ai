"""Conservative public projection of internally generated paper results.
No prices, positions, provider payloads, benchmark series or order journals.
This projection is not a determination of redistribution rights.
"""
import json
import math
import sys
from pathlib import Path

def number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("Invalid numeric metric")
    return value

def project(report):
    if report.get("authorized") is not False or report.get("decision") != "NO TRADE":
        raise ValueError("Paper-only contract violated")
    books = report["books"]
    if set(books) != {"Core", "Tactical"}:
        raise ValueError("Unexpected books")
    result = {"schema": 1, "simulation_only": True, "books": {}}
    for name in ("Core", "Tactical"):
        b = books[name]
        result["books"][name] = {k: round(number(b[k]), 2) for k in
            ("equity_eur", "cash_eur", "return_pct", "drawdown_pct")}
    result["total_equity_eur"] = round(sum(number(b["equity_eur"]) for b in books.values()), 2)
    result["fills"] = number(report["performance"]["fills"])
    if type(result["fills"]) is not int or result["fills"] < 0:
        raise ValueError("Invalid fill count")
    result["accounting_balanced"] = all(abs(number(report["accounting_audit"][name]["difference"])) < 1e-7 for name in books)
    return result

if __name__ == "__main__":
    source, destination = map(Path, sys.argv[1:])
    result = project(json.loads(source.read_text()))
    temporary = destination.with_suffix(".tmp")
    temporary.write_text(json.dumps(result, allow_nan=False, indent=2) + "\n")
    temporary.replace(destination)
