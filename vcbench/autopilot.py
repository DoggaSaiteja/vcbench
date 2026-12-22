"""Does the work on a company by itself: finds the website, researches it, fills in every
part and writes the report. A person then reads it and corrects what is wrong.

Without a Claude key the draft is put together by rules from what was found, and says plainly
what was not. With a key, Claude also searches the web and writes it (see ai.py)."""
import re
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from html import escape as e

from . import ai, dossier, http, market, news
from .store import MEMO_SECTIONS

SALE = re.compile(r"domain (is |may be )?for sale|buy this domain|parked (free|domain)|coming soon to this domain", re.I)


# ---------- finding the website ----------

def _right_site(name, sector, headline, url):
    """Does this page belong to this company? The name must be there, and something else must agree."""
    try:
        page = dossier.parse_page(http.get(url, timeout=10, ttl_hours=72))
    except Exception:
        return None
    text = page["text"]
    plain = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    if len(text) < 80 or SALE.search(text[:3000]) or plain("".join(news.norm(name))) not in plain(page["title"] + " ".join(page["headings"]) + text[:4000]):
        return None
    points = bool(sector in news.SECTOR_RX and news.SECTOR_RX[sector].search(text)) + bool(news.INDIA.search(text)) + bool(dossier.CITY.search(text))
    words = {w for w in re.findall(r"[a-z]{6,}", headline.lower())} - set(re.findall(r"[a-z]+", name.lower())) - {"raises", "crore", "million", "funding", "startup", "series"}
    points += any(w in text.lower() for w in words)
    return points


def find_site(name, sector="", headline="", article=""):
    """Links in the source article first, then the usual addresses. Returns '' unless the page checks out."""
    raw, joined, dashed = name.lower().strip(), "".join(news.norm(name)), "-".join(news.norm(name))
    tries = []
    if article and "news.google.com" not in article:
        try:
            for h, _ in dossier.parse_page(http.get(article, ttl_hours=72))["hrefs"]:
                host = urllib.parse.urlparse(h or "").netloc.lower().replace("www.", "")
                if host and joined[:12] in re.sub(r"[^a-z0-9]", "", host):
                    tries.append(f"https://{host}")
        except Exception:
            pass
    if re.fullmatch(r"[a-z0-9-]+\.[a-z]{2,8}", raw):  # the name is itself an address, like Ripik.ai
        tries.append(f"https://{raw}")
    tries += [f"https://{joined}{t}" for t in (".com", ".in", ".ai", ".co.in", ".io", ".co", ".tech", ".space", ".energy")]
    if dashed != joined:
        tries.append(f"https://{dashed}.com")
    tries = list(dict.fromkeys(tries))
    with ThreadPoolExecutor(5) as pool:
        points = list(pool.map(lambda u: _right_site(name, sector, headline, u), tries))
    best = max(range(len(tries)), key=lambda i: (points[i] or 0, -i), default=None)
    return tries[best] if best is not None and points[best] else ""


# ---------- the draft written by rules ----------

def market_headlines(sector):
    """Market sizes that news headlines quote for this sector. Quoted, never adopted."""
    if not sector or sector == news.OTHER:
        return []
    word = sector.split(" & ")[0].lower()
    out = []
    for it in news.search(f'India {word} market (billion OR crore)', 365, ttl=72):
        t = news.clean_title(it["title"])
        if re.search(r"\bmarket\b", t, re.I) and re.search(r"\b(billion|bn|lakh crore|trillion|crore)\b", t, re.I) and re.search(word.rstrip("s"), t, re.I) \
                and not news.VERB.search(t) and all(t != x["text"] for x in out):
            out.append({"text": t, "link": it["link"], "published": it["published"]})
    return out[:4]


def _link(url, text):
    return f'<a href="{e(url, quote=True)}">{e(text)}</a>' if str(url).startswith(("http://", "https://")) else e(text)


def _ul(xs):
    return "<ul>" + "".join(f"<li>{x}</li>" for x in xs) + "</ul>" if xs else ""


