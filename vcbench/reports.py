"""The documents a partner reads: investment memo, founder questions, Monday brief.
Each returns (title, subtitle, html). docs.py turns that into a page or a Word file."""
import csv
import io
import math
import re
from datetime import date, timedelta
from html import escape as e

from . import docs, market, news
from .store import MEMO_SECTIONS, PIPELINE


def nice(d):
    try:
        x = date.fromisoformat(d[:10])
        return f"{x.day} {x:%b %Y}"
    except (TypeError, ValueError):
        return d or ""


def byline(s, what):
    return ", ".join(x for x in (what, s["firm"], s["analyst"] and f"prepared by {s['analyst']}", nice(date.today().isoformat())) if x)


def footer(s):
    return f"{s['firm']}: confidential" if s["firm"] else "Confidential"


def _table(head, rows):
    return ("<table><tr>" + "".join(f"<th>{e(h)}</th>" for h in head) + "</tr>"
            + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "</table>")


def _bullets(items):
    return "<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>" if items else ""


def _linked(text):
    """Evidence text with its web addresses shown as short links. Google News addresses run to 500 characters."""
    out = ""
    for i, x in enumerate(re.split(r"(https?://[^\s)]*[^\s).,])", text)):
        host = re.sub(r"^https?://(www\.)?", "", x).split("/")[0]
        out += f'<a href="{e(x, quote=True)}">{"article" if host == "news.google.com" else e(host)}</a>' if i % 2 else e(x)
    return out


PARAM = {"count": "number of buyers", "acv": "price per year", "reachable": "reachable share", "share_5y": "5-year market share"}


def market_html(c):
    a = market.analyse(c["market"]) if c.get("market") else None
    if not a or not a["cases"]:
        return ""
    cur, f = a["inputs"]["currency"], market.fmt
    h = _table(["Case", "All buyers (TAM)", "Reachable (SAM)", "5-year revenue (SOM)"],
               [[k.capitalize()] + [e(f(a["cases"][k][m], cur)) for m in ("tam", "sam", "som")] for k in market.SCEN])
    if a["sensitivity"]:
        x = a["sensitivity"][0]
        h += (f"<p>The assumption that matters most is <strong>{PARAM[x['param']]}</strong> for {e(x['segment'])}: it moves "
              f"5-year revenue between {e(f(x['low'], cur))} and {e(f(x['high'], cur))}.</p>")
    w = a["must_be_true"]
    if w and w["share_of_reachable"] is not None:
        h += (f"<p>Reaching {e(f(w['target_arr'], cur))} a year needs about {math.ceil(w['customers_needed']):,} customers, "
              f"{w['share_of_reachable']:.0%} of the {w['reachable_customers']:,.0f} reachable ones.</p>")
    src = [f"{e(s['name'])}: {e(s['source']) if s['source'] else '<strong>no source given</strong>'}" for s in a["inputs"]["segments"]]
    return h + "<p>Sources for the inputs, which are the analyst's assumptions:</p>" + _bullets(src)


def _evidence(c, areas):
    out = []
    for k in c["checks"]:
        if k["area"] not in areas or k["status"] == "not relevant":
            continue
        found = [x for x in k["evidence"] if k["label"] in ("company claim", "third party")]
        said = k.get("answers", [])
        if found or said or k["comment"] or k["status"] != "open":
            state = {"verified": "Verified by us", "concern": "Concern", "found": k["label"].capitalize() if found else "Found, not checked"}.get(k["status"], k["label"].capitalize())
            out.append(f"<strong>{e(state)}.</strong> {e(k['question'])}" + (f" <em>{e(k['comment'])}</em>" if k["comment"] else "")
                       + _bullets([_linked(x) for x in found] + [f"{e(a['by'])} told us: {e(a['text'])}" for a in said]))
    return ("<p><strong>Evidence on file</strong></p>" + _bullets(out)) if out else ""


