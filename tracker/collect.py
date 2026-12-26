"""Collect headlines and summaries from GDELT's public article list, and filings from the SEC."""
import datetime as dt
import gzip
import json
import re
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import requests

# Google Cloud Storage bucket behind data.gdeltproject.org. Files appear in bursts at
# these minutes of each hour; a missing minute is a 404, which is normal.
GDELT = "https://storage.googleapis.com/data.gdeltproject.org/gdeltv3/gal/{}.gal.json.gz"
MINUTES = (1, 2, 16, 17, 31, 32, 46, 47)

SEC = "https://data.sec.gov/submissions/CIK{}.json"
FORMS = {"8-K", "10-Q", "10-K"}
ITEMS = {
    "1.01": "material agreement", "1.02": "agreement ended", "2.01": "acquisition or sale completed",
    "2.02": "results of operations", "2.03": "new debt obligation", "2.05": "restructuring costs",
    "2.06": "impairment", "5.02": "director or officer change", "5.07": "shareholder vote",
    "7.01": "Regulation FD disclosure", "8.01": "other events", "9.01": "exhibits",
}

_session = None


def words_regex(words):
    """Match any of the words or phrases as whole words, ignoring case."""
    return re.compile(r"(?<!\w)(?:" + "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True)) + r")(?!\w)", re.I)


class Matcher:
    def __init__(self, config):
        self.companies = {t: words_regex(c["aliases"]) for t, c in config["companies"].items()}
        self.sector = words_regex(config["sector_words"])
        self.exclude = re.compile("|".join(config["exclude_patterns"]), re.I)

    def match(self, text):
        """Return the tickers mentioned, or None if the text is off-topic."""
        if self.exclude.search(text):
            return None
        tickers = [t for t, rx in self.companies.items() if rx.search(text)]
        return tickers if tickers or self.sector.search(text) else None


def parse_file(raw, matcher):
    """Return (number of English articles, matching articles) for one GDELT file."""
    total, rows = 0, []
    for line in gzip.decompress(raw).decode("utf-8", "replace").splitlines():
        try:
            a = json.loads(line)
        except json.JSONDecodeError:
            continue
        if a.get("lang") != "en" or not a.get("title"):
            continue
        total += 1
        title, desc = a["title"].strip(), (a.get("desc") or "").strip()
        tickers = matcher.match(f"{title}. {desc}")
        if tickers is not None:
            rows.append({"url": a["url"], "domain": a.get("domain", ""), "outlet": a.get("outletName") or a.get("domain", ""),
                         "title": title, "desc": desc, "tickers": tickers})
    return total, rows


def _fetch_day(day, config):
    global _session
    from concurrent.futures import ThreadPoolExecutor
    _session = _session or requests.Session()
    matcher = Matcher(config)
    stamps = [f"{day:%Y%m%d}{h:02d}{m:02d}00" for h in range(24) for m in MINUTES]

    def get(stamp):
        for attempt in range(4):
            try:
                r = _session.get(GDELT.format(stamp), timeout=60)
                if r.status_code == 404:
                    return None
                r.raise_for_status()
                return r.content
            except requests.RequestException:
                if attempt == 3:
                    raise

    total, files, seen = 0, 0, {}
    with ThreadPoolExecutor(8) as pool:
        for raw in pool.map(get, stamps):
            if raw is None:
                continue
            files += 1
            n, rows = parse_file(raw, matcher)
            total += n
            for row in rows:
                seen.setdefault(row["url"], row)
    return {"date": day.isoformat(), "files": files, "english_articles": total, "articles": list(seen.values())}


def collect_news(config, start, end, data_dir, workers=4):
    """Download each day once; finished days are cached in data_dir."""
    out = Path(data_dir) / "news"
    out.mkdir(parents=True, exist_ok=True)
    days = [start + dt.timedelta(d) for d in range((end - start).days + 1)]
    todo = [d for d in days if not (out / f"{d}.json.gz").exists()]
    with ProcessPoolExecutor(workers) as pool:
        for day, result in zip(todo, pool.map(_fetch_day, todo, [config] * len(todo))):
            with gzip.open(out / f"{day}.json.gz", "wt") as f:
                json.dump(result, f)
            print(f"{day}: {result['files']} files, {len(result['articles'])} of {result['english_articles']} articles matched", flush=True)
    result = []
    for d in days:
        with gzip.open(out / f"{d}.json.gz", "rt") as f:
            result.append(json.load(f))
    return result


def parse_filings(submissions, ticker, start, end):
    r = submissions["filings"]["recent"]
    rows = []
    for form, date, acc, doc, items in zip(r["form"], r["filingDate"], r["accessionNumber"], r["primaryDocument"], r["items"]):
        if form in FORMS and start.isoformat() <= date <= end.isoformat():
            labels = [ITEMS.get(i, f"item {i}") for i in items.split(",") if i and i != "9.01"]
            rows.append({"ticker": ticker, "form": form, "date": date, "about": ", ".join(labels),
                         "url": f"https://www.sec.gov/Archives/edgar/data/{int(submissions['cik'])}/{acc.replace('-', '')}/{doc}"})
    return rows


def collect_filings(config, start, end, user_agent):
    """List the 8-K, 10-Q and 10-K filings in the week. The SEC asks for a contact in user_agent."""
    rows = []
    for ticker, c in config["companies"].items():
        r = requests.get(SEC.format(c["cik"]), headers={"User-Agent": user_agent}, timeout=30)
        r.raise_for_status()
        rows += parse_filings(r.json(), ticker, start, end)
    return sorted(rows, key=lambda x: x["date"])
