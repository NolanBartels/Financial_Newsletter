"""Turn collected articles into weekly buzzword counts, tone and shifts."""
import hashlib
import math
import re
from collections import Counter, defaultdict

from .collect import words_regex

BASELINE_WEEKS = 8
MIN_STORIES = 20      # stories this week before a term can be called a shift
MIN_OUTLETS = 10      # different outlets this week
MIN_GROWTH = 1.5      # share of coverage versus the baseline average
MIN_NEW_GROWTH = 2.5  # stricter for phrases nobody chose to track
MIN_TONE_STORIES = 15

STOP = set("""a an the and or but if of to in on for from by with at as is are was were be been being it its this that these those
he she they we you i his her their our your my me him them us who whom which what when where why how not no nor so than then there here
will would can could may might must should shall do does did done has have had having about after before into over under out up down off
more most less least very just also only even still yet all any some each every both few many much other another such own same new
says said say according told report reports reported via read latest news week year years day days today month months monday tuesday wednesday
thursday friday saturday sunday january february march april june july august september october november december inc corp ltd company
companies one two three first last amid while during against between through because per vs get gets got make makes made take takes top
now back like see look going go set big next time world people according""".split())
TOKEN = re.compile(r"[a-z0-9][a-z0-9&'\-]*")
SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"“'‘])")


def normalize(title):
    title = re.split(r"\s[|\-–—]\s(?=[^|–—]{2,45}$)", title)[0]   # drop a trailing outlet name
    return re.sub(r"\W+", " ", title.lower()).strip()


def straight(text):
    return text.replace("\u2019", "'").replace("\u2018", "'")


def stories(days):
    """Merge copies of the same headline, so one syndicated story counts once."""
    merged = {}
    for day in days:
        for a in day["articles"]:
            key = normalize(a["title"])
            if len(key) < 15:
                continue
            s = merged.setdefault(key, {**a, "title": straight(a["title"]), "desc": straight(a["desc"]), "date": day["date"], "domains": set()})
            s["domains"].add(a["domain"])
    return list(merged.values())


def text_of(story):
    return f"{story['title']}. {story['desc']}"


def sentences_with(story, rx):
    """The original, uncleaned sentences that mention the term."""
    parts = [story["title"]] + SENTENCE.split(story["desc"])
    hits, seen = [], set()
    for p in parts:
        p = re.sub(r"\s+", " ", p).strip()
        if rx.search(p) and p.lower() not in seen:
            seen.add(p.lower())
            hits.append(p[:400])
    return hits


def phrases(text, blocked):
    """Two- and three-word phrases, without filler words or phrases made only of company names."""
    found = set()
    for chunk in re.split(r"[.,;:!?()\[\]\"“”|]|\s[-–—]\s", text.lower()):
        tokens = TOKEN.findall(chunk)
        for n in (2, 3):
            for i in range(len(tokens) - n + 1):
                g = tokens[i:i + n]
                if any(t in STOP or len(t) < 2 or t[0].isdigit() for t in g) or all(t in blocked for t in g):
                    continue
                found.add(" ".join(g))
    return found


def shift(counts, totals):
    """Compare this week (last item) with the earlier weeks, as a share of all sector stories."""
    rates = [c / t for c, t in zip(counts, totals)]
    base = sum(rates[:-1]) / len(rates[:-1])
    expected = base * totals[-1]
    spread = math.sqrt(sum((r - base) ** 2 for r in rates[:-1]) / max(1, len(rates) - 2)) * totals[-1]
    noise = max(math.sqrt(expected + 1), spread)
    return {"count": counts[-1], "per_1000": 1000 * rates[-1], "base_per_1000": 1000 * base,
            "growth": (counts[-1] + 1) / (expected + 1), "z": (counts[-1] - expected) / noise,
            "history": [1000 * r for r in rates]}


def is_rising(s, outlets):
    return s["count"] >= MIN_STORIES and outlets >= MIN_OUTLETS and s["growth"] >= MIN_GROWTH and s["z"] >= 2


def is_falling(s):
    expected = s["count"] * s["base_per_1000"] / s["per_1000"] if s["count"] else math.inf
    return expected >= MIN_STORIES and s["growth"] <= 1 / MIN_GROWTH and s["z"] <= -1.5