def _founders(c):
    """Only what the analyst has written up. Unconfirmed matches stay out of the memo."""
    known = [f for f in c.get("founders_list", []) if f.get("background") and c["states"].get(f"founder:{f['name']}") != "draft"]
    return ("<p><strong>Background confirmed by us</strong></p>" + _bullets(
        [f"<strong>{e(f['name'])}</strong>{', ' + e(f['role']) if f['role'] else ''}: {e(f['background'])}" for f in known])) if known else ""


def memo(c, s):
    rows = [(k, e(v)) for k, v in (("Sector", c["sector"]), ("Round", c["round"]), ("Raising", c["raising"]), ("Lead", c["lead"]),
            ("Based in", c["hq"]), ("Founders", c["founders"]), ("Website", c["url"]), ("Stage in our pipeline", c["pipeline"])) if v]
    h = _table(["Fact", "Detail"], rows)
    hist = sorted(c.get("people", {}).get("rounds", []) + c.get("own_rounds", []), key=lambda r: r["published"], reverse=True)
    if hist:
        h += "<h2>Funding history</h2>" + _table(["Date", "Round", "Lead", "Other investors", "Source"], [
            [nice(r["published"]), e(" ".join(x for x in (r["amount_text"], r["stage"]) if x) or "Not reported"), e(", ".join(r["leads"]) or "Not reported"),
             e(", ".join(r["investors"])), f'<a href="{e(r["articles"][0]["link"], quote=True)}">News</a>' if r["articles"] and r["articles"][0]["link"] else "Added by us"]
            for r in hist])
    if c["one_liner"]:
        h = f"<p><strong>{e(c['one_liner'])}</strong></p>" + h
    auto = {"market": market_html(c), "traction": _evidence(c, ("Traction", "Funding")), "team": _founders(c) + _evidence(c, ("Team",)),
            "technology": _evidence(c, ("Technology", "IP")),
            "risks": _evidence(c, ("Regulatory", "Supply chain", "Unit economics", "Competition", "Risk"))}
    rep = c.get("report") or {}
    if rep:
        left = sum(c["states"].get(f"memo:{k}") == "draft" for k, _, _ in MEMO_SECTIONS)
        how = "Claude, from web searches and public pages" if rep["by"] == "Claude" else "the portal, from public pages and headlines"
        h = f"<p><em>First draft written by {how}, {nice(rep['at'])}. " + (
            f"{left} of {len(MEMO_SECTIONS)} sections have not been checked by a person, and are marked Draft.</em></p>" if left else "Every section has been checked by a person.</em></p>") + h
    for key, title, hint in MEMO_SECTIONS:
        if c["states"].get(f"memo:{key}") == "draft":
            title += " (draft)"
        mine = c["memo"].get(key)
        h += f"<h1>{e(title)}</h1>" + (mine or f"<p><strong>[Not written yet]</strong> <em>{e(hint)}</em></p>") + auto.get(key, "")
        if key == "needs":
            h += _bullets([e(k["question"]) for k in c["checks"] if k["status"] == "concern" and e(k["question"]) not in (mine or "")])
    ask = [k["question"] for k in sorted(c["checks"], key=lambda k: k["origin"] == "evidence") if k["status"] in ("open", "concern") and k["label"] != "your judgement"]
    if ask:
        h += "<h1>Questions for the founders</h1>" + _bullets([e(q) for q in ask[:12]])
    backers = list((c.get("people", {}).get("investors") or {}).values())
    if backers:
        h += "<h1>Past investors</h1>" + _bullets([f"<strong>{e(v['name'])}</strong>: " + (
            f"{len(v['deals'])} round{'' if len(v['deals']) == 1 else 's'} found in the news" + (f", mostly {e(', '.join(x for x, _ in v['sectors'][:3]))}" if v["sectors"] else "") if v["deals"] else "no other rounds found in the news")
            for v in backers])
    if rep.get("missing"):
        h += "<h1>What could not be found</h1>" + _bullets([e(x) for x in rep["missing"]])
    if rep.get("sources"):
        h += "<h1>Sources</h1><ol>" + "".join(f"<li>{_link(x['url'], x['title'])}</li>" for x in rep["sources"]) + "</ol>"
    h += "<p><em>“Company claim” means the company said it and nobody has verified it.</em></p>"
    return f"{c['name']}: investment report", byline(s, "Investment report"), h


