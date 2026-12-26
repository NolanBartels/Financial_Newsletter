"""Reduce collected news to one row a week, so signals can be tested on the past.

python -m tracker.history --start 2025-11-01 --end 2026-12-25
"""
import argparse
import datetime as dt
import gzip
import json
from pathlib import Path

from .analyze import hash_key, sentences_with, stories, text_of
from .collect import collect_news, words_regex
from .sentiment import FINBERT, cached, get_scorer


def week_row(days, config, sample):
    """Counts for one week, plus the sentences whose tone will be scored for each company."""
    found = stories(days)
    texts = [text_of(s) for s in found]
    row = {"end": days[-1]["date"], "stories": len(found), "files": sum(d["files"] for d in days),
           "terms": {n: sum(bool(rx.search(x)) for x in texts) for n, rx in ((n, words_regex(t["match"])) for n, t in config["terms"].items())},
           "companies": {}}
    picked = {}
    for t, c in config["companies"].items():
        rx = words_regex(c["aliases"])
        hits = [s for s, x in zip(found, texts) if rx.search(x)]
        row["companies"][t] = {"stories": len(hits)}
        picked[t] = [y for y in (sentences_with(s, rx) for s in sorted(hits, key=lambda s: hash_key(s["url"]))[:sample]) if y]
    return row, picked


def build(config, start, end, data_dir, scorer, sample=60):
    collect_news(config, start, end, data_dir)
    n = ((end - start).days + 1) // 7
    rows = []
    for i in range(n):
        week = []
        for d in range(7):
            day = end - dt.timedelta(7 * (n - 1 - i) + 6 - d)
            with gzip.open(Path(data_dir) / "news" / f"{day}.json.gz", "rt") as f:
                week.append(json.load(f))
        rows.append(week_row(week, config, sample))
    score = {}
    unique = sorted({x for _, picked in rows for stories_ in picked.values() for y in stories_ for x in y})
    print(f"scoring {len(unique)} sentences", flush=True)
    score = dict(zip(unique, scorer(unique)))
    for row, picked in rows:
        for t, per_story in picked.items():
            row["companies"][t]["tones"] = [round(sum(score[x] for x in y) / len(y), 3) for y in per_story]
    return {"sector": config["sector"], "weeks": [row for row, _ in rows]}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--start", type=dt.date.fromisoformat, required=True)
    p.add_argument("--end", type=dt.date.fromisoformat, required=True)
    p.add_argument("--config", default="config/technology.json")
    p.add_argument("--data", default="data")
    p.add_argument("--model", default=FINBERT)
    a = p.parse_args()
    config = json.loads(Path(a.config).read_text())
    scorer = cached(get_scorer(a.model), Path(a.data) / f"scores-{a.model.replace('/', '-')}.json")
    out = Path("history") / f"{config['sector'].lower()}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(build(config, a.start, a.end, a.data, scorer)))
    print(f"wrote {out}")
