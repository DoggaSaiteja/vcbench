"""Company dossier: collects public evidence about one company and sorts it into
'company claim' (said by the company), 'third party' (news, code, papers) and
'no public evidence'. The tool never says something is true or false. It shows
what can be checked and what you still have to ask the founders."""
import json
import re
import urllib.parse
import urllib.robotparser
from html.parser import HTMLParser
from pathlib import Path

from . import http, news, people, repos

# Each kind of page: words to look for in the homepage's own links, then a path to guess.
PAGES = {
    "about": (r"about|company|who-we-are|our-story", "/about"),
    "team": (r"team|people|founders|leadership", "/team"),
    "careers": (r"careers?|jobs|join-us|hiring|vacanc", "/careers"),
    "pricing": (r"pricing|plans", "/pricing"),
    "customers": (r"customers?|case-stud|clients|deployments", "/customers"),
    "products": (r"products?|technology|solutions?|platform", "/products"),
    "news": (r"news|press|media|blog", "/news"),
}
JOB_WORDS = re.compile(r"\b(engineer|manager|intern|analyst|designer|scientist|developer|lead|associate)\b", re.I)

CLAIMS = {
    "customers or pilots": re.compile(r"\b(customers?|pilots?|deployed|deployments?|trusted by|used by)\b", re.I),
    "certifications or compliance": re.compile(
        r"\b(ISO ?\d{4,5}|AS9100\w*|CE mark|FDA|CDSCO|SOC ?2|ITAR|NIST[ -]?\d*)\b"),
    "patents or IP": re.compile(r"\b(patents?|patent[- ]pending)\b", re.I),
    "research": re.compile(r"\b(peer[- ]reviewed|published in|arxiv|journal)\b", re.I),
    "traction numbers": re.compile(
        r"\b\d[\d,.]*\+?\s?(customers|users|devices|units|installations|engineers|teams|pilots)\b", re.I),
}


CITIES = ("Bengaluru Bangalore Mumbai Delhi Gurugram Gurgaon Noida Hyderabad Chennai Pune Kolkata Ahmedabad Kochi Jaipur Coimbatore "
          "Thiruvananthapuram Bhubaneswar Visakhapatnam Indore Lucknow Chandigarh Nagpur Vadodara Surat Mysuru Mangaluru Patna Goa").split()
CITY = re.compile(r"\b(" + "|".join(CITIES) + r")\b")


class _Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = ""
        self.meta = ""
        self.headings = []
        self.links = []
        self.hrefs = []
        self.text = []
        self._tag = None
        self._skip = 0
        self._href = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style", "noscript"):
            self._skip += 1
        if tag == "meta" and (a.get("name") or "").lower() == "description":
            self.meta = a.get("content") or ""
        if tag in ("title", "h1", "h2", "h3"):
            self._tag = tag
        if tag == "a":
            self._href = a.get("href") or ""
            self.hrefs.append([self._href, ""])

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self._skip:
            self._skip -= 1
        if tag == self._tag:
            self._tag = None
        if tag == "a":
            self._href = None

    def handle_data(self, data):
        if self._skip:
            return
        d = " ".join(data.split())
        if not d:
            return
        self.text.append(d)
        if self._tag == "title":
            self.title += d
        elif self._tag in ("h1", "h2", "h3"):
            self.headings.append(d)
        if self._href is not None:
            self.links.append(d)
            self.hrefs[-1][1] += " " + d


def parse_page(html):
    p = _Page()
    p.feed(html)
    return {"title": p.title, "meta": p.meta, "headings": p.headings[:12],
            "link_texts": p.links, "hrefs": p.hrefs, "text": "\n".join(p.text)}


def sentences_matching(text, rx, limit=3):
    out = []
    for s in re.split(r"(?<=[.!?])\s+|\n", text):
        if rx.search(s) and 20 < len(s) < 300:
            out.append(s.strip())
        if len(out) >= limit:
            break
    return out


def _allowed(base):
    """Honour the site's robots.txt."""
    rp = urllib.robotparser.RobotFileParser()
    try:
        rp.parse(http.get(base + "/robots.txt", ttl_hours=24).splitlines())
    except http.FetchError:
        return lambda url: True
    return lambda url: rp.can_fetch("vcbench", url)


def _host(url):
    return urllib.parse.urlparse(url).netloc.lower().replace("www.", "")


