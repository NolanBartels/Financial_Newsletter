import datetime as dt
import gzip
import json

import pytest

from tracker import analyze as an
from tracker import backtest, forecasts
from tracker.collect import Matcher, parse_file, parse_filings, words_regex
from tracker.evaluate import report, to_class
from tracker.market import fundamentals, returns, tone_versus_price
from tracker.practice import past_rates, questions
from tracker.report import render
from tracker.scenario import cases
from tracker.sentiment import cached, lexicon

CONFIG = json.load(open("config/technology.json"))


def test_matcher_keeps_company_news_and_drops_noise():
    m = Matcher(CONFIG)
    assert m.match("Nvidia and AMD climb") == ["NVDA", "AMD"]
    assert m.match("Semiconductor stocks slide") == []
    assert m.match("Amazon rainforest fires spread") is None
    assert m.match("Best Black Friday deals at Amazon") is None
    assert m.match("Local council meets") is None
    assert m.match("Amdahl's law explained") is None


def test_parse_file_skips_other_languages_and_bad_lines():
    rows = [{"lang": "en", "title": "Nvidia rises", "url": "https://a.com/1", "domain": "a.com", "desc": None},
            {"lang": "de", "title": "Nvidia steigt", "url": "https://b.de/1"},
            {"lang": "en", "title": "Weather today", "url": "https://c.com/1"}]
    raw = gzip.compress(("\n".join(map(json.dumps, rows)) + "\n{broken").encode())
    total, found = parse_file(raw, Matcher(CONFIG))
    assert total == 2 and [r["url"] for r in found] == ["https://a.com/1"]


def test_filings_are_limited_to_the_week_and_form():
    sub = {"cik": "0001045810", "filings": {"recent": {
        "form": ["8-K", "4", "10-Q"], "filingDate": ["2026-12-22", "2026-12-22", "2026-11-20"],
        "accessionNumber": ["0001-26-000001", "x", "y"], "primaryDocument": ["a.htm", "b", "c"], "items": ["5.02,9.01", "", ""]}}}
    rows = parse_filings(sub, "NVDA", dt.date(2026, 12, 19), dt.date(2026, 12, 25))
    assert [(r["form"], r["about"]) for r in rows] == [("8-K", "director or officer change")]
    assert rows[0]["url"] == "https://www.sec.gov/Archives/edgar/data/1045810/000126000001/a.htm"


def test_syndicated_headline_counts_once():
    a = lambda t, d: {"title": t, "desc": "", "url": f"https://{d}/x", "domain": d, "tickers": []}
    s = an.stories([{"date": "2026-12-19", "articles": [a("Nvidia unveils a new data center chip", "a.com"),
                                                        a("Nvidia unveils a new data center chip | WXYZ", "b.com")]}])
    assert len(s) == 1 and s[0]["domains"] == {"a.com", "b.com"}


def test_scored_sentences_are_the_originals():
    s = {"title": "Chips slide", "desc": "Demand did not fall. Export controls aren't easing, Nvidia said."}
    assert an.sentences_with(s, words_regex(["export controls"])) == ["Export controls aren't easing, Nvidia said."]


def test_phrases_do_not_cross_punctuation_or_use_filler():
    p = an.phrases("Power grid strain, chip prices of the week", set())
    assert {"power grid", "grid strain", "power grid strain", "chip prices"} <= p
    assert "strain chip" not in p and "prices of" not in p


def test_quiet_week_is_not_a_fall():
    s = an.shift([100] * 8 + [50], [1000] * 8 + [500])
    assert s["growth"] == pytest.approx(1) and not an.is_falling(s)


def test_one_to_three_mentions_is_not_a_rise():
    assert not an.is_rising(an.shift([1] * 8 + [3], [1000] * 9), outlets=3)


def test_real_rise_needs_several_outlets():
    s = an.shift([10] * 8 + [60], [1000] * 9)
    assert an.is_rising(s, outlets=30) and not an.is_rising(s, outlets=2)


def test_tone_shift_needs_enough_stories():
    assert not an.tone_shift([[0.5] * 20, [-0.5] * 5])["shifted"]
    assert an.tone_shift([[0.5] * 20, [-0.5] * 20])["shifted"]
    assert an.tone_shift([[0.5], []])["tone"] is None


def test_lean():
    good, flat = {"shifted": True, "change": 0.4}, {"shifted": False, "change": 0.0}
    assert an.lean("negative", "rising", flat) == "possible headwind"
    assert an.lean("direct", "rising", good) == "possible tailwind"
    assert an.lean("direct", "rising", flat) == "unclear"


