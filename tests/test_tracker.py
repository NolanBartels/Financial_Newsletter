import datetime as dt
import gzip
import json

import pytest

from tracker import analyze as an
from tracker.collect import Matcher, parse_file, parse_filings, words_regex
from tracker.evaluate import report, to_class
from tracker.report import render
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
    r = an.analyze(CONFIG, make_days(), lexicon)
    assert any("liquid cooling" in [p["name"], *p["related"]] for p in r["new_phrases"])
    assert next(t for t in r["terms"] if t["name"] == "Export controls")["volume"] == "rising"
    page = render(r, {"NVDA": 25.0}, [], "lexicon")
    assert "<b>recall" not in page and "&lt;b&gt;recall" in page
    assert "None of the six filed" in page


def test_wrong_number_of_days_is_refused():
    with pytest.raises(ValueError):
        an.analyze(CONFIG, make_days()[:-1], lexicon)


def test_cache_scores_each_sentence_once(tmp_path):
    asked = []
    score = cached(lambda xs: asked.extend(xs) or [0.5] * len(xs), tmp_path / "s.json")
    assert score(["a", "b"]) == [0.5, 0.5] and score(["b", "c"]) == [0.5, 0.5]
    assert asked == ["a", "b", "c"]
