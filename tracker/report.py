"""Write the weekly digest as one self-contained HTML page."""
import datetime as dt
from html import escape
from urllib.parse import urlparse

from .market import tone_versus_price
from .scenario import cases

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
.pick{border-left:4px solid #1d2521;padding:2px 0 2px 16px;margin:20px 0}.pick h3{margin-top:0}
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


def pct(x, digits=1):
    return "n/a" if x is None else f"{x:+.{digits}f}%"


def money(x):
    return "n/a" if x is None else f"{'-' if x < 0 else ''}${abs(x) / 1e9:.1f}B"


def trend(item):
    """The last four weeks, as stories per 1,000."""
    return " → ".join(f"{h:.0f}" if h >= 10 or h == 0 else f"{h:.1f}" for h in item["history"][-4:]) + " per 1,000 stories"


def exposure_line(term, weights):
    parts = [f"{t} {weights.get(t, 0):g}% ({e['type']}, {e['lean']})" for t, e in sorted(term["exposure"].items(), key=lambda x: -weights.get(x[0], 0))]
    return f"Linked holdings: {'; '.join(parts)}." if parts else f"Named in these stories: {named(term)}."


def moved_terms(result):
    order = {"new": 0, "accelerating": 1, "fading": 2, "steady": 3}
    return sorted((t for t in result["terms"] if t["stage"] != "steady" or t["tone"]["shifted"]), key=lambda t: (order[t["stage"]], -abs(t["z"])))


def pick_block(item, config, result, number, sample):
    e, term = escape, config["terms"].get(item["name"])
    weight = next((c["weight"] for c in result["concentration"] if c["term"] == item["name"]), None)
    why = f"{item['count']} stories from {item['outlets']} outlets, {times(item['growth'])} the usual share. "
    why += "It was hardly mentioned in the previous eight weeks. " if item["stage"] == "new" else "It was already a running story and picked up this week. "
    why += f"It is linked to {weight:g}% of the {'sample ' if sample else ''}portfolio." if weight else f"Most often named alongside it: {named(item)}."
    ask = term["question"] if term else "What happened, and does it change sales, costs or rules for the companies named?"
    link = "".join(links(item["links"][:1]))
    return f"<div class='pick'><h3>{number}. <mark>{e(item['name'])}</mark> <span class='tag'>{item['stage']}</span></h3><p>{why}</p><p><strong>Check next:</strong> {e(ask)}</p>{link}</div>"


def scenario_block(name, scenario):
    e = escape
    out = [f"<h2>Revenue at risk: {e(name)}</h2>", f"<p>One quarter's revenue from {e(scenario['region'])}, under three assumptions.</p>",
           "<div class='scroll'><table><tr><th>Holding</th><th class='n'>Low</th><th class='n'>Middle</th><th class='n'>High</th></tr>"]
    for t, c in cases(scenario).items():
        out.append(f"<tr><td>{e(t)}</td>" + "".join(f"<td class='n'>${c[k]['amount']:.1f}B ({c[k]['share']:.1%})</td>" for k in ("low", "middle", "high")) + "</tr>")
    out.append(f"</table></div><p><strong>Low:</strong> only sales already identified as affected. <strong>Middle:</strong> those plus {scenario['middle_share']:.0%} of the rest. "
               f"<strong>High:</strong> all of it. {e(scenario['about_middle'])}</p><ul>")
    for t, c in scenario["companies"].items():
        refs = ", ".join(f'<a href="{e(u, quote=True)}">{e(urlparse(u).netloc.removeprefix("www."))}</a>' for u in c["sources"])
        out.append(f"<li><strong>{e(t)}</strong>, {e(c['quarter'][0].lower() + c['quarter'][1:])}: {e(c['basis'])} <small>China figure from {refs}.</small></li>")
    out.append(f"</ul><p class='note'>China figures are from articles quoting the filings, checked {day(scenario['checked'])}. Confirm them in the filings before publishing. "
               "The three companies count China differently, so the percentages are not like for like.</p>")
    return "".join(out)


def forecast_block(card):
    e = escape
    out = ["<h2>Forecasts</h2>"]
    if card["scored"]:
        out.append(f"<p>{card['scored']} scored so far. Average miss (Brier score): {card['brier']:.3f}. Zero is perfect, and always saying 50% scores 0.250.</p>")
        if card["compared"]:
            out.append(f"<p>On the {card['compared']} with a past rate to compare: you {card['yours']:.3f}, always using the past rate {card['base']:.3f}. Lower is better.</p>")
        out.append("<div class='scroll'><table><tr><th>When you said</th><th class='n'>Forecasts</th><th class='n'>Average said</th><th class='n'>Came true</th></tr>")
        for b in card["buckets"]:
            out.append(f"<tr><td>{b['from']}% to {b['to']}%</td><td class='n'>{b['n']}</td><td class='n'>{b['said']:.0f}%</td><td class='n'>{b['came_true']} of {b['n']} ({b['came_true'] / b['n']:.0%})</td></tr>")
        out.append("</table></div>")
        if card["scored"] < 20:
            out.append("<p class='note'>Fewer than 20 forecasts, so this could still be luck.</p>")
    else:
        out.append("<p>No forecasts have been scored yet.</p>")
    for title, rows in (("Needs your probability", card["need_probability"]), ("Waiting for the date", card["open"]), ("Needs an outcome", card["need_outcome"])):
        if rows:
            items = []
            for r in rows:
                said = f" You said {float(r['probability']):g}%." if r["probability"] else ""
                past = f" In the past year, similar cases came true {r['base_rate']}% of the time." if r["base_rate"] else ""
                items.append(f"<li>{e(r['question'])}{said} <small>Check on {day(r['check_on'])}.{past}</small></li>")
            out.append(f"<h3>{title}</h3><ul>{''.join(items)}</ul>")
    return "".join(out)


def render(result, weights, filings, model, config, market=None, fundamentals=None, sample=True, card=None, scenarios=None):
    e = escape
    by_name = {x["name"]: x for x in result["terms"] + result["new_phrases"]}
    out = [f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
           f"<title>{e(result['sector'])} sentiment digest, {day(result['end'])}</title><style>{CSS}</style></head><body><main>",
           f"<h1>{e(result['sector'])} sentiment digest</h1><p class='meta'>{day(result['start'])} to {day(result['end'])} · "
           f"{result['stories']:,} distinct sector stories from {result['articles_scanned']:,} English articles scanned</p>"]

    picks = result["investigate"]
    out.append("<h2>Worth investigating this week</h2>")
    out += [pick_block(by_name[n], config, result, i, sample) for i, n in enumerate(picks, 1)] or ["<p>Nothing moved enough to flag this week.</p>"]
    out.append("<p class='note'>Research prompts, not investment advice or price forecasts.</p>")

    moved = moved_terms(result)
    out.append("<h2>Stories on the move</h2><p class='note'>New: hardly seen before. Accelerating: well above usual and higher than last week. "
               "Fading: at most half its recent high. Steady: only the tone changed.</p>")
    for t in moved:
        out.append(f"<h3><mark>{e(t['name'])}</mark> <span class='tag'>{t['stage']}</span></h3>"
                   f"<p class='meta'>{trend(t)} · {t['count']} stories · tone {tone_cell(t['tone'])}</p>"
                   f"{links(t['links'])}<p class='note'>{e(exposure_line(t, weights))}</p>")
    if not moved:
        out.append("<p>No tracked term moved enough to flag.</p>")
    if result["new_phrases"]:
        out.append("<h3>Phrases nobody was tracking</h3><p class='note'>Found automatically. Being named in the same stories does not prove exposure.</p>"
                   "<div class='scroll'><table><tr><th>Phrase</th><th class='n'>Stories</th><th class='n'>Usual share</th><th>Tone</th><th>Named alongside</th></tr>")
        for p in result["new_phrases"]:
            link = p["links"][0] if p["links"] else None
            src = f'<br><a href="{e(link["url"], quote=True)}">{e(link["title"])}</a>' if link and link["url"].startswith("http") else ""
            out.append(f"<tr><td><mark>{e(p['name'])}</mark>{src}</td><td class='n'>{p['count']}</td><td class='n'>{times(p['growth'])}</td><td>{tone_cell(p['tone'])}</td><td>{named(p)}</td></tr>")
        out.append("</table></div>")

    out.append("<h2>How much of the portfolio shares one story</h2>")
    if result["concentration"]:
        out.append("<div class='scroll'><table><tr><th>Story</th><th class='n'>Weight linked</th><th class='n'>Of which negative</th><th>Holdings</th></tr>")
        for c in result["concentration"]:
            out.append(f"<tr><td>{e(c['term'])}</td><td class='n'>{c['weight']:g}%</td><td class='n'>{c['negative_weight']:g}%</td><td>{', '.join(c['holdings'])}</td></tr>")
        out.append("</table></div>")
    else:
        out.append("<p>No new or accelerating story is mapped to the holdings.</p>")
    out.append("<p class='note'>Links come from a hand-set map in the config. They are not a measure of revenue at risk."
               + (" The portfolio weights are made up for illustration." if sample else "") + "</p>")

    out += [scenario_block(n, scenarios[n]) for n in picks if n in (scenarios or {})]

    out.append("<h2>Tone and stock price</h2>")
    held = sorted(result["companies"], key=lambda c: -weights.get(c["name"], 0))
    prices = market["holdings"] if market else {}
    head = f"<th class='n'>1 week</th><th class='n'>vs {e(market['benchmark'])}</th><th class='n'>4 weeks</th><th class='n'>12 weeks</th>" if market else ""
    out.append(f"<div class='scroll'><table><tr><th>Holding</th><th class='n'>Weight</th><th class='n'>Stories</th><th>Tone</th>{head}</tr>")
    readings = []
    for c in held:
        r = prices.get(c["name"])
        cells = f"<td class='n'>{pct(r['1w']['return'])}</td><td class='n'>{pct(r['1w']['vs_sector'])}</td><td class='n'>{pct(r['4w']['return'])}</td><td class='n'>{pct(r['12w']['return'])}</td>" if r else ""
        out.append(f"<tr><td>{c['name']}</td><td class='n'>{weights.get(c['name'], 0):g}%</td><td class='n'>{c['count']}</td><td>{tone_cell(c['tone'])}</td>{cells}</tr>")
        reading = tone_versus_price(c["tone"], r["1w"] if r else None)
        if reading:
            readings.append(f"<li><strong>{c['name']}</strong>: {reading}.</li>")
    out.append("</table></div>")
    if readings:
        out.append(f"<ul>{''.join(readings)}</ul>")
    elif not any(c["tone"]["shifted"] for c in held):
        out.append("<p>No holding's tone changed by more than chance would usually produce.</p>")
    if not market:
        out.append("<p class='note'>Stock prices are left out of this copy.</p>")

    out.append("<h2>The business behind the story</h2>")
    if fundamentals:
        out.append("<div class='scroll'><table><tr><th>Holding</th><th>Quarter ended</th><th class='n'>Revenue</th><th class='n'>Year on year</th><th class='n'>Gross margin</th><th class='n'>Year ago</th><th class='n'>Free cash flow</th><th class='n'>Year ago</th></tr>")
        for c in held:
            f = fundamentals.get(c["name"])
            if not f:
                continue
            m = lambda x: "n/a" if x is None else f"{100 * x:.1f}%"
            out.append(f"<tr><td>{c['name']}</td><td>{day(f['quarter_end'])}</td><td class='n'>{money(f['now']['revenue'])}</td><td class='n'>{pct(None if f['revenue_growth'] is None else 100 * f['revenue_growth'], 0)}</td>"
                       f"<td class='n'>{m(f['now']['gross_margin'])}</td><td class='n'>{m(f['year_ago']['gross_margin'])}</td><td class='n'>{money(f['now']['free_cash_flow'])}</td><td class='n'>{money(f['year_ago']['free_cash_flow'])}</td></tr>")
        out.append("</table></div><p class='note'>From SEC filings. Free cash flow is operating cash flow minus spending on property and equipment.</p>")
    else:
        out.append("<p>Company financials were not collected for this run.</p>")
    if filings:
        out.append("<p>Filed this week:</p><ul>" + "".join(f"<li>{f['ticker']} <a href='{e(f['url'], quote=True)}'>{e(f['form'])}</a>, {day(f['date'])}{': ' + e(f['about']) if f['about'] else ''}</li>" for f in filings) + "</ul>")
    elif filings is not None:
        out.append("<p>None of the holdings filed an 8-K, 10-Q or 10-K this week.</p>")

    if card:
        out.append(forecast_block(card))

    quiet = [t["name"] for t in result["terms"] if t not in moved]
    out.append(f"<h2>How to read this</h2><p>Each term's share of sector stories is compared with its average over the previous eight weeks, so a quiet week does not look like a fall. "
               f"Tone runs from -1 to +1 and is colored only when the change is larger than chance would usually produce.</p>"
               f"<p>Copies of the same headline count once. The text is headlines and summaries, not full articles. Sentiment model: {e(model)}. News: <a href='https://www.gdeltproject.org/'>The GDELT Project</a>."
               + (" Prices: Tiingo, for personal use only. Do not share this copy." if market else "") + "</p>"
               f"<p class='note'>No notable shift: {e(', '.join(quiet))}.</p></main></body></html>")
    return "\n".join(out)
