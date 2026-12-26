"""Stock returns from Tiingo and company fundamentals from the SEC."""
import datetime as dt

import requests

TIINGO = "https://api.tiingo.com/tiingo/daily/{}/prices"
FACTS = "https://data.sec.gov/api/xbrl/companyfacts/CIK{}.json"
PERIODS = {"1w": 7, "4w": 28, "12w": 84}

# Companies tag the same line differently; earlier names win when both exist for a period.
TAGS = {
    "revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues"],
    "gross_profit": ["GrossProfit"],
    "cost": ["CostOfRevenue", "CostOfGoodsAndServicesSold"],
    "operating_cash": ["NetCashProvidedByUsedInOperatingActivities"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
}


def fetch_prices(tickers, end, api_key):
    """Return {ticker: [(date, adjusted close)]}, oldest first."""
    out = {}
    for t in tickers:
        r = requests.get(TIINGO.format(t), timeout=30, headers={"Authorization": f"Token {api_key}"},
                         params={"startDate": str(end - dt.timedelta(100)), "endDate": str(end)})
        r.raise_for_status()
        out[t] = [(p["date"][:10], p["adjClose"]) for p in r.json()]
    return out


def returns(prices, end, benchmark):
    """Percent change to the last close on or before `end`, and the gap to the benchmark."""
    def close(series, day):
        past = [p for d, p in series if d <= day.isoformat()]
        return past[-1] if past else None

    def change(series, days):
        now, then = close(series, end), close(series, end - dt.timedelta(days))
        return None if now is None or not then else 100 * (now / then - 1)

    base = {k: change(prices[benchmark], n) for k, n in PERIODS.items()}
    out = {}
    for t, series in prices.items():
        if t == benchmark:
            continue
        own = {k: change(series, n) for k, n in PERIODS.items()}
        out[t] = {k: {"return": own[k], "vs_sector": None if own[k] is None or base[k] is None else own[k] - base[k]} for k in PERIODS}
    return {"benchmark": benchmark, "benchmark_returns": base, "holdings": out}


def tone_versus_price(tone, week):
    """Read the two together only when the tone change is larger than chance would usually produce."""
    if not tone["shifted"] or week is None or week["vs_sector"] is None:
        return None
    better, ahead = tone["change"] > 0, week["vs_sector"] > 0
    if better == ahead:
        return "tone improved and the stock beat its sector" if better else "tone worsened and the stock lagged its sector"
    return "tone improved but the stock lagged its sector" if better else "tone worsened but the stock beat its sector"


def _periods(facts, names, filed_by):
    """{(start, end): value} using only reports filed by the digest date."""
    out = {}
    for name in reversed(names):
        found = {}
        for x in sorted(facts.get(name, {}).get("units", {}).get("USD", []), key=lambda x: x["filed"]):
            if "start" in x and x["filed"] <= filed_by:
                found[dt.date.fromisoformat(x["start"]), dt.date.fromisoformat(x["end"])] = x["val"]
        out.update(found)
    return out


def _quarter(periods, end):
    """Value for the quarter ending near `end`, subtracting year-to-date figures when needed."""
    near = lambda a, b, slack: abs((a - b).days) <= slack
    for (s, e), v in periods.items():
        if near(e, end, 10) and 80 <= (e - s).days <= 100:
            return v
    for (s, e), v in periods.items():
        if near(e, end, 10) and (e - s).days > 100:
            for (s2, e2), v2 in periods.items():
                if s2 == s and 80 <= (e - e2).days <= 100:
                    return v - v2
    return None


def fundamentals(submission, filed_by):
    """Latest reported quarter against the same quarter a year earlier."""
    facts = submission["facts"]["us-gaap"]
    p = {k: _periods(facts, names, filed_by) for k, names in TAGS.items()}
    if not p["revenue"]:
        return None
    end = max(e for _, e in p["revenue"])

    def at(day):
        q = {k: _quarter(v, day) for k, v in p.items()}
        if q["gross_profit"] is None and None not in (q["revenue"], q["cost"]):
            q["gross_profit"] = q["revenue"] - q["cost"]
        return {"revenue": q["revenue"], "capex": q["capex"],
                "gross_margin": q["gross_profit"] / q["revenue"] if q["revenue"] and q["gross_profit"] is not None else None,
                "free_cash_flow": q["operating_cash"] - q["capex"] if None not in (q["operating_cash"], q["capex"]) else None}

    now, before = at(end), at(end - dt.timedelta(364))
    growth = now["revenue"] / before["revenue"] - 1 if now["revenue"] and before["revenue"] else None
    return {"quarter_end": end.isoformat(), "revenue_growth": growth, "now": now, "year_ago": before}


def fetch_fundamentals(config, end, user_agent):
    out = {}
    for ticker, c in config["companies"].items():
        r = requests.get(FACTS.format(c["cik"]), headers={"User-Agent": user_agent}, timeout=60)
        r.raise_for_status()
        out[ticker] = fundamentals(r.json(), end.isoformat())
    return out