def probe_site(base):
    """Read the homepage, follow its own links to the pages that matter, and
    fall back to a common address when nothing is linked."""
    base = base.rstrip("/")
    ok = _allowed(base)
    pages = {}
    if not ok(base + "/"):
        return {"home": {"url": base, "found": False, "why": "the site's robots.txt asks tools not to read it"}}
    try:
        home = parse_page(http.get(base))
        pages["home"] = {"url": base, "found": True, **home}
    except http.FetchError as e:
        return {"home": {"url": base, "found": False, "why": str(e)}}
    links = [(urllib.parse.urljoin(base + "/", h.strip()).split("#")[0], t) for h, t in home["hrefs"]
             if h and not h.startswith(("mailto:", "tel:", "javascript:", "#"))]
    for kind, (words, guess) in PAGES.items():
        rx = re.compile(rf"(?:^|[/\W_])(?:{words})", re.I)
        inside = [u for u, t in links if _host(u) == _host(base) and u.rstrip("/") != base
                  and (rx.search(urllib.parse.urlparse(u).path) or (len(t) < 40 and rx.search(t.strip().replace(" ", "-"))))]
        url = min(inside, key=len) if inside else base + guess
        pages[kind] = {"url": url, "found": False}
        if not ok(url):
            pages[kind]["why"] = "robots.txt asks tools not to read it"
            continue
        try:
            pg = parse_page(http.get(url))
        except http.FetchError as e:
            pages[kind]["why"] = str(e)
            continue
        if pg["text"] == home["text"]:  # some sites answer every address with the homepage
            pages[kind]["why"] = "that address only shows the homepage"
            continue
        pages[kind] = {"url": url, "found": True, **pg}
    return pages


def outside_links(pages):
    """GitHub, LinkedIn and job boards the company links to from its homepage."""
    out = {}
    for h, _ in pages.get("home", {}).get("hrefs", []):
        m = re.match(r"https?://(?:www\.)?github\.com/([\w-]+)/?", h)
        if m and "github" not in out:
            out["github"] = m.group(1)
        if re.match(r"https?://([a-z]+\.)?linkedin\.com/company/", h):
            out.setdefault("linkedin", h)
        if re.search(r"(lever\.co|greenhouse\.io|keka\.com|zohorecruit|darwinbox|ashbyhq|workable|wellfound)", h):
            out.setdefault("jobs", h)
    return out


def collect(name, url, github_org=None, progress=lambda msg: None):
    return _collect(name, url, github_org, progress)[0]


def _collect(name, url, github_org=None, progress=lambda msg: None):
    """Returns the dossier and the full pages, which are too large to store."""
    if url and not re.match(r"https?://", url, re.I):
        url = "https://" + url
    progress("Reading the company's website")
    pages = probe_site(url) if url else {"home": {"url": "", "found": False, "why": "no website has been added"}}
    ext = outside_links(pages)
    claims = {}
    for pg in pages.values():
        if not pg["found"]:
            continue
        for cat, rx in CLAIMS.items():
            for s in sentences_matching(pg["text"], rx):
                claims.setdefault(cat, [])
                if all(s != c["sentence"] for c in claims[cat]):
                    claims[cat].append({"sentence": s, "source": pg["url"]})
    claims = {k: v[:3] for k, v in claims.items()}
    careers = pages.get("careers", {})
    roles = sum(1 for t in careers.get("link_texts", []) if JOB_WORDS.search(t)) if careers.get("found") else None

    progress("Searching the news")
    mentions, funding, problems = [], [], []
    try:
        want = " ".join(news.norm(name))
        for it in news.search(f'"{name}"')[:40]:
            title = news.clean_title(it["title"])
            if want not in " ".join(re.findall(r"[a-z0-9]+", title.lower())):
                continue  # Google also returns stories that never name the company
            mentions.append({"headline": title, "link": it["link"], "published": it["published"]})
            if news.FUNDING.search(title):
                amount, _ = news.find_money(title)
                leads, _ = news.find_investors(title)
                funding.append({**mentions[-1], "amount": news.show_money(amount),
                                "stage": news.find_stage(title), "leads": leads})
    except Exception as e:
        problems.append(f"News search: {e}")

    code, org = None, github_org or ext.get("github")
    if org:
        progress("Checking public code")
        try:
            code = repos.org_repos(org)
        except Exception as e:
            problems.append(f"GitHub: {e}")
    drop = ("text", "link_texts", "hrefs")
    return {"name": name, "url": url, "pages": {p: {k: v for k, v in d.items() if k not in drop} for p, d in pages.items()},
            "claims": claims, "open_roles_estimate": roles, "outside": ext, "news": mentions[:12],
            "funding_mentions": funding, "github": code, "github_org": org, "problems": problems,
            "city": next((m.group(1) for p in pages.values() if p["found"] for m in [CITY.search(p["text"])] if m), ""),
            "founders": people.find_founders(pages, mentions)}, pages


