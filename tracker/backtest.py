"""Test the tracker's signals on past weeks.

python -m tracker.backtest            how long flagged stories last (uses only news counts)
python -m tracker.backtest --prices   what the stocks did next, against the sector fund

The price test needs TIINGO_API_KEY. It prints its results and saves nothing, because
Tiingo's free plan does not allow its data, or results made from it, to be stored or shared.
"""
import argparse
import bisect
import datetime as dt
import json
import os
from pathlib import Path

import requests

from .analyze import BASELINE_WEEKS, MIN_GROWTH, stage, tone_shift
from .market import TIINGO

HOLD = {"1 week": 5, "4 weeks": 20}   # trading days


def mean(xs):
    return sum(xs) / len(xs) if xs else None


def stages(counts, totals):
    """The label each week would have had at the time, using only the eight weeks before it."""
    n = BASELINE_WEEKS
    return [None] * n + [stage(counts[i - n:i + 1], totals[i - n:i + 1]) for i in range(n, len(counts))]


def persistence(history, later):
    """Of stories first flagged in a week, how many still had 1.5 times their old share `later` weeks on."""
    weeks, n = history["weeks"], BASELINE_WEEKS
    totals = [w["stories"] for w in weeks]
    flagged, other = [], []
    for name in weeks[0]["terms"]:
        counts = [w["terms"][name] for w in weeks]
        labels = stages(counts, totals)
        rates = [c / t for c, t in zip(counts, totals)]
        for i in range(n, len(weeks) - later):
            usual = mean(rates[i - n:i])
            if usual * totals[i] < 5:      # too rare to judge
                continue
            still = rates[i + later] >= MIN_GROWTH * usual
            if labels[i] in ("new", "accelerating"):
                if labels[i - 1] not in ("new", "accelerating"):
                    flagged.append(still)
            else:
                other.append(still)
    return flagged, other


def forward(prices, benchmark, ticker, end, days):
    """Percent return versus the fund, from the first close after the week ends."""
    def move(series):
        i = bisect.bisect_right([d for d, _ in series], end)
        return series[i + days][1] / series[i][1] - 1 if i + days < len(series) else None
    a, b = move(prices[ticker]), move(prices[benchmark])
    return None if a is None or b is None else 100 * (a - b)


def signals(history, config):
    """{signal: {ticker: [True/False per week]}}"""
    weeks, n = history["weeks"], BASELINE_WEEKS
    totals = [w["stories"] for w in weeks]
    tickers = list(config["companies"])
    active = {name: stages([w["terms"][name] for w in weeks], totals) for name in weeks[0]["terms"]}
    out = {"a negative-exposure story is new or accelerating": {}, "tone got worse": {}, "tone got better": {}, "coverage of the company accelerated": {}}
    a, b, c, d = out.values()
    for t in tickers:
        bad = [name for name in active if config["terms"][name]["exposure"].get(t, {}) == "negative"]
        a[t] = [any(active[name][i] in ("new", "accelerating") for name in bad) for i in range(len(weeks))]
        tones = [tone_shift([w["companies"][t]["tones"] for w in weeks[i - n:i + 1]]) if i >= n else {"shifted": False} for i in range(len(weeks))]
        b[t] = [x["shifted"] and x["change"] < 0 for x in tones]
        c[t] = [x["shifted"] and x["change"] > 0 for x in tones]
        d[t] = [x in ("new", "accelerating") for x in stages([w["companies"][t]["stories"] for w in weeks], totals)]
    return out


def compare(flags, returns, size_only=False):
    """Average return after the signal minus the average otherwise, and how often chance does as well.

    Chance is measured by sliding the signal to every other position in the year, which keeps
    its runs and the overlap between weeks intact.
    """
    val = (lambda x: abs(x)) if size_only else (lambda x: x)
    span = len(next(iter(returns.values())))

    def gap(offset):
        on, off = [], []
        for t, rs in returns.items():
            for i, r in enumerate(rs):
                if r is not None:
                    (on if flags[t][(i + offset) % span] else off).append(val(r))
        return (mean(on) - mean(off) if on and off else None), len(on)

    real, n = gap(0)
    if real is None:
        return {"n": n, "gap": None, "chance": None}
    shifted = [g for g in (gap(k)[0] for k in range(1, span)) if g is not None]
    return {"n": n, "gap": real, "chance": (1 + sum(abs(g) >= abs(real) for g in shifted)) / (1 + len(shifted))}


def fetch(tickers, start, end, key):
    out = {}
    for t in tickers:
        r = requests.get(TIINGO.format(t), timeout=60, headers={"Authorization": f"Token {key}"}, params={"startDate": start, "endDate": end})
        r.raise_for_status()
        out[t] = [(p["date"][:10], p["adjClose"]) for p in r.json()]
    return out


def price_test(history, config, prices):
    weeks = history["weeks"][BASELINE_WEEKS:]
    rows = []
    for name, flags in signals(history, config).items():
        flags = {t: f[BASELINE_WEEKS:] for t, f in flags.items()}
        for label, days in HOLD.items():
            returns = {t: [forward(prices, config["benchmark"], t, w["end"], days) for w in weeks] for t in flags}
            rows.append({"signal": name, "hold": label, "size_only": False, **compare(flags, returns)})
            if name.startswith("coverage"):
                rows.append({"signal": name + ", size of move either way", "hold": label, "size_only": True, **compare(flags, returns, True)})
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--prices", action="store_true")
    p.add_argument("--config", default="config/technology.json")
    a = p.parse_args()
    config = json.loads(Path(a.config).read_text())
    history = json.loads((Path("history") / f"{config['sector'].lower()}.json").read_text())
    weeks = history["weeks"]
    print(f"{len(weeks) - BASELINE_WEEKS} weeks tested, {weeks[BASELINE_WEEKS]['end']} to {weeks[-1]['end']}\n")
    if not a.prices:
        print("Stories still at 1.5 times their old share or more:")
        for later in (1, 2, 4, 8):
            f, o = persistence(history, later)
            print(f"  {later} week{'s' if later > 1 else ''} later: {sum(f)} of {len(f)} flagged ({mean(f):.0%}), against {mean(o):.0%} of unflagged")
        return
    key = os.environ.get("TIINGO_API_KEY") or p.error("set TIINGO_API_KEY first")
    prices = fetch([*config["companies"], config["benchmark"]], weeks[BASELINE_WEEKS]["end"], str(dt.date.today()), key)
    print("Return against the sector fund after each signal, compared with other weeks.")
    print("'Chance' is how often a randomly placed signal did as well. Below 5% is worth a look.\n")
    rows = price_test(history, config, prices)
    for r in rows:
        result = "too few cases" if r["gap"] is None or r["n"] < 10 else f"{r['gap']:+.1f} points, chance {r['chance']:.0%}"
        print(f"  {r['signal']}, next {r['hold']}: {result} ({r['n']} cases)")
    print(f"\n{len(rows)} tests were run, so one or two can look good by luck alone.")


if __name__ == "__main__":
    main()
