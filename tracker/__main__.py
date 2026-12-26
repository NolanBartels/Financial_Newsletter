"""python -m tracker --end 2026-12-25"""
import argparse
import csv
import datetime as dt
import json
import os
from pathlib import Path

from .analyze import BASELINE_WEEKS, analyze
from .backtest import mean, persistence
from .collect import collect_filings, collect_news
from .forecasts import summary, update
from .market import fetch_fundamentals, fetch_prices, returns
from .report import render
from .sentiment import FINBERT, cached, get_scorer


def main():
    p = argparse.ArgumentParser(prog="python -m tracker", description="Build a weekly sentiment digest.")
    p.add_argument("--end", type=dt.date.fromisoformat, default=dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(1),
                   help="last day of the week, YYYY-MM-DD (default: yesterday, UTC)")
    p.add_argument("--config", default="config/technology.json")
    p.add_argument("--portfolio", default="config/sample_portfolio.csv")
    p.add_argument("--model", default=FINBERT, help='a Hugging Face sentiment model, or "lexicon"')
    p.add_argument("--data", default="data")
    p.add_argument("--out", default="digests")
    p.add_argument("--forecasts", default="forecasts.csv")
    p.add_argument("--scenarios", default="config/scenarios.json")
    p.add_argument("--private", default="private", help="folder for the copy with stock prices, which must not be shared")
    a = p.parse_args()

    if a.end >= dt.datetime.now(dt.timezone.utc).date():
        p.error("--end must be a finished day (UTC)")
    config = json.loads(Path(a.config).read_text())
    with open(a.portfolio) as f:
        weights = {r["ticker"]: float(r["weight_pct"]) for r in csv.DictReader(f)}
    scorer = cached(get_scorer(a.model), Path(a.data) / f"scores-{a.model.replace('/', '-')}.json")   # fail early if the model is unavailable
    days = collect_news(config, a.end - dt.timedelta(7 * (BASELINE_WEEKS + 1) - 1), a.end, a.data)

    agent = os.environ.get("SEC_USER_AGENT")
    filings = collect_filings(config, a.end - dt.timedelta(6), a.end, agent) if agent else None
    financials = fetch_fundamentals(config, a.end, agent) if agent else None
    if not agent:
        print("SEC_USER_AGENT is not set, so filings and company financials are skipped")

    key, market = os.environ.get("TIINGO_API_KEY"), None
    if key:
        market = returns(fetch_prices([*config["companies"], config["benchmark"]], a.end, key), a.end, config["benchmark"])
    else:
        print("TIINGO_API_KEY is not set, so stock prices are skipped")

    result = analyze(config, days, scorer, weights)
    history = json.loads((Path("history") / f"{config['sector'].lower()}.json").read_text())
    flagged, other = persistence(history, 1)
    card = summary(update(a.forecasts, result, {True: mean(flagged), False: mean(other)}), str(a.end))
    write_digests(a, result, weights, filings, config, market, financials, card, json.loads(Path(a.scenarios).read_text()))


def write_digests(a, result, weights, filings, config, market, financials, card=None, scenarios=None):
    """The shareable digest never holds prices: Tiingo's free plan does not allow sharing or storing them."""
    Path(a.out).mkdir(exist_ok=True)
    stem = Path(a.out) / f"{a.end}-{config['sector'].lower()}"
    page = lambda prices: render(result, weights, filings, a.model, config, prices, financials, "sample" in Path(a.portfolio).name, card, scenarios)
    stem.with_suffix(".html").write_text(page(None))
    stem.with_suffix(".json").write_text(json.dumps({**result, "filings": filings, "fundamentals": financials, "model": a.model}, indent=1))
    print(f"wrote {stem}.html and {stem}.json")
    if market:
        private = Path(a.private)
        private.mkdir(exist_ok=True)
        (private / "latest-with-prices.html").write_text(page(market))   # overwritten every run
        print(f"wrote {private}/latest-with-prices.html, for your own use only")


if __name__ == "__main__":
    main()
