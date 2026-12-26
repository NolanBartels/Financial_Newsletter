"""Forecasts with a probability, settled on a fixed date and scored.

The file is forecasts.csv. Each run settles the coverage questions that have come due and adds
new ones. You fill in `probability` (0 to 100) before the check date, and `why` if you like.
A question still blank when it is settled is marked "skipped" and never counts.
"""
import csv
import datetime as dt
from pathlib import Path

from .analyze import MIN_GROWTH

FIELDS = ["made_on", "kind", "story", "question", "threshold", "check_on", "base_rate", "probability", "why", "outcome", "note"]
PER_WEEK = 3
ACTIVE = ("new", "accelerating")
BUCKETS = ((0, 20), (20, 40), (40, 60), (60, 80), (80, 101))


def load(path):
    path = Path(path)
    if not path.exists():
        return []
    with path.open(newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        p = r["probability"]
        if p not in ("", "skipped"):
            try:
                ok = 0 <= float(p) <= 100
            except ValueError:
                ok = False
            if not ok:
                raise ValueError(f"{path}: probability for '{r['question']}' is '{p}'; use a number from 0 to 100, without a % sign")
        if r["outcome"] not in ("", "yes", "no"):
            raise ValueError(f"{path}: outcome for '{r['question']}' is '{r['outcome']}'; use yes or no")
    return rows


def save(path, rows):
    with Path(path).open("w", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows)


def settle(rows, result):
    """Fill in the outcome of coverage questions whose week is in this digest's data."""
    history = {t["name"]: t["history"] for t in result["terms"]}
    end = dt.date.fromisoformat(result["end"])
    for r in rows:
        back, off = divmod((end - dt.date.fromisoformat(r["check_on"])).days, 7)
        shares = history.get(r["story"], [])
        if r["kind"] == "coverage" and not r["outcome"] and off == 0 and 0 <= back < len(shares):
            share = shares[-1 - back]
            r["outcome"] = "yes" if share >= float(r["threshold"]) else "no"
            r["note"] = f"{share:.1f} per 1,000 stories"
        if r["outcome"] and not r["probability"]:
            r["probability"] = "skipped"


def propose(rows, result, base_rates):
    """Ask whether each busy story will still be busy next week. Stories that are not busy fill any gap."""
    if any(r["kind"] == "coverage" and r["made_on"] == result["end"] for r in rows):
        return
    check = dt.date.fromisoformat(result["end"]) + dt.timedelta(7)
    terms = sorted(result["terms"], key=lambda t: (t["stage"] not in ACTIVE, -t["growth"], -t["count"]))
    usable = [t for t in terms if sum(t["history"][:-1]) / len(t["history"][:-1]) * result["stories"] / 1000 >= 5]   # same floor as the backtest
    for t in usable[:PER_WEEK]:
        usual = sum(t["history"][:-1]) / len(t["history"][:-1])
        bar = round(MIN_GROWTH * usual, 1)
        rows.append({**dict.fromkeys(FIELDS, ""), "made_on": result["end"], "kind": "coverage", "story": t["name"], "threshold": bar, "check_on": str(check),
                     "base_rate": round(100 * base_rates[t["stage"] in ACTIVE]),
                     "question": f"Will '{t['name']}' come up in at least {bar} of every 1,000 sector stories in the week ending {check:%B} {check.day}? This week it was in {t['history'][-1]:.1f}."})


def update(path, result, base_rates):
    rows = load(path)
    settle(rows, result)
    propose(rows, result, base_rates)
    save(path, rows)
    return rows


def brier(pairs):
    """Average squared miss. 0 is perfect; always saying 50% scores 0.25. Lower is better."""
    return sum((p / 100 - hit) ** 2 for p, hit in pairs) / len(pairs) if pairs else None


def summary(rows, today):
    done = [(float(r["probability"]), r["outcome"] == "yes", r) for r in rows if r["outcome"] and r["probability"] not in ("", "skipped")]
    with_base = [(p, hit, float(r["base_rate"])) for p, hit, r in done if r["base_rate"]]
    waiting = [r for r in rows if not r["outcome"]]
    return {"scored": len(done), "brier": brier([(p, h) for p, h, _ in done]),
            "compared": len(with_base), "yours": brier([(p, h) for p, h, _ in with_base]), "base": brier([(b, h) for _, h, b in with_base]),
            "buckets": [{"from": lo, "to": min(hi, 100), "n": len(b), "said": sum(p for p, _ in b) / len(b), "came_true": sum(h for _, h in b)}
                        for lo, hi in BUCKETS if (b := [(p, h) for p, h, _ in done if lo <= p < hi])],
            "need_probability": [r for r in waiting if not r["probability"] and r["check_on"] >= today],
            "open": [r for r in waiting if r["probability"] and r["check_on"] > today],
            "need_outcome": [r for r in waiting if r["check_on"] <= today and r["probability"]]}
