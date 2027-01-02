"""Build the practice page: forecasts on past weeks, scored at once.

python -m tracker.practice --out practice.html
"""
import argparse
import json
from pathlib import Path

from .analyze import BASELINE_WEEKS, MIN_GROWTH
from .backtest import mean, stages

ACTIVE = ("new", "accelerating")
BANDS = (2 / 3, 1, 4 / 3, 2)   # where this week stands against the line to clear


def questions(history):
    """Every past week when a story had just been flagged, or was not flagged, with what happened a week later.

    The same cases as backtest.persistence(history, 1).
    """
    weeks, n, out = history["weeks"], BASELINE_WEEKS, []
    totals = [w["stories"] for w in weeks]
    for name in weeks[0]["terms"]:
        counts = [w["terms"][name] for w in weeks]
        labels = stages(counts, totals)
        shares = [1000 * c / t for c, t in zip(counts, totals)]
        for i in range(n, len(weeks) - 1):
            usual = mean(shares[i - n:i])
            busy = labels[i] in ACTIVE
            if usual * totals[i] / 1000 < 5 or (busy and labels[i - 1] in ACTIVE):
                continue
            out.append({"story": name, "end": weeks[i]["end"], "busy": busy, "shares": [round(x, 2) for x in shares[i - n:i + 1]],
                        "bar": round(MIN_GROWTH * usual, 2), "next": round(shares[i + 1], 2), "yes": shares[i + 1] >= MIN_GROWTH * usual})
    return out


def band(ratio):
    return sum(ratio >= b for b in BANDS)


def past_rates(cases):
    """Percent of past cases that cleared the line a week later, by how far above or below it they stood.

    Standing says more than the new or accelerating label: just above the line, flagged and
    unflagged stories stayed above it about equally often.
    """
    groups = [[] for _ in range(len(BANDS) + 1)]
    for c in cases:
        groups[band(c["shares"][-1] / c["bar"])].append(c["yes"])
    return [round(100 * mean(g)) for g in groups]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--history", default="history/technology.json")
    p.add_argument("--out", default="practice.html")
    a = p.parse_args()
    history = json.loads(Path(a.history).read_text())
    cases = questions(history)
    rates = past_rates(cases)
    data = {"cases": [{**c, "rate": rates[band(c["shares"][-1] / c["bar"])]} for c in cases]}
    page = Path(__file__).with_name("practice.html").read_text()
    Path(a.out).write_text(page.replace("/*DATA*/null", json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")))
    print(f"wrote {a.out} with {len(data['cases'])} past cases")


if __name__ == "__main__":
    main()