def test_lexicon_handles_not():
    assert lexicon(["Profit surges", "Sales did not improve", "The board met"]) == [1, -1, 0]


def test_evaluate():
    assert [to_class(x) for x in (0.9, 0, -0.9)] == ["positive", "neutral", "negative"]
    assert report(["positive", "negative"], ["negative", "negative"]).startswith("1 of 2 right (50%); 1 scored the opposite")


def make_days():
    days = []
    for d in range(63):
        arts = [{"title": f"Nvidia supplier story number {d} {i} about factory output", "desc": "", "url": f"https://s{i}.com/{d}",
                 "domain": f"s{i}.com", "outlet": f"S{i}", "tickers": ["NVDA"]} for i in range(20)]
        if d >= 56:
            arts += [{"title": f"Liquid cooling <b>recall</b> hits Nvidia export controls plant {d} {i}" if i % 3 == 0 else f"Liquid cooling recall widens at site {d} {i}",
                      "desc": "", "url": f"https://r{i}.com/{d}", "domain": f"r{i}.com", "outlet": f"R{i}", "tickers": ["NVDA"]} for i in range(30)]
        days.append({"date": (dt.date(2026, 10, 24) + dt.timedelta(d)).isoformat(), "english_articles": 100, "articles": arts})
    return days


def test_whole_run_finds_a_new_phrase_and_escapes_html():
    r = an.analyze(CONFIG, make_days(), lexicon, {"NVDA": 25.0})
    assert any("liquid cooling" in [p["name"].lower(), *p["related"]] for p in r["new_phrases"])
    assert next(t for t in r["terms"] if t["name"] == "Export controls")["volume"] == "rising"
    page = render(r, {"NVDA": 25.0}, [], "lexicon", CONFIG)
    assert "<b>recall" not in page and "&lt;b&gt;recall" in page
    assert "None of the holdings filed" in page


def test_wrong_number_of_days_is_refused():
    with pytest.raises(ValueError):
        an.analyze(CONFIG, make_days()[:-1], lexicon, {})


def test_cache_scores_each_sentence_once(tmp_path):
    asked = []
    score = cached(lambda xs: asked.extend(xs) or [0.5] * len(xs), tmp_path / "s.json")
    assert score(["a", "b"]) == [0.5, 0.5] and score(["b", "c"]) == [0.5, 0.5]
    assert asked == ["a", "b", "c"]


def test_stage_on_real_week_shapes():
    totals = [1000] * 9
    assert an.stage([3, 2, 14, 30, 24, 40, 24, 30, 106], totals) == "accelerating"
    assert an.stage([0, 0, 0, 0, 0, 0, 0, 1, 40], totals) == "new"
    assert an.stage([28, 12, 10, 9, 9, 13, 12, 45, 11], totals) == "fading"
    assert an.stage([30] * 9, totals) == "steady"
    assert an.stage([0] * 8 + [6], totals) == "steady"


def test_concentration_adds_weights_and_skips_fading():
    t = lambda name, st: {"name": name, "stage": st, "exposure": {"NVDA": {"type": "negative"}, "AMD": {"type": "direct"}, "XYZ": {"type": "direct"}}}
    rows = an.concentration([t("a", "accelerating"), t("b", "fading")], {"NVDA": 25, "AMD": 10})
    assert [(r["term"], r["weight"], r["negative_weight"], r["holdings"]) for r in rows] == [("a", 35, 25, ["NVDA", "AMD"])]


def test_investigate_skips_the_same_articles_twice():
    x = lambda n, urls, c: {"name": n, "urls": urls, "count": c, "growth": 8, "stage": "new", "co_mentions": {}, "exposure": {}}
    assert an.to_investigate([x("a", {1, 2, 3}, 90)], [x("b", {2, 3}, 50), x("c", {9}, 30)], {}) == ["a", "c"]


def test_returns_use_the_last_close_before_a_holiday():
    end = dt.date(2026, 12, 25)
    prices = {"NVDA": [("2026-12-18", 100.0), ("2026-12-24", 110.0), ("2026-12-28", 999.0)], "XLK": [("2026-12-18", 50.0), ("2026-12-24", 51.0)]}
    r = returns(prices, end, "XLK")["holdings"]["NVDA"]
    assert r["1w"]["return"] == pytest.approx(10) and r["1w"]["vs_sector"] == pytest.approx(8)
    assert r["12w"] == {"return": None, "vs_sector": None}