def discover(weeks, blocked, tracked, limit=12):
    """Find phrases whose share of coverage jumped this week, grouping those from the same stories.

    `tracked` maps each term on the fixed list to its pattern. Phrases that mostly come from a
    tracked term's stories are returned separately, because they are not new topics.
    """
    tracked_docs = {n: {i for i, s in enumerate(weeks[-1]) if rx.search(text_of(s))} for n, rx in tracked.items()}
    totals = [len(w) for w in weeks]
    now, docs = Counter(), defaultdict(set)
    for i, s in enumerate(weeks[-1]):
        for p in phrases(text_of(s), blocked):
            now[p] += 1
            docs[p].add(i)
    candidates = {p for p, c in now.items() if c >= MIN_STORIES and not any(rx.search(p) for rx in tracked.values())}
    history = {p: [0] * len(weeks) for p in candidates}
    for w, week in enumerate(weeks):
        for s in week:
            for p in phrases(text_of(s), blocked) & candidates:
                history[p][w] += 1
    found = []
    for p in candidates:
        s = shift(history[p], totals)
        outlets = len(set().union(*(weeks[-1][i]["domains"] for i in docs[p])))
        if is_rising(s, outlets) and s["growth"] >= MIN_NEW_GROWTH:
            found.append({"term": p, "outlets": outlets, "docs": docs[p], "score": math.log2(s["growth"]) * math.sqrt(s["count"]), **s})
    kept, part_of = [], defaultdict(list)
    for f in sorted(found, key=lambda f: -f["score"]):
        overlap = lambda docs: len(docs & f["docs"]) / len(f["docs"])
        parent = max(tracked_docs, key=lambda n: overlap(tracked_docs[n]), default=None)
        twin = next((k for k in kept if overlap(k["docs"]) >= 0.4), None)
        if parent and overlap(tracked_docs[parent]) >= 0.4:
            part_of[parent].append(f["term"])
        elif twin:
            twin["related"].append(f["term"])
            twin["docs"] |= f["docs"]
        else:
            kept.append({**f, "related": []})
    return kept[:limit], dict(part_of)


def stage(counts, totals):
    """Where a story is in its run. A peak is not labelled, because it only shows afterwards.

    new           hardly mentioned in the previous eight weeks
    accelerating  well above its usual share, and higher than last week
    fading        spiked in the last three weeks, now at half that share or less
    """
    s = shift(counts, totals)
    rates = [c / t for c, t in zip(counts, totals)]
    if s["count"] >= MIN_STORIES and s["growth"] >= MIN_NEW_GROWTH and max(counts[:-1]) < 10:
        return "new"
    if s["count"] >= MIN_STORIES and s["growth"] >= MIN_GROWTH and s["z"] >= 1.5 and rates[-1] > rates[-2]:
        return "accelerating"
    recent = max(range(-4, -1), key=lambda i: rates[i])
    earlier = sum(rates[:-4]) / len(rates[:-4])
    if counts[recent] >= MIN_STORIES and rates[recent] >= MIN_GROWTH * earlier and rates[-1] <= rates[recent] / 2:
        return "fading"
    return "steady"


def concentration(terms, weights):
    """Share of the portfolio tied to each active story. It rests on the hand-set exposure map."""
    rows = []
    for t in terms:
        if t["stage"] in ("new", "accelerating") and t["exposure"]:
            held = {k: e["type"] for k, e in t["exposure"].items() if weights.get(k)}
            rows.append({"term": t["name"], "stage": t["stage"], "weight": sum(weights[k] for k in held),
                         "negative_weight": sum(weights[k] for k, e in held.items() if e == "negative"),
                         "holdings": sorted(held, key=lambda k: -weights[k])})
    return sorted(rows, key=lambda r: -r["weight"])


def to_investigate(terms, new, weights, limit=3):
    """Pick the biggest stories, favoring those tied to more of the portfolio, one per set of articles."""
    def linked(x):
        return x["exposure"] if x.get("exposure") else [t for t, v in x["co_mentions"].items() if v >= 0.25]
    active = [x for x in terms + new if x["stage"] in ("new", "accelerating")]
    value = lambda x: math.log2(min(x["growth"], 16)) * math.sqrt(x["count"]) * (0.5 + sum(weights.get(t, 0) for t in linked(x)) / 100)
    picked = []
    for x in sorted(active, key=lambda x: -value(x)):
        if all(len(x["urls"] & p["urls"]) < 0.3 * min(len(x["urls"]), len(p["urls"])) for p in picked):
            picked.append(x)
    return [x["name"] for x in picked[:limit]]


def tone_shift(scores_by_week):
    """Net tone runs from -1 to +1. A shift needs enough stories and a change above twice its error."""
    now, base = scores_by_week[-1], [x for w in scores_by_week[:-1] for x in w]
    mean = lambda xs: sum(xs) / len(xs) if xs else None
    var = lambda xs: sum((x - mean(xs)) ** 2 for x in xs) / (len(xs) - 1) if len(xs) > 1 else 0
    out = {"tone": mean(now), "base_tone": mean(base), "n": len(now), "change": None, "shifted": False}
    if now and base:
        out["change"] = out["tone"] - out["base_tone"]
        error = math.sqrt(var(now) / len(now) + var(base) / len(base))
        out["shifted"] = len(now) >= MIN_TONE_STORIES and len(base) >= MIN_TONE_STORIES and abs(out["change"]) > max(2 * error, 0.1)
    return out