def by_rules(c, deals=(), level="", facts=()):
    """A draft from what is already stored about the company. Pure: no internet, no saving."""
    ev, P = c.get("evidence") or {}, c.get("people") or {}
    home, claims = (ev.get("pages") or {}).get("home", {}), ev.get("claims") or {}
    said = lambda *kinds: list(dict.fromkeys(f'“{e(x["sentence"])}” ({_link(x["source"], "their website")})' for k in kinds for x in claims.get(k, [])))
    names, found = c.get("founders_list", []), P.get("found") or {}
    rounds = sorted(P.get("rounds", []) + c.get("own_rounds", []), key=lambda r: r["published"], reverse=True)
    investors = list(dict.fromkeys(n for r in rounds for n in r["leads"] + r["investors"])) or [x.strip() for x in c["lead"].split(",") if x.strip()]
    text = " ".join([home.get("meta") or "", *home.get("headings", [])])

    one = c["one_liner"] or (home.get("meta") or "").strip()
    if not one:
        titles = [n["headline"] for n in ev.get("news", [])] + [a["title"] for d in deals if d.get("company_id") == c["id"] for a in d["articles"]]
        m = next((m for m in (re.search(r"\b(?:to|for)\s+((?!raise)[a-z][^,;|]{12,110})", t) for t in titles) if m), None)
        one = f"Raising money to {m.group(1)}" if m else ""
    one = one if len(one) <= 220 else one[:one.rfind(" ", 0, 217)] + "…"
    city = c["hq"] or next((m.group(1) for m in [dossier.CITY.search(" ".join([ev.get("city") or "", text, *(b["text"] for p in found.values() for b in p["bio"]),
                                                                    *(n["headline"] for n in ev.get("news", []))]))] if m), "")
    founders = []
    for f in names:
        x = found.get(f["name"], {})
        bio = " ".join(b["text"] for b in x.get("bio", [])[:2])
        more = [f"{a['works']} papers under this name, at {', '.join(a['places'][:2]) or 'an unknown institution'}" for a in x.get("scholar", [])[:1]] \
            or ([f"{len(x['papers'])} papers on arXiv under this name"] if x.get("papers") else [])
        founders.append({**f, "background": " ".join(y for y in (bio, *(m + " (may be a namesake)." for m in more)) if y)})

    since = (date.today() - timedelta(days=90)).isoformat()
    peers = [d for d in deals if c["sector"] in d["sectors"] and c["sector"] != news.OTHER and d.get("company_id") != c["id"] and d["published"] >= since]
    peer_text = ", ".join(e(d["company"]) + (f" ({e(d['amount_text'])})" if d["amount_text"] else "") for d in peers[:5])
    customers, tech, certs = said("customers or pilots", "traction numbers"), said("patents or IP", "research"), said("certifications or compliance")
    papers = sum(len(found.get(f["name"], {}).get("papers", [])) for f in names)
    code = ev.get("github") or []
    roles = ev.get("open_roles_estimate")
    gaps = [x for ok, x in ((customers, "no named customers or pilots"), (tech, "no patents or published research"), (names, "no founders named on the website"),
                            (home.get("found"), "no website that could be read"), (rounds or investors, "no earlier funding rounds")) if not ok]

    good = [x for ok, x in (
        (level == "strong", "It matches everything you said you look for."),
        (investors, f"Other investors have already put money in: {e(', '.join(investors[:4]))}."),
        (customers, f"It says it has customers or pilots: {customers[0] if customers else ''}"),
        (tech, f"It claims protected or published technology: {tech[0] if tech else ''}"),
        (len(rounds) > 1, f"It has raised {len(rounds)} rounds that made the news, so earlier investors saw enough for more to follow."),
        (roles, f"It appears to be hiring, with about {roles} open roles."),
        (len(peers) >= 3, f"Money is moving in this field: {len(peers)} other {e(c['sector'])} startups raised in the last 90 days.")) if ok]
    bad = [x for ok, x in (
        (level == "weak", "It does not match most of what you look for."),
        (not customers, "Nobody is publicly named as a customer or pilot."),
        (customers, "The customers are the company's own claim. No outside source confirms them."),
        (not tech, "Nothing public shows the technology is protected or hard to copy."),
        (not any(f["background"] for f in founders), "The founders' backgrounds could not be found."),
        (len(peers) >= 3, f"The field is crowded. Recent raises: {peer_text}."),
        (not home.get("found"), "Its website could not be read, which limits everything here.")) if ok]
    idea = ("<strong>Suggestion: take a first meeting.</strong>" if level == "strong" or (customers and level != "weak") else
            "<strong>Suggestion: low priority.</strong>" if level == "weak" else "<strong>Suggestion: worth a closer look.</strong>")
    open_q = [k["question"] for k in c["checks"] if k["status"] in ("open", "concern") and k["origin"] != "evidence" and k["label"] != "your judgement"]
    memo = {
        "recommendation": f"<p>{idea} {good[0] if good else 'Little is public yet.'}</p><p>The main doubt: {bad[0][0].lower() + bad[0][1:] if bad else 'none found yet, which usually means nobody has looked hard enough.'}</p>",
        "what_it_does": (f"<p>{e(one)}</p>" if one else "") + _ul([e(h) for h in home.get("headings", [])[:4]]),
        "why_now": (f"<p>{len(peers)} other {e(c['sector'])} startups raised money in the last 90 days: {peer_text}.</p>" if peers else "")
                   + ("<p>What the news says about the market:</p>" + _ul([_link(f["link"], f["text"]) for f in facts]) if facts else ""),
        "technology": _ul(tech) + (f"<p>{papers} arXiv {'paper carries' if papers == 1 else 'papers carry'} a founder's name. Check they are the same people.</p>" if papers else "")
                      + (f"<p>{len(code)} public code repositories.</p>" if code else "") or "<p>Nothing public about patents, papers or code.</p>",
        "market": ("<p>Figures quoted in headlines. They are other people's numbers, so check who counted and how.</p>" + _ul([_link(f["link"], f["text"]) for f in facts]) if facts
                   else "<p>No sourced market figure was found. Count the buyers yourself in the Market tab.</p>"),
        "traction": _ul(customers) + (f"<p>About {roles} job openings on its site.</p>" if roles else "") + ("" if customers else "<p>No customers, pilots or revenue are public.</p>"),
        "team": _ul([f"<strong>{e(f['name'])}</strong>{', ' + e(f['role']) if f['role'] else ''}. {e(f['background']) or 'Background not found.'}" for f in founders])
                or "<p>No founders were found on the website or in the news.</p>",
        "risks": _ul(bad[:4] + ([f"Certifications are claimed but not checked: {certs[0]}"] if certs else [])),
        "terms": f"<p>{e(' '.join(x for x in (c['raising'], c['round']) if x) or (' '.join(x for x in (rounds[0]['amount_text'], rounds[0]['stage']) if x) if rounds else '')) or 'Amount not reported'}. Investors named: {e(', '.join(investors)) or 'none'}.</p>"
                 + (_ul([e(f"{r['published']}: {' '.join(x for x in (r['amount_text'], r['stage']) if x) or 'amount not reported'}, {', '.join(r['leads'] + r['investors']) or 'investors not reported'}") for r in rounds]) if rounds else "")
                 + "<p>The price and ownership on offer are not public. Ask.</p>",
        "needs": _ul([e(q) for q in open_q[:6]]),
        "case_for": _ul(good) or "<p>Nothing public speaks for it yet.</p>",
        "case_against": _ul(bad) or "<p>Nothing found yet.</p>",
    }
    answers = {}
    if peers:
        q = next((k["question"] for k in c["checks"] if k["area"] == "Competition"), None)
        if q:
            answers[q] = "Other startups in the field that raised lately: " + ", ".join(d["company"] for d in peers[:5]) + ". Not confirmed as rivals."
    return {"by": "rules", "fields": {"one_liner": one, "hq": city}, "founders": founders, "answers": answers, "market": None, "memo": memo, "facts": list(facts),
            "sources": [], "missing": [g[0].upper() + g[1:] for g in gaps]}