def test_tone_versus_price_needs_a_real_shift():
    week = {"return": 2.0, "vs_sector": 1.5}
    assert tone_versus_price({"shifted": False, "change": -0.5}, week) is None
    assert tone_versus_price({"shifted": True, "change": -0.5}, week) == "tone worsened but the stock beat its sector"
    assert tone_versus_price({"shifted": True, "change": -0.5}, None) is None


def test_fundamentals_split_year_to_date_and_ignore_later_filings():
    f = lambda s, e, v, filed: {"start": s, "end": e, "val": v, "filed": filed}
    usd = lambda *x: {"units": {"USD": list(x)}}
    facts = {"facts": {"us-gaap": {
        "Revenues": usd(f("2026-01-01", "2026-06-30", 200, "2026-07-30"), f("2026-01-01", "2026-09-30", 320, "2026-10-30"),
                        f("2025-07-01", "2025-09-30", 100, "2025-10-30"), f("2026-10-01", "2026-12-31", 999, "2027-01-30")),
        "CostOfRevenue": usd(f("2026-07-01", "2026-09-30", 60, "2026-10-30")),
        "NetCashProvidedByUsedInOperatingActivities": usd(f("2026-07-01", "2026-09-30", 50, "2026-10-30")),
        "PaymentsToAcquireProductiveAssets": usd(f("2026-07-01", "2026-09-30", 70, "2026-10-30"))}}}
    r = fundamentals(facts, "2026-12-25")
    assert r["quarter_end"] == "2026-09-30" and r["now"]["revenue"] == 120 and r["revenue_growth"] == pytest.approx(0.2)
    assert r["now"]["gross_margin"] == 0.5 and r["now"]["free_cash_flow"] == -20 and r["year_ago"]["gross_margin"] is None


def test_page_with_prices_and_financials():
    r = an.analyze(CONFIG, make_days(), lexicon, {"NVDA": 25.0})
    one = {"return": 1.0, "vs_sector": -2.0}
    market = {"benchmark": "XLK", "holdings": {"NVDA": {"1w": one, "4w": one, "12w": {"return": None, "vs_sector": None}}}}
    page = render(r, {"NVDA": 25.0}, None, "lexicon", CONFIG, market, None)
    assert "vs XLK" in page and "-2.0%" in page and "Check next:" in page


def test_prices_never_reach_the_shareable_digest(tmp_path):
    from argparse import Namespace
    from tracker.__main__ import write_digests
    r = an.analyze(CONFIG, make_days(), lexicon, {"NVDA": 25.0})
    one = {"return": 12.3, "vs_sector": 45.6}
    market = {"benchmark": "XLK", "holdings": {"NVDA": {"1w": one, "4w": one, "12w": one}}}
    a = Namespace(out=tmp_path / "out", private=tmp_path / "private", end="2026-12-25", model="lexicon", portfolio="sample.csv")
    write_digests(a, r, {"NVDA": 25.0}, [], CONFIG, market, None)
    public = "".join(f.read_text() for f in (tmp_path / "out").iterdir())
    assert "12.3" not in public and "45.6" not in public and "XLK" not in public
    assert "+45.6%" in (tmp_path / "private" / "latest-with-prices.html").read_text()


def week(end, **now):
    """A digest where each term ran at 10 per 1,000 for eight weeks, then at the given share."""
    return {"end": end, "stories": 5000, "terms": [{"name": n, "history": [10.0] * 8 + [v], "growth": v / 10, "count": 5 * v,
                                                    "stage": "accelerating" if v >= 15 else "steady"} for n, v in now.items()]}


RATES = [8, 20, 32, 38, 71]


def test_forecast_is_settled_from_the_next_digest_and_scored(tmp_path):
    f = tmp_path / "f.csv"
    rows = forecasts.update(f, week("2026-12-25", Chips=50, Power=20, Quiet=9), RATES)
    assert [(r["story"], r["threshold"], r["base_rate"], r["check_on"]) for r in rows] == [
        ("Chips", 15.0, 71, "2027-01-01"), ("Power", 15.0, 38, "2027-01-01"), ("Quiet", 15.0, 8, "2027-01-01")]
    assert forecasts.update(f, week("2026-12-25", Chips=50, Power=20, Quiet=9), RATES) == forecasts.load(f) and len(forecasts.load(f)) == 3
    rows = forecasts.load(f)
    rows[0]["probability"], rows[1]["probability"] = "80", "70"
    forecasts.save(f, rows)
    rows = forecasts.update(f, week("2027-01-01", Chips=30, Power=12, Quiet=9), RATES)
    assert [(r["outcome"], r["probability"]) for r in rows[:3]] == [("yes", "80"), ("no", "70"), ("no", "skipped")]
    s = forecasts.summary(rows, "2027-01-01")
    assert s["scored"] == 2 and s["brier"] == pytest.approx((0.04 + 0.49) / 2) and s["base"] == pytest.approx((0.29 ** 2 + 0.38 ** 2) / 2)
    assert [(b["n"], b["came_true"]) for b in s["buckets"]] == [(1, 0), (1, 1)]
    assert len(s["need_probability"]) == 3