def research(company, api_key="", known_deals=(), progress=lambda msg: None):
    """Research everything: the dossier, then rounds, each founder and each past investor.
    One source failing is reported and never stops the rest."""
    name = company["name"]
    d, pages = _collect(name, company["url"], company["github_org"] or None, progress)
    problems = list(d["problems"])
    progress("Looking for earlier funding rounds")
    try:
        rounds = people.rounds(name)
    except Exception as e:
        rounds = []
        problems.append(f"Funding history: {e}")
    own = [f for f in company.get("founders_list", []) if f["name"].strip()]
    names = {f["name"].lower() for f in own}
    dropped = {n.lower() for n in company.get("not_founders", [])}
    founders = own + [f for f in d["founders"] if f["name"].lower() not in names | dropped]
    found = {}
    for f in founders[:people.MAX_FOUNDERS]:
        progress(f"Researching {f['name']}")
        found[f["name"]], bad = people.person(f["name"], name, pages, api_key)
        problems += bad
    investors, wanted = {}, people.news._merge_names(
        [r["leads"] + r["investors"] for r in rounds + company.get("own_rounds", [])]
        + [[x.strip() for x in company.get("lead", "").split(",") if x.strip()]])
    for n in wanted[:people.MAX_INVESTORS]:
        progress(f"Researching {n}")
        investors[n], bad = people.investor(n, known_deals)
        problems += bad
    if wanted[people.MAX_INVESTORS:]:
        problems.append("Only the first six investors were researched. Not covered: " + ", ".join(wanted[people.MAX_INVESTORS:]))
    d["problems"] = []
    return d, {"rounds": rounds, "found": found, "investors": investors, "problems": problems}, founders


def checklist(d):
    """Turn evidence into diligence questions with an honest status."""
    CL, TP, NO, YOU = "company claim", "third party", "no public evidence", "your judgement"
    pages, claims = d["pages"], d["claims"]
    rows = []

    def add(area, q, status, evidence):
        rows.append({"area": area, "question": q, "status": status,
                     "evidence": list(dict.fromkeys(evidence))})

    team = pages.get("team", {})
    add("Team", "Are the founders' backgrounds relevant, and can they be verified?",
        CL if team.get("found") else NO,
        [f"{f['name']}, {f['role']} ({f['source']})" for f in d.get("founders", [])]
        or [f"Team page found: {team['url']}. Check each founder on LinkedIn and in papers."] if team.get("found")
        else ["No team page found. Look up founders directly and ask for references."])
    code = d["github"]
    if code:
        live = [r for r in code if (r["days_since_push"] or 9999) < 180]
        add("Technology", "Is there public code, and is it maintained?", TP,
            [f"{len(code)} repos, {len(live)} pushed in the last 6 months."])
    else:
        add("Technology", "Is there public code, and is it maintained?", NO,
            ["No GitHub organisation given or found. Many hardware companies have none."])
    add("Technology", "Is the core technology protected or backed by research?",
        CL if (claims.get("patents or IP") or claims.get("research")) else NO,
        [f"{c['sentence']} ({c['source']})" for k in ("patents or IP", "research") for c in claims.get(k, [])]
        or ["Nothing public. Ask for patent filings and any papers, then check them yourself."])
    add("Traction", "Are there named customers or pilots?",
        CL if claims.get("customers or pilots") or claims.get("traction numbers") else NO,
        [f"{c['sentence']} ({c['source']})" for k in ("customers or pilots", "traction numbers")
         for c in claims.get(k, [])] or ["None found on the site. Ask for the pipeline and call two customers."])
    pr = pages.get("pricing", {})
    add("Traction", "Is there a public price, and does it match the story?",
        CL if pr.get("found") else NO,
        [f"Pricing page: {pr['url']}"] if pr.get("found") else ["No pricing page. Ask how they price and who has paid."])
    if d["open_roles_estimate"] is not None:
        add("Team", "Is the company hiring, and for what?", CL,
            [f"About {d['open_roles_estimate']} job-like links on the careers page (rough count)."])
    add("Regulatory", "Which certifications or approvals do they claim?",
        CL if claims.get("certifications or compliance") else NO,
        [f"{c['sentence']} ({c['source']})" for c in claims.get("certifications or compliance", [])]
        or ["None stated. Check what the sector requires and ask where they stand."])
    fm = d["funding_mentions"]
    add("Funding", "What has been raised, from whom, and when?", TP if fm else NO,
        [f"{f['published']} {f['headline']} ({f['link']})" for f in fm[:5]]
        or ["No funding news found. Ask for the cap table."])
    add("Market", "How big is the reachable market, bottom-up?", YOU,
        ["Build it in the Market tab with your own assumptions."])
    add("Risk", "What are the three things most likely to kill this company?", YOU,
        ["Write them yourself. Weak spots from this checklist are a starting point."])
    return rows