def prep(c, s):
    """One page to read in the five minutes before a call."""
    h = f"<p><strong>{e(c['one_liner'] or 'No one-line description yet.')}</strong></p>"
    facts = [x for x in (c["sector"], " ".join(y for y in (c["raising"], c["round"]) if y), c["hq"], f"stage: {c['pipeline']}") if x]
    h += f"<p>{e(', '.join(facts))}</p><h1>Who you are meeting</h1>"
    h += _bullets([f"<strong>{e(f['name'])}</strong>{', ' + e(f['role']) if f['role'] else ''}. {e(f['background'])} {'<em>Not confirmed yet.</em>' if c['states'].get('founder:' + f['name']) == 'draft' or not f['background'] else ''}"
                   for f in c.get("founders_list", [])]) or "<p>No founders recorded.</p>"
    ask = [k for k in c["checks"] if k["status"] in ("concern", "open", "found") and k["label"] != "your judgement"]
    ask.sort(key=lambda k: (k["status"] != "concern", bool(k.get("answers")), k["origin"] == "evidence"))  # what the web already answers comes last
    h += "<h1>Ask these</h1><ol>" + "".join(
        f"<li>{e(k['question'])}" + (f" <em>Our worry: {e(k['comment'])}</em>" if k["status"] == "concern" and k["comment"] else "")
        + (f" <em>They wrote: {e(k['answers'][-1]['text'][:200])}</em>" if k.get("answers") else "") + "</li>" for k in ask[:8]) + "</ol>"
    claims = [x for k in c["checks"] if k["label"] == "company claim" and k["status"] in ("open", "found") for x in k["evidence"]]
    if claims:
        h += "<h1>They say this, and nobody has checked it</h1>" + _bullets([_linked(x) for x in claims[:5]])
    done = [k for k in c["checks"] if k["status"] == "verified"]
    if done:
        h += "<h1>Already verified, so do not ask again</h1>" + _bullets([e(k["question"]) + (f" <em>{e(k['comment'])}</em>" if k["comment"] else "") for k in done[:8]])
    if c["notes"]:
        h += "<h1>Last time</h1>" + "".join(f"<p><strong>{e(n['title'])}</strong>, {nice(n['created'])}. {e(docs.text_of(n['html'])[:420])}</p>" for n in c["notes"][:2])
    news_ = [m for m in c.get("coverage", [])][:4]
    if news_:
        h += "<h1>In the news lately</h1>" + _bullets([_link(m["link"], m["headline"]) + f" ({nice(m['published'])})" for m in news_])
    if c["tasks"]:
        h += "<h1>What we owe</h1>" + (_bullets([e(t["title"]) for t in c["tasks"] if not t["done"]]) or "<p>Nothing open.</p>")
    return f"Before you meet {c['name']}", byline(s, "Prep sheet"), h


def _link(url, text):
    return f'<a href="{e(url, quote=True)}">{e(text)}</a>' if url else e(text)


def questions(c, s):
    h, areas = "", []
    todo = [k for k in c["checks"] if k["status"] in ("open", "concern") and k["label"] != "your judgement"]
    for k in todo:
        if k["area"] not in areas:
            areas.append(k["area"])
    for a in areas:
        h += f"<h2>{e(a)}</h2><ol>" + "".join(f"<li>{e(k['question'])}</li>" for k in todo if k["area"] == a) + "</ol>"
    return f"Questions for {c['name']}", byline(s, "Diligence questions"), h or "<p>Every question is closed.</p>"


def note(c, n, s):
    return n["title"], ", ".join(x for x in (n["kind"], c["name"], s["firm"], nice(n["created"])) if x), n["html"]