# ---------- the draft written by Claude ----------

def material(c, want, notes):
    """What Claude is given: only what the portal holds about this one company."""
    ev, P = c.get("evidence") or {}, c.get("people") or {}
    L = [f"Company: {c['name']}", f"Website: {c['url'] or 'not known'}", f"Sector: {c['sector']}", f"Latest round: {c['raising']} {c['round']}, investors: {c['lead'] or 'not known'}",
         f"Source article: {c['source_link']}"]
    L += [f"Founder named on the website: {f['name']}, {f['role']}" for f in c.get("founders_list", [])]
    L += [f"Website says ({k}): {x['sentence']} ({x['source']})" for k, xs in (ev.get("claims") or {}).items() for x in xs]
    L += [f"Round in the news: {r['published']} {r['amount_text']} {r['stage']} {', '.join(r['leads'] + r['investors'])}" for r in P.get("rounds", [])]
    L += [f"Headline: {n['headline']} ({n['published']})" for n in ev.get("news", [])[:10]]
    if want:
        L.append(f"The analyst looks for: {want}")
    if notes:
        from .docs import text_of
        L += [f"Our note, {n['kind']}: {n['title']}. {text_of(n['html'])[:3000]}" for n in c["notes"][:6]]
        L += [f"{a['by']} told us, on '{k['question']}': {a['text']}" for k in c["checks"] for a in k.get("answers", [])]
        L += [f"We checked '{k['question']}': {k['status']}. {k['comment']}" for k in c["checks"] if k["status"] in ("verified", "concern")]
    return "\n".join(L)[:40_000]