def to_markdown(d, rows):
    L = [f"# Dossier: {d['name']}", f"Site: {d['url']}", "",
         "Statuses: **company claim** = said by the company, not verified; **third party** = from news or code; "
         "**no public evidence** = could not be found online (it may still exist); **your judgement** = for you to decide.", "",
         "## Diligence checklist", "| Area | Question | Status | Evidence |", "|---|---|---|---|"]
    for r in rows:
        L.append(f"| {r['area']} | {r['question']} | **{r['status']}** | {'<br>'.join(r['evidence'])} |")
    home = d["pages"].get("home", {})
    L += ["", "## What the homepage says", f"- Title: {home.get('title', 'n/a')}",
          f"- Description: {home.get('meta', 'n/a')}"]
    L += [f"- Heading: {h}" for h in home.get("headings", [])[:6]]
    L += ["", "## Pages found"] + [f"- {p}: {'found' if v['found'] else 'not found'}" for p, v in d["pages"].items()]
    L += ["", "## Latest news mentions"]
    L += [f"- {m.get('published', '')} {m.get('headline', '')} {m.get('link', '')}" for m in d["news"][:10]]
    gaps = [r for r in rows if r["status"] == "no public evidence"]
    L += ["", "## Gaps to close with the founders"] + [f"- {r['question']}" for r in gaps]
    return "\n".join(L)


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def save(d, rows, out="data/dossiers"):
    p = Path(out)
    p.mkdir(parents=True, exist_ok=True)
    (p / f"{slug(d['name'])}.json").write_text(json.dumps({"dossier": d, "checklist": rows}, indent=2, ensure_ascii=False), encoding="utf-8")
    (p / f"{slug(d['name'])}.md").write_text(to_markdown(d, rows), encoding="utf-8")
    return p / f"{slug(d['name'])}.md"


# What public evidence cannot answer. Added to every company for the founders' meetings.
STANDARD = [
    ("Team", "Who is full time, since when, and what would make a founder leave?"),
    ("Team", "Which key hire is missing for the next 18 months?"),
    ("Technology", "What has been demonstrated, under what conditions, and who outside the company saw it?"),
    ("Technology", "What technology readiness level is it at today, and what gets it to the next one?"),
    ("Technology", "What breaks between a prototype and making it in volume?"),
    ("IP", "Who owns the IP: the company, the founders or a university? Is the assignment signed?"),
    ("Traction", "Which pilots are paid, how much, and what turns each into an order?"),
    ("Traction", "How long is the buying cycle, and who signs?"),
    ("Unit economics", "What does one unit cost today and at 10x the volume, and what drives the gap?"),
    ("Supply chain", "Which parts have a single supplier, and what are the lead times?"),
    ("Regulatory", "Do export controls apply, such as India's SCOMET list or US rules on parts?"),
    ("Competition", "Who else solves this, including imports and the customer doing nothing?"),
    ("Funding", "How long does the cash last, and what must be proven before the next round?"),
    ("Funding", "What conditions come with any grants, and who is on the cap table?"),
]


STANDARD += [
    ("Unit economics", "What does it cost to win one customer, and how long until that customer has paid it back?"),
    ("Traction", "How many customers from a year ago are still paying today?"),
]
HARDWARE = {"Semiconductors", "Space", "Defence & Aerospace", "Robotics", "Quantum", "Energy", "Materials & Manufacturing", "Life Sciences"}
HARDWARE_ONLY = {q for a, q in STANDARD if a == "Supply chain" or "readiness level" in q or "in volume" in q or "SCOMET" in q}


def look_up_links(name):
    """Places this tool does not search. Opened by hand."""
    q = urllib.parse.quote(name)
    return [
        {"label": "Patents (Google Patents)", "url": f"https://patents.google.com/?assignee={q}"},
        {"label": "Papers (Google Scholar)", "url": f"https://scholar.google.com/scholar?q=%22{q}%22"},
        {"label": "People (LinkedIn)", "url": f"https://www.linkedin.com/search/results/companies/?keywords={q}"},
        {"label": "Company filings (MCA)", "url": "https://www.mca.gov.in/"},
        {"label": "Court cases (eCourts)", "url": "https://ecourts.gov.in/"},
        {"label": "Web search", "url": f"https://www.google.com/search?q=%22{q}%22"},
    ]
