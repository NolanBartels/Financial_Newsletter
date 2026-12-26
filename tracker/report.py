"""Write the weekly digest as one self-contained HTML page."""
import datetime as dt
from html import escape

CSS = """
:root{color-scheme:light}
body{margin:0;background:#f4f5f2;color:#1d2521;font:16px/1.55 Georgia,'Times New Roman',serif}
main{max-width:820px;margin:0 auto;padding:40px 24px 64px;background:#fff}
h1{font-size:34px;line-height:1.15;margin:0 0 6px}h2{font-size:22px;margin:44px 0 8px;border-top:2px solid #1d2521;padding-top:14px}
h3{font-size:18px;margin:26px 0 2px}p{margin:8px 0}.meta,.note,small{color:#5a655f}
.meta,.note,small,table,.tag{font-family:system-ui,-apple-system,'Segoe UI',sans-serif}.meta,.note{font-size:14px}
table{border-collapse:collapse;width:100%;font-size:14px;margin:12px 0}th{text-align:left;color:#5a655f;font-weight:600}
th,td{padding:8px 10px 8px 0;border-bottom:1px solid #dfe3dd;vertical-align:top}td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.scroll{overflow-x:auto}.tag{font-size:12.5px;padding:2px 7px;border-radius:3px;background:#e9ece7;white-space:nowrap}
.up{background:#d9ecdf;color:#14532d}.down{background:#f7dfd9;color:#7f1d1d}
mark{background:#fff0a8;padding:0 3px}ul{margin:6px 0;padding-left:20px}li{margin:4px 0}a{color:#1c4f80}
"""


def day(iso):
    d = dt.date.fromisoformat(iso)
    return f"{d:%B} {d.day}, {d.year}"


def times(g):
    return f"{g:.1f}×" if g >= 0.1 else "under 0.1×"


def signed(x):
    return "n/a" if x is None else "0.00" if abs(x) < 0.005 else f"{x:+.2f}"


def named(item):
    return ", ".join(f"{t} {v:.0%}" for t, v in list(item["co_mentions"].items())[:3]) or "none of the six"


def tone_cell(t):
    if t["tone"] is None:
        return "n/a"
    cls = " up" if t["shifted"] and t["change"] > 0 else " down" if t["shifted"] else ""
    return f'<span class="tag{cls}">{signed(t["tone"])}</span> <small>was {signed(t["base_tone"])}</small>'


def links(items):
    rows = "".join(f'<li><a href="{escape(i["url"], quote=True)}">{escape(i["title"])}</a> <small>{escape(i["outlet"])}</small></li>'
                   for i in items if i["url"].startswith(("http://", "https://")))
    return f"<ul>{rows}</ul>"


def exposure_rows(term, weights):
    rows = ""
    for ticker, e in sorted(term["exposure"].items(), key=lambda x: -weights.get(x[0], 0)):
        cls = " up" if e["lean"] in ("possible tailwind", "easing headwind") else " down" if e["lean"] == "possible headwind" else ""
        rows += f'<tr><td>{ticker}</td><td class="n">{weights.get(ticker, 0):g}%</td><td>{e["type"]}</td><td><span class="tag{cls}">{e["lean"]}</span></td></tr>'
    return rows


def shifted_terms(result):
    return [t for t in result["terms"] if t["volume"] != "steady" or t["tone"]["shifted"]]


def summary(result):
    rising = sorted((t for t in result["terms"] if t["volume"] == "rising"), key=lambda t: -t["growth"])
    parts = [f"<mark>{escape(t['name'])}</mark> took {times(t['growth'])} its usual share of coverage" for t in rising[:3]]
    text = "; ".join(parts) + "." if parts else "No tracked term rose sharply this week."
    if result["new_phrases"]:
        text += " New phrases that broke out include " + ", ".join(f"<mark>{escape(p['name'])}</mark>" for p in result["new_phrases"][:4]) + "."
    return text