def by_claude(c, key, want="", notes=True, say=lambda m: None):
    m = material(c, want, notes)
    findings, sources = ai.research(m, key, say)
    r = ai.write(m, findings, sources, [k["question"] for k in c["checks"] if k["label"] != "your judgement"], MEMO_SECTIONS, key, say)
    plain = lambda t: re.sub(r"\s*\[\d{1,3}\]", "", str(t)).strip()
    model = None
    if r["market"]["segments"]:
        scale = lambda x, by=1: {k: x[k] / by for k in ("low", "base", "high")}
        try:
            model = market.clean({"name": c["name"], "currency": r["market"]["currency"], "segments": [
                {"name": plain(s["name"]), "source": plain(s["source"]), "count": scale(s["buyers"]), "acv": scale(s["price_per_year"]),
                 "reachable": scale(s["reachable_percent"], 100), "share_5y": scale(s["share_percent"], 100)} for s in r["market"]["segments"][:4]]})
        except ValueError:
            model = None  # numbers that do not add up are left out, not repaired
    site = plain(r["website"])
    rounds = []
    for x in r["rounds"][:12]:
        if re.fullmatch(r"\d{4}-\d\d-\d\d", x["date"]):
            url = x["source"] if any(x["source"] == s["url"] for s in sources) else ""
            rounds.append({"company": c["name"], "published": x["date"], "amount_text": plain(x["amount"])[:40], "stage": plain(x["stage"])[:20], "leads": [plain(n) for n in x["leads"]],
                           "investors": [plain(n) for n in x["investors"]], "articles": [{"title": "Source", "link": url, "source": "", "published": x["date"], "id": ""}] if url else []})
    asked = {k["question"] for k in c["checks"]}
    return {"by": "Claude", "fields": {"one_liner": plain(r["one_liner"])[:220], "hq": plain(r["based_in"])[:80],
                                       "url": site if re.match(r"https?://[\w.-]+", site) else ""},
            "founders": [{"name": plain(f["name"])[:80], "role": plain(f["role"])[:80], "background": plain(f["background"])[:3000], "linkedin": "", "source": ""} for f in r["founders"][:6] if plain(f["name"])],
            "rounds": rounds, "answers": {a["question"]: plain(a["answer"])[:2500] for a in r["answers"] if a["question"] in asked and a["answer"].strip()},
            "market": model, "memo": {k: ai.to_html(v, sources) for k, v in r["sections"].items() if v.strip()}, "facts": [], "sources": sources,
            "missing": [plain(x)[:200] for x in r["not_found"][:12]]}


# ---------- all of it ----------

def run(store, cid, say=lambda m: None):
    """Research one company from start to finish and save the draft."""
    s, c = store.settings(), store.company(cid, light=True)
    deals = store.deals()[0]
    mine = next((d for d in deals if d["company_id"] == cid), None)
    problems = []
    if not c["url"]:
        say("Looking for its website")
        site = find_site(c["name"], c["sector"], mine["articles"][-1]["title"] if mine else "", c["source_link"])
        if site:
            store.apply_draft(cid, {"fields": {"url": site}})
            c = store.company(cid, light=True)

    def look():
        d, found, founders = dossier.research(c, s["openalex_key"], deals, say)
        store.save_evidence(cid, d, dossier.checklist(d))
        store.save_people(cid, found, founders)
        return d, found
    d, found = look()
    problems += found["problems"]
    say("Looking for market figures")
    try:
        facts = market_headlines(c["sector"])
    except Exception as err:
        facts = []
        problems.append(f"Market news: {err}")
    c = store.company(cid, light=True)
    draft = by_rules(c, deals, mine["fit"]["level"] if mine else "", facts)
    key = store.ai_key()
    if key:
        try:
            w = store.want()
            want = ", ".join([*w["sectors"], *w["stages"]]) + (f", rounds from {w['min'] or 0:,.0f} to {w['max'] or 'any'} US dollars" if w["min"] or w["max"] else "")
            smart = by_claude(c, key, want.strip(", "), s["ai_notes"], say)
            draft = {**draft, **smart, "facts": facts, "fields": {k: smart["fields"].get(k) or draft["fields"].get(k, "") for k in ("one_liner", "hq", "url")},
                     "founders": smart["founders"] or draft["founders"], "answers": {**draft["answers"], **smart["answers"]}, "memo": {**draft["memo"], **smart["memo"]}}
        except ai.AIError as err:
            problems.insert(0, f"{str(err)[0].upper()}{str(err)[1:]}. The draft below was written without it")
    say("Writing the report")
    store.apply_draft(cid, {**draft, "problems": problems, "at": True})
    c = store.company(cid)
    if c["pipeline"] == "New" and c["playbook"]["ready_for"] == "Screening":
        store.move(cid, "Screening")
    return {"site": d["pages"]["home"]["found"], "why": d["pages"]["home"].get("why", ""), "problems": problems, "by": draft["by"],
            "founders": len(c.get("founders_list", [])), "rounds": len(c.get("people", {}).get("rounds", [])), "investors": len(found["investors"])}
