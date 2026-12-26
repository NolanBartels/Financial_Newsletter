"""A record of what was flagged, what you expected, and what happened.

The file is scorecard.csv. Fill in `call` when a story is flagged. After `check_on`, set
`result` to right, wrong or too early, and say why in `what_happened`.
"""
import csv
import datetime as dt
from pathlib import Path

FIELDS = ["week_ending", "story", "question", "call", "check_on", "result", "what_happened"]
RESULTS = ("right", "wrong", "too early")
WAIT_DAYS = 28


def load(path):
    path = Path(path)
    if not path.exists():
        return []
    with path.open(newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        if r["result"] and r["result"] not in RESULTS:
            raise ValueError(f"{path}: result for '{r['story']}' is '{r['result']}'; use one of {', '.join(RESULTS)}")
    return rows


def add_week(path, result, config):
    """Add this week's flagged stories once. Rows already there, and anything typed in them, stay as they are."""
    rows = load(path)
    known = {(r["week_ending"], r["story"]) for r in rows}
    for name in result["investigate"]:
        if (result["end"], name) not in known:
            term = config["terms"].get(name)
            rows.append({"week_ending": result["end"], "story": name, "call": "", "result": "", "what_happened": "",
                         "question": term["question"] if term else "Does it change sales, costs or rules for the companies named?",
                         "check_on": str(dt.date.fromisoformat(result["end"]) + dt.timedelta(WAIT_DAYS))})
    with Path(path).open("w", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows)
    return rows


def summary(rows, today):
    """Calls that are due, calls not yet made, and the running score. Stories without a call are never scored."""
    called = [r for r in rows if r["call"].strip()]
    return {"due": [r for r in called if not r["result"] and r["check_on"] <= today],
            "open": [r for r in called if not r["result"] and r["check_on"] > today],
            "uncalled": [r for r in rows if not r["call"].strip()],
            "score": {k: sum(r["result"] == k for r in called) for k in RESULTS}}