def lean(exposure, volume, tone):
    """A first guess at direction for a holding, for a person to review. Not a price forecast."""
    if exposure == "negative":
        return "possible headwind" if volume == "rising" else "easing headwind" if volume == "falling" else "unclear"
    if tone["shifted"]:
        return "possible tailwind" if tone["change"] > 0 else "possible headwind"
    return "unclear"


def analyze(config, days, scorer, weights, per_week=150):
    n_weeks = BASELINE_WEEKS + 1
    if len(days) != 7 * n_weeks:
        raise ValueError(f"need {7 * n_weeks} days, got {len(days)}")
    weeks = [stories(days[7 * i:7 * i + 7]) for i in range(n_weeks)]
    totals = [len(w) for w in weeks]
    if not all(totals):
        raise ValueError("at least one week has no matching stories")

    trackers = {name: words_regex(t["match"]) for name, t in config["terms"].items()}
    company_rx = {t: words_regex(c["aliases"]) for t, c in config["companies"].items()}
    names = {w for c in config["companies"].values() for a in c["aliases"] for w in a.split()}
    found, part_of = discover(weeks, names, trackers)

    # Collect every sentence to score first, so the model runs once over unique text.
    jobs = {}
    for kind, name, rx in ([("term", n, r) for n, r in trackers.items()] + [("company", t, r) for t, r in company_rx.items()]
                           + [("found", f["term"], words_regex([f["term"]])) for f in found]):
        per_term = []
        for week in weeks:
            hits = [s for s in week if rx.search(text_of(s))]
            sample = sorted(hits, key=lambda s: hash_key(s["url"]))[:per_week]
            per_term.append((hits, [sentences_with(s, rx) for s in sample]))
        jobs[kind, name] = per_term
    unique = sorted({x for job in jobs.values() for _, sample in job for sents in sample for x in sents})
    print(f"scoring {len(unique)} sentences", flush=True)
    score = dict(zip(unique, scorer(unique)))

    def summarize(kind, name):
        job = jobs[kind, name]
        counts = [len(hits) for hits, _ in job]
        s = shift(counts, totals)
        hits = job[-1][0]
        outlets = len(set().union(*(h["domains"] for h in hits))) if hits else 0
        tone = tone_shift([[sum(score[x] for x in sents) / len(sents) for sents in sample if sents] for _, sample in job])
        volume = "rising" if is_rising(s, outlets) else "falling" if is_falling(s) else "steady"
        # Lead with stories about the term, not ones that mention it in passing.
        rx = trackers.get(name) if kind == "term" else company_rx.get(name) if kind == "company" else words_regex([name])
        ranked = sorted(hits, key=lambda h: (-bool(rx.search(h["title"])), -len(h["domains"]), h["url"]))
        links = [{k: h[k] for k in ("title", "outlet", "url")} for h in ranked[:3]]
        share = {t: sum(t in h["tickers"] for h in hits) / len(hits) for t in company_rx} if hits else {}
        if kind == "found":   # show "Neel Nanda", not "neel nanda"
            spellings = Counter(m for h in hits for m in rx.findall(h["desc"]) or rx.findall(h["title"]))
            name = spellings.most_common(1)[0][0]
        return {"name": name, **s, "outlets": outlets, "volume": volume, "stage": stage(counts, totals), "urls": {h["url"] for h in hits}, "tone": tone, "links": links,
                "co_mentions": {t: round(v, 2) for t, v in sorted(share.items(), key=lambda x: -x[1]) if v >= 0.1}}

    terms = [summarize("term", n) for n in trackers]
    for t in terms:
        t["related"] = part_of.get(t["name"], [])[:4]
        t["exposure"] = {k: {"type": e, "lean": lean(e, t["volume"], t["tone"])} for k, e in config["terms"][t["name"]]["exposure"].items()}
    new = [{**summarize("found", f["term"]), "related": f["related"][:4]} for f in found]
    companies = [summarize("company", t) for t in company_rx]
    result = {"sector": config["sector"], "start": days[-7]["date"], "end": days[-1]["date"],
              "stories": totals[-1], "stories_by_week": totals, "articles_scanned": sum(d["english_articles"] for d in days[-7:]),
              "investigate": to_investigate(terms, new, weights), "concentration": concentration(terms, weights),
              "terms": terms, "new_phrases": new, "companies": companies}
    for x in terms + new + companies:
        del x["urls"]
    return result


def hash_key(url):
    return hashlib.sha1(url.encode()).hexdigest()
