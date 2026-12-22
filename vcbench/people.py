"""Founders, past investors and funding history, from public professional sources only.

Names repeat, so nothing found about a person is treated as fact: papers and news
are shown as possible matches until the analyst confirms them. Home addresses,
family, social life and the like are never collected."""
import json
import re
import time
import urllib.parse
from collections import Counter

from . import http, news, papers

TITLE = re.compile(r"\b(co-?\s?founder|founder|founding|ceo|cto|coo|cso|chief \w+ officer|managing director)\b", re.I)
WORD = r"(?:[A-Z][a-z]+(?:[-'’][A-Z]?[a-z]+)*|[A-Z]\.?)"
NAME = re.compile(rf"(?:(?:Dr|Prof|Mr|Ms|Mrs)\.?\s+)?({WORD}(?:\s+{WORD}){{1,3}})")
NOT_NAMES = set("our the team about meet leadership founder founders co cofounder chief executive technology officer managing director "
                "india private limited labs advisors board company careers contact products news technologies and of".split())
MAX_FOUNDERS, MAX_INVESTORS = 5, 6


def is_name(s):
    m = NAME.fullmatch(s.strip(" ,|-–:"))
    if not m:
        return ""
    words = m.group(1).split()
    return "" if any(w.lower().strip(".") in NOT_NAMES for w in words) or all(len(w) < 3 for w in words) else m.group(1)


def find_founders(pages, headlines=()):
    """People the company's own pages name next to a founder or chief title."""
    found = {}

    def add(name, role, source):
        name = name.strip()
        if name and name.lower() not in found:
            found[name.lower()] = {"name": name, "role": role.strip(" ,|-–:")[:80], "source": source, "linkedin": ""}

    order = sorted((k for k in pages if pages[k].get("found")), key=lambda k: ("team", "about", "home").index(k) if k in ("team", "about", "home") else 9)
    for kind in order:
        pg = pages[kind]
        if kind not in ("team", "about", "home"):
            continue
        lines = [x.strip() for x in pg["text"].split("\n") if x.strip()]
        for i, line in enumerate(lines):
            if len(line) > 90 or not TITLE.search(line):
                continue
            parts = re.split(r"\s*[,|–:]\s*|\s+-\s+", line, maxsplit=1)
            if len(parts) == 2 and is_name(parts[0]):               # "Meera Rao, Co-founder"
                add(is_name(parts[0]), parts[1], pg["url"])
            elif i and is_name(lines[i - 1]):                       # name above the title
                add(is_name(lines[i - 1]), line, pg["url"])
            elif i + 1 < len(lines) and is_name(lines[i + 1]) and not (i + 2 < len(lines) and TITLE.search(lines[i + 2])):
                add(is_name(lines[i + 1]), line, pg["url"])         # name below the title
        for href, text in pg.get("hrefs", []):
            if re.match(r"https?://([a-z]+\.)?linkedin\.com/in/", href or ""):
                slug = re.sub(r"[^a-z]", "", urllib.parse.unquote(href).lower())
                for f in found.values():
                    if all(re.sub(r"[^a-z]", "", w.lower()) in slug for w in f["name"].split() if len(w) > 2):
                        f["linkedin"] = f["linkedin"] or href
    for h in headlines:
        m = re.search(r"[Ff]ounded by\s+(.+?)(?=[.;:|]|\s+(?:raises|to|for|in|has|is|which|who)\b|$)", h["headline"])
        for part in re.split(r",|\band\b", m.group(1)) if m else []:
            add(is_name(part), "Founder", h["link"])
    return list(found.values())[:MAX_FOUNDERS]


def _news(query):
    out = []
    for it in news.search(query, ttl=12):
        out.append({**it, "id": it["title"]})
    return out