def render(result, weights, filings, model, sample=True):
    e = escape
    out = [f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
           f"<title>{e(result['sector'])} sentiment digest, {day(result['end'])}</title><style>{CSS}</style></head><body><main>",
           f"<h1>{e(result['sector'])} sentiment digest</h1><p class='meta'>{day(result['start'])} to {day(result['end'])} · "
           f"{result['stories']:,} distinct sector stories from {result['articles_scanned']:,} English articles scanned</p>",
           f"<p>{summary(result)}</p>",
           "<p class='note'>Research prompts, not investment advice or price forecasts.</p>"]

    out.append("<h2>Tracked terms that shifted</h2>")
    moved = sorted(shifted_terms(result), key=lambda t: -abs(t["z"]))
    if not moved:
        out.append("<p>None of the tracked terms moved enough to flag.</p>")
    for t in moved:
        also = f" Also in these stories: {e(', '.join(t['related']))}." if t["related"] else ""
        out.append(f"<h3><mark>{e(t['name'])}</mark></h3><p class='meta'>{t['count']} stories from {t['outlets']} outlets · "
                   f"{times(t['growth'])} its usual share · tone {tone_cell(t['tone'])}</p>")
        if also:
            out.append(f"<p class='note'>{also.strip()}</p>")
        out.append(links(t["links"]))
        if t["exposure"]:
            out.append(f"<div class='scroll'><table><tr><th>Holding</th><th class='n'>Weight</th><th>Exposure</th><th>First read, to review</th></tr>{exposure_rows(t, weights)}</table></div>")
        else:
            out.append(f"<p class='note'>Named in these stories: {named(t)}.</p>")

    out.append("<h2>New phrases this week</h2><p class='note'>Found automatically, not on the tracked list. "
               "The companies are the ones named in the same stories, which does not prove exposure.</p>")
    if result["new_phrases"]:
        out.append("<div class='scroll'><table><tr><th>Phrase</th><th class='n'>Stories</th><th class='n'>Usual share</th><th>Tone</th><th>Named alongside</th></tr>")
        for p in result["new_phrases"]:
            link = p["links"][0] if p["links"] else None
            src = f'<br><a href="{e(link["url"], quote=True)}">{e(link["title"])}</a>' if link and link["url"].startswith("http") else ""
            out.append(f"<tr><td><mark>{e(p['name'])}</mark>{src}</td><td class='n'>{p['count']}</td><td class='n'>{times(p['growth'])}</td><td>{tone_cell(p['tone'])}</td><td>{named(p)}</td></tr>")
        out.append("</table></div>")
    else:
        out.append("<p>No new phrase passed the filters.</p>")

    out.append("<h2>The six holdings</h2><div class='scroll'><table><tr><th>Holding</th><th class='n'>Weight</th><th class='n'>Stories</th><th class='n'>Usual share</th><th>Tone</th></tr>")
    for c in sorted(result["companies"], key=lambda c: -weights.get(c["name"], 0)):
        out.append(f"<tr><td>{c['name']}</td><td class='n'>{weights.get(c['name'], 0):g}%</td><td class='n'>{c['count']}</td><td class='n'>{times(c['growth'])}</td><td>{tone_cell(c['tone'])}</td></tr>")
    out.append("</table></div>")
    if sample:
        out.append("<p class='note'>The portfolio weights are made up for illustration.</p>")

    out.append("<h2>What the companies filed</h2>")
    if filings is None:
        out.append("<p>SEC filings were not collected for this run.</p>")
    elif not filings:
        out.append("<p>None of the six filed an 8-K, 10-Q or 10-K this week.</p>")
    else:
        out.append("<ul>" + "".join(f"<li>{f['ticker']} <a href='{e(f['url'], quote=True)}'>{e(f['form'])}</a>, {day(f['date'])}{': ' + e(f['about']) if f['about'] else ''}</li>" for f in filings) + "</ul>")

    quiet = [t["name"] for t in result["terms"] if t not in moved]
    out.append(f"<h2>How to read this</h2><p>Each term's share of sector stories is compared with its average over the previous eight weeks, so a quiet week does not look like a fall. "
               f"A rising term needs at least 20 stories, 10 outlets and 1.5 times its usual share. Tone runs from -1 to +1 and is colored only when the change is larger than chance would usually produce.</p>"
               f"<p>Copies of the same headline count once. The text is headlines and summaries, not full articles. Sentiment model: {e(model)}. News: <a href='https://www.gdeltproject.org/'>The GDELT Project</a>.</p>"
               f"<p class='note'>No notable shift: {e(', '.join(quiet))}.</p></main></body></html>")
    return "\n".join(out)