def brief(st):
    s, (deals, _), comp = st.settings(), st.deals(), st.companies()
    since = (date.today() - timedelta(days=7)).isoformat()
    week = [d for d in deals if d["published"] >= since and not d["hidden"]]
    h = "<h1>New rounds this week</h1>"
    h += _table(["Company", "Round", "Sector", "Investors", "Fit"], [
        [f'<a href="{e(d["articles"][0]["link"], quote=True)}">{e(d["company"])}</a>' if d["articles"][0]["link"] else e(d["company"]),
         e(" ".join(x for x in (d["amount_text"], d["stage"]) if x) or "Not reported"), e(", ".join(d["sectors"])),
         e(", ".join(d["leads"] or d["investors"]) or "Not reported"), e(d["fit"]["level"].capitalize() or "Not rated")] for d in week[:15]]) \
        if week else "<p>No new rounds were found this week.</p>"
    if len(week) > 15:
        h += f"<p>{len(week) - 15} more are in the portal.</p>"
    again = st.second_look(deals)
    if again:
        h += "<h1>Worth a second look</h1><p>We passed on these, and they have been in funding news since.</p>" + _bullets(
            [f"<strong>{e(x['company'])}</strong>: {_link(x['link'], x['headline'])}. We passed because: {e(x['reason'])}" for x in again])
    said = st.coverage(7)
    if said:
        h += "<h1>News about our companies</h1>" + _bullets([f'<strong>{e(m["company"])}</strong>: ' + (f'<a href="{e(m["link"], quote=True)}">{e(m["headline"])}</a>'
                                                            if m["link"] else e(m["headline"])) for m in said])
    h += "<h1>Our pipeline</h1>"
    live = [c for c in comp if c["pipeline"] not in ("Invested", "Passed")]
    live.sort(key=lambda c: -PIPELINE.index(c["pipeline"]))
    h += _table(["Company", "Stage", "Owner", "Next step", "Concerns"], [
        [e(c["name"]), e(c["pipeline"]), e(c["owner"] or "Nobody yet"), e(c["next"]),
         str(c["concerns"])] for c in live]) if live else "<p>No companies in the pipeline.</p>"
    passed = [c for c in comp if c["pipeline"] == "Passed" and c["updated"][:10] >= since]
    if passed:
        h += "<h2>Passed this week</h2>" + _bullets([f"{e(c['name'])}: {e(c['pass_reason'] or 'no reason recorded')}" for c in passed])
    tasks = st.tasks()
    if tasks:
        h += "<h1>To do</h1>" + _bullets([e(t["title"]) + (f" ({e(t['company'])})" if t["company"] else "")
                                         + (f", due {nice(t['due'])}" if t["due"] else "") for t in tasks[:20]])
    alerts = [(c["name"], a) for c in st.portfolio() for a in c["alerts"]]
    if alerts:
        h += "<h1>Portfolio alerts</h1>" + _bullets([f"<strong>{e(n)}</strong>: {e(a)}" for n, a in alerts])
    return "Partner meeting brief", byline(s, "Deal flow, pipeline and portfolio"), h


def _csv(head, rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(head)
    for r in rows:  # a leading = + - @ would run as a formula in Excel
        w.writerow(["'" + x if isinstance(x, str) and x[:1] in "=+-@\t\r" and x else x for x in r])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")  # the mark makes Excel show ₹ correctly


def deals_csv(st):
    return _csv(["Company", "Date", "Amount", "Approx USD", "Stage", "Sectors", "Lead", "Other investors", "Articles", "Link"],
                [[d["company"], d["published"], d["amount_text"], round(d["usd"]) if d["usd"] else "", d["stage"], ", ".join(d["sectors"]),
                  ", ".join(d["leads"]), ", ".join(d["investors"]), len(d["articles"]), d["articles"][0]["link"]]
                 for d in st.deals()[0] if not d["hidden"]])


def pipeline_csv(st):
    keys = ["name", "pipeline", "priority", "sector", "round", "raising", "owner", "url", "founders", "hq", "checks_done", "checks_total",
            "concerns", "pass_reason", "created", "updated"]
    return _csv([k.replace("_", " ").capitalize() for k in keys], [[c[k] for k in keys] for c in st.companies()])