def person(name, company, pages, api_key="", role=""):
    """Everything public about one person's work. Each block says how sure the match is."""
    out, problems = {"name": name}, []
    surname = name.split()[-1]
    bio = []
    for pg in pages.values():
        if pg.get("found"):
            for s in re.split(r"(?<=[.!?])\s+|\n", pg["text"]):
                s = s.strip()
                if len(bio) < 4 and 50 < len(s) < 500 and re.search(rf"\b{re.escape(surname)}\b", s) and all(s != b["text"] for b in bio):
                    bio.append({"text": s, "source": pg["url"]})
    out["bio"] = bio
    try:
        seen = []
        for it in _news(f'"{name}" "{company}"') + _news(f'"{name}" (founder OR scientist OR engineer)'):
            t = news.clean_title(it["title"])
            sure = " ".join(news.norm(company)) in " ".join(re.findall(r"[a-z0-9]+", t.lower()))
            named = all(re.search(rf"\b{re.escape(w)}\b", t) for w in ((surname,) if sure else (name.split()[0], surname)))
            if named and all(t != s["headline"] for s in seen):
                seen.append({"headline": t, "link": it["link"], "published": it["published"], "source": it["source"], "sure": sure})
        out["news"] = sorted(seen, key=lambda x: (not x["sure"], -int((x["published"] or "0").replace("-", ""))))[:8]
    except Exception as e:
        out["news"] = []
        problems.append(f"News about {name}: {e}")
    try:
        ps = papers.parse_arxiv(http.get(papers.arxiv_url(f'au:"{name}"', 10), ttl_hours=72))
        out["papers"] = [{"title": p["title"], "link": p["link"], "published": p["published"], "with": p["authors"][:4]}
                         for p in ps if any(name.lower() == a.lower() for a in p["authors"])][:6]
        if http.FETCHER is None:
            time.sleep(3)  # arXiv asks for a pause between requests
    except Exception as e:
        out["papers"] = []
        problems.append(f"Papers by {name}: {e}")
    out["scholar"] = []
    if api_key:
        try:
            q = urllib.parse.urlencode({"search": name, "per_page": 4, "api_key": api_key})
            for a in json.loads(http.get(f"https://api.openalex.org/authors?{q}", ttl_hours=168)).get("results", []):
                inst = [x["institution"]["display_name"] for x in a.get("affiliations") or [] if x.get("institution")]
                out["scholar"].append({"name": a.get("display_name") or "", "link": a.get("id") or "", "works": a.get("works_count") or 0,
                                       "cited": a.get("cited_by_count") or 0, "places": inst[:5],
                                       "topics": [t["display_name"] for t in (a.get("topics") or [])[:3]]})
        except Exception as e:
            problems.append(f"OpenAlex on {name}: {e}")
    return out, problems


def _rounds(items, wanted):
    """Read headlines as funding rounds, keeping the ones where wanted(facts) is true, whatever the sector."""
    facts = []
    for it in items:
        f = news.read(it)
        if not f["skip"] and f["company"] and wanted(f):
            facts.append(f)
    return sorted(news.cluster(facts)[0], key=lambda d: d["published"], reverse=True)


def rounds(company):
    """Every round of one company that the news names, however old."""
    want = news.norm(company)

    def same(f):
        n = news.norm(f["company"])
        return n == want or n[: len(want)] == want
    keep = ("company", "published", "amount_text", "stage", "leads", "investors", "articles")
    return [{k: d[k] for k in keep} for d in _rounds(_news(f'"{company}" (raises OR funding OR seed OR series)'), same)]


def _same_investor(a, b):
    x, y = news.norm(a), news.norm(b)
    return bool(x and y) and (x[: len(y)] == y or y[: len(x)] == x)


def investor(name, known_deals=()):
    """What an investor has backed, from headlines that name it, plus a short background if Wikipedia has one."""
    problems, found = [], []
    by_us = [d for d in known_deals if any(_same_investor(name, n) for n in d["leads"] + d["investors"])]
    try:
        found = _rounds(_news(f'"{name}" startup (raises OR backs OR led)'),
                        lambda f: any(_same_investor(name, n) for n in f["leads"] + f["investors"]))
    except Exception as e:
        problems.append(f"News about {name}: {e}")
    deals, seen = [], set()
    for d in sorted(by_us + found, key=lambda d: d["published"], reverse=True):
        k = " ".join(news.norm(d["company"]))
        if k not in seen:
            seen.add(k)
            deals.append({"company": d["company"], "published": d["published"], "amount": d["amount_text"], "stage": d["stage"],
                          "sectors": d["sectors"], "led": any(_same_investor(name, n) for n in d["leads"]),
                          "with": [n for n in d["leads"] + d["investors"] if not _same_investor(name, n)],
                          "link": d["articles"][0]["link"]})
    about = None
    try:
        q = urllib.parse.urlencode({"action": "query", "prop": "extracts|info", "inprop": "url", "exintro": 1, "explaintext": 1, "redirects": 1,
                                    "titles": name, "format": "json"})
        for pg in json.loads(http.get(f"https://en.wikipedia.org/w/api.php?{q}", ttl_hours=168)).get("query", {}).get("pages", {}).values():
            text = " ".join((pg.get("extract") or "").split())
            if re.search(r"\b(venture|invest\w*|private equity|fund|accelerator)\b", text[:600], re.I):  # else a namesake
                about = {"text": text[:600] + ("…" if len(text) > 600 else ""), "link": pg.get("fullurl", "")}
    except Exception as e:
        problems.append(f"Wikipedia on {name}: {e}")
    count = lambda xs: Counter(xs).most_common(5)
    return {"name": name, "about": about, "deals": deals[:25], "sectors": count(s for d in deals for s in d["sectors"]),
            "stages": count(d["stage"] for d in deals if d["stage"]), "partners": count(n for d in deals for n in d["with"])}, problems


def links_for_person(name, company):
    q = urllib.parse.quote
    return [{"label": "LinkedIn", "url": f"https://www.linkedin.com/search/results/people/?keywords={q(name + ' ' + company)}"},
            {"label": "Google Scholar", "url": f"https://scholar.google.com/scholar?q={q(chr(34) + name + chr(34))}"},
            {"label": "Patents", "url": f"https://patents.google.com/?inventor={q(name)}"},
            {"label": "Web", "url": f"https://www.google.com/search?q={q(chr(34) + name + chr(34) + ' ' + company)}"}]