def test_missed_week_is_settled_from_its_own_share():
    rows = [{**dict.fromkeys(forecasts.FIELDS, ""), "kind": "coverage", "story": "Chips", "threshold": "15", "check_on": "2027-01-01", "probability": "60"}]
    forecasts.settle(rows, week("2027-01-08", Chips=50))
    assert rows[0]["outcome"] == "no"      # 10 per 1,000 in the week it asked about, not the 50 a week later


def test_events_are_never_settled_automatically():
    rows = [{**dict.fromkeys(forecasts.FIELDS, ""), "kind": "event", "story": "Chips", "check_on": "2027-01-01", "probability": "60"}]
    forecasts.settle(rows, week("2027-01-01", Chips=50))
    assert rows[0]["outcome"] == "" and forecasts.summary(rows, "2027-01-01")["need_outcome"] == rows


@pytest.mark.parametrize("column,value", [("probability", "70%"), ("probability", "170"), ("outcome", "maybe")])
def test_forecast_typos_are_rejected(tmp_path, column, value):
    f = tmp_path / "f.csv"
    forecasts.save(f, [{**dict.fromkeys(forecasts.FIELDS, ""), "check_on": "2027-01-01", column: value}])
    with pytest.raises(ValueError):
        forecasts.load(f)


def test_revenue_cases_run_from_identified_sales_to_the_whole_region():
    c = cases({"middle_share": 0.25, "companies": {"A": {"quarter_revenue": 100, "region_revenue": 10, "identified": 2},
                                                  "B": {"quarter_revenue": 50, "region_share": 0.2, "identified": 0}}})
    assert [c["A"][k]["amount"] for k in ("low", "middle", "high")] == [2, 4, 10]
    assert [c["B"][k]["share"] for k in ("low", "middle", "high")] == pytest.approx([0, 0.05, 0.2])


def test_practice_uses_the_same_cases_as_the_backtest():
    history = json.load(open("history/technology.json"))
    flagged, other = backtest.persistence(history, 1)
    cases = questions(history)
    assert [c["yes"] for c in cases if c["busy"]] == flagged and sorted(c["yes"] for c in cases if not c["busy"]) == sorted(other)


def test_past_rate_depends_on_distance_from_the_line():
    case = lambda share, yes: {"shares": [share], "bar": 10, "yes": yes}
    rates = past_rates([case(5, False), case(8, False), case(8, True), case(10, True), case(14, True), case(20, False)])
    assert rates == [0, 50, 100, 100, 0]
    assert past_rates(questions(json.load(open("history/technology.json")))) == [9, 19, 32, 38, 71]


def test_backtest_stage_uses_only_the_past():
    counts, totals = [10] * 8 + [40] + [10] * 4, [1000] * 13
    assert backtest.stages(counts, totals)[8] == "accelerating"
    assert backtest.stages(counts[:9], totals[:9])[8] == "accelerating"


def test_forward_return_starts_after_the_week_ends():
    days = ["2026-01-02", "2026-01-05", "2026-01-06"]
    p = {"A": list(zip(days, [50.0, 100.0, 110.0])), "F": list(zip(days, [1.0, 100.0, 101.0]))}
    assert backtest.forward(p, "F", "A", "2026-01-02", 1) == pytest.approx(9)
    assert backtest.forward(p, "F", "A", "2026-01-02", 2) is None


def test_compare_finds_a_planted_effect_and_not_noise():
    import random
    rnd = random.Random(1)
    flags = {"A": [rnd.random() < 0.3 for _ in range(60)]}
    noise = [rnd.gauss(0, 1) for _ in range(60)]
    assert backtest.compare(flags, {"A": [n + 5 * f for n, f in zip(noise, flags["A"])]})["chance"] < 0.05
    assert backtest.compare(flags, {"A": noise})["chance"] > 0.05


def test_persistence_counts_only_the_first_flag():
    row = lambda c: {"stories": 1000, "terms": {"x": c}}
    flagged, _ = backtest.persistence({"weeks": [row(c) for c in [20] * 8 + [60, 90, 20, 20]]}, 1)
    assert flagged == [True]
