"""Technical signals from research: recent arXiv papers, recurring authors, and
a quarterly trend of how many papers appear on a topic."""
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import date

from . import http

NS = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom",
      "o": "http://a9.com/-/spec/opensearch/1.1/"}


def arxiv_url(query, n=50):
    q = urllib.parse.quote(query)
    return (f"https://export.arxiv.org/api/query?search_query={q}"
            f"&sortBy=submittedDate&sortOrder=descending&max_results={n}")


def parse_arxiv(xml_text):
    root = ET.fromstring(xml_text)
    out = []
    for e in root.findall("a:entry", NS):
        cat = e.find("x:primary_category", NS)
        out.append({
            "title": " ".join(e.findtext("a:title", "", NS).split()),
            "summary": " ".join(e.findtext("a:summary", "", NS).split()),
            "published": e.findtext("a:published", "", NS)[:10],
            "authors": [a.findtext("a:name", "", NS) for a in e.findall("a:author", NS)],
            "link": e.findtext("a:id", "", NS).replace("http://", "https://"),
            "category": cat.get("term") if cat is not None else "",
        })
    return out


def total_results(xml_text):
    root = ET.fromstring(xml_text)
    v = root.findtext("o:totalResults", "0", NS)
    return int(v) if v and v.isdigit() else 0


def top_authors(papers, min_papers=2):
    c = Counter(a for p in papers for a in p["authors"])
    return [(a, n) for a, n in c.most_common() if n >= min_papers]


def quarter_ranges(today=None, quarters=8):
    today = today or date.today()
    q = (today.month - 1) // 3
    y = today.year
    out = []
    for _ in range(quarters):
        start_m = q * 3 + 1
        end_m = start_m + 2
        last_day = {1: 31, 2: 28, 3: 31, 4: 30, 5: 31, 6: 30, 7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31}[end_m]
        out.append((f"{y}-Q{q+1}", f"{y}{start_m:02d}010000", f"{y}{end_m:02d}{last_day}2359"))
        q -= 1
        if q < 0:
            q, y = 3, y - 1
    return list(reversed(out))


def trend(query, quarters=8, today=None, pause=3.0):
    """Papers per quarter for a topic. A rising line means more researchers are
    working on it. Uses totalResults so the count is not capped at 50."""
    rows = []
    for label, a, b in quarter_ranges(today, quarters):
        q = f"({query}) AND submittedDate:[{a} TO {b}]"
        xml = http.get(arxiv_url(q, 1), ttl_hours=24)
        rows.append((label, total_results(xml)))
        if http.FETCHER is None:
            time.sleep(pause)  # arXiv asks clients to wait between calls
    return rows


def report(query, papers, trend_rows=None):
    L = [f"# arXiv scan: {query}", f"{len(papers)} most recent papers.", ""]
    if trend_rows:
        L += ["## Papers per quarter", "| Quarter | Papers |", "|---|---|"]
        L += [f"| {q} | {n} |" for q, n in trend_rows]
        first, last = trend_rows[0][1], trend_rows[-1][1]
        L += ["", f"First vs last quarter: {first} to {last}. The newest quarter may be incomplete.", ""]
    ta = top_authors(papers)
    if ta:
        L += ["## Authors with 2+ recent papers (people to look up)"]
        L += [f"- {a}: {n} papers" for a, n in ta[:15]] + [""]
    L += ["## Recent papers"]
    for p in papers[:25]:
        L += [f"- {p['published']} | {p['title']} | {', '.join(p['authors'][:4])}"
              f"{' et al.' if len(p['authors']) > 4 else ''} | {p['link']}"]
    L += ["", "Note: papers show research activity. They do not show a company or a market."]
    return "\n".join(L)
