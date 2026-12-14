"""Experimental Economic Radar adapter. Never modifies orders or risk."""
import datetime as dt
import hashlib
import json
import math
import urllib.request

BASE = "https://raw.githubusercontent.com/atelierolah-droid/economic-radar/main/"
PREFIX = "globalThis.radarCurrent="
MAX_BYTES = 8_000_000

def parse_snapshot(raw, observed_at):
    if observed_at.tzinfo is None:
        raise ValueError("timezone required")
    observed_at = observed_at.astimezone(dt.timezone.utc)
    text = raw.decode("utf-8").strip()
    if not text.startswith(PREFIX):
        raise ValueError("unexpected source format")
    data = json.loads(text[len(PREFIX):].removesuffix(";"))
    as_of = dt.date.fromisoformat(data["asOf"])
    age = (observed_at.date() - as_of).days
    if age < 0:
        raise ValueError("future source date")
    scores = {}
    for key in ("general", "domestic", "international"):
        item = data[key]
        score, coverage = item["score"], item["coverage"]
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in (score, coverage)):
            raise ValueError("invalid score or coverage")
        if not (0 <= score <= 100 and 0 <= coverage <= 1):
            raise ValueError("out of range")
        scores[key] = {"score": score, "coverage": coverage}
    return {
        "source": BASE + "stress-current.js",
        "sha256": hashlib.sha256(raw).hexdigest(),
        "observed_at": observed_at.isoformat(),
        "source_as_of": as_of.isoformat(),
        "source_version": data["version"],
        "source_publication_ready": data.get("publicationReady") is True,
        "age_days": age,
        "scores": scores,
        "status": "experimental" if age <= 7 else "stale",
        "decision_enabled": False,
        "historical_backtest_enabled": False,
        "limitations": "Snapshot observed now; not historical point-in-time evidence.",
    }

def collect():
    try:
        req = urllib.request.Request(BASE + "stress-current.js", headers={"User-Agent": "TradingRadarAI/1.1-experimental"})
        with urllib.request.urlopen(req, timeout=20) as response:
            raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("source exceeds size limit")
        return parse_snapshot(raw, dt.datetime.now(dt.timezone.utc))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {"status": "unavailable", "decision_enabled": False,
                "historical_backtest_enabled": False, "error": str(exc)}

if __name__ == "__main__":
    print(json.dumps(collect(), indent=2, allow_nan=False))
