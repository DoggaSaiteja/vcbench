"""Sourcing: turns startup funding headlines into deals, whatever the sector, stage, size or place.

feeds -> articles -> read() pulls facts out of each headline -> cluster() merges
articles about the same round into one deal -> fit() compares a deal with what this
person asked for. Nothing is preset: no choices means no rating. Articles are stored
raw, so improving a rule here also improves everything already collected."""
import json
import math
import re
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timezone
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
from functools import lru_cache

from . import http

INR_PER_USD = 92.0  # approximate, December 2026. Editable in Settings.

FUNDING = re.compile(
    r"\b(raise[sd]?|raising|funding|seed|pre-?seed|series [a-f]|pre-?series|bags|secures|"
    r"led by|closes|lands|mops up|nabs|investment)\b", re.I)

# Whole words only. A trailing * allows endings ("robot*" matches robotics).
SECTORS = {
    "Semiconductors": "semiconductor* chip chips chipmaker* silicon fabless photonic* wafer* gallium lidar",
    "Space": "spacetech space-tech space satellite* orbit* rocket* launch-vehicle*",
    "Defence & Aerospace": "defence defense defencetech defensetech drone* uav* military battlefield surveillance "
                           "aerospace aero aerotech aviation jet aircraft",
    "Robotics": "robot* autonomous humanoid* physical-ai actuator*",
    "Quantum": "quantum",
    "Energy": "battery batteries energy solar hydrogen grid ev nuclear reactor* thorium fusion electrolyser* cleantech climate* recycling electric-vehicle*",
    "Materials & Manufacturing": "material* manufacturing additive 3d-print* composite* nanotube* graphene",
    "Life Sciences": "biotech* genom* gene genes genetic* drug-discovery diagnostic* medtech bio biology protein*",
    "Software & AI": "ai llm* genai agentic artificial-intelligence saas software cloud cybersecurity cyber developer* automation data-platform*",
    "Fintech": "fintech* insurtech insurance insurer* lending lender* loans credit nbfc payments banking neobank* wealth* broking stockbroking crypto*",
    "Health": "health* healthcare healthtech hospital* clinic* doctor* medical pharma* wellness fitness femtech patient*",
    "Consumer & Retail": "d2c consumer brand brands fashion beauty skincare apparel footwear jewellery jewelry retail* ecommerce e-commerce "
                         "quick-commerce marketplace furniture lifestyle personal-care pet petcare",
    "Food & Agriculture": "food* beverage* restaurant* kitchen* snack* coffee tea dairy agri* farm* agtech grocery",
    "Mobility & Logistics": "mobility logistics freight truck* vehicle* delivery supply-chain warehous* autotech two-wheeler* ev evs ride-hailing",
    "Education & Work": "edtech education learning school* student* skilling upskilling hrtech hr recruitment hiring jobs",
    "Property & Travel": "proptech real-estate housing co-living coworking construction travel* hospitality hotel* homestay*",
    "Media & Gaming": "gaming game games esports media creator* entertainment content music sports* streaming",
}


def _rx(words):
    parts = [re.escape(w).replace(r"\*", r"\w*").replace(r"\-", r"[\s-]?") for w in words.split()]
    return re.compile(r"(?<![\w])(?:" + "|".join(parts) + r")(?![\w])", re.I)


SECTOR_RX = {s: _rx(w) for s, w in SECTORS.items()}
OTHER = "Other"
STAGES = [
    ("Pre-seed", re.compile(r"\bpre-?\s?seed\b", re.I)),
    ("Pre-Series A", re.compile(r"\bpre-?\s?series\s*a\b", re.I)),
    ("Series A", re.compile(r"\bseries\s*a\d?\b", re.I)),
    ("Series B", re.compile(r"\bseries\s*b\d?\b", re.I)),
    ("Series C+", re.compile(r"\bseries\s*[c-h]\d?\b", re.I)),
    ("Seed", re.compile(r"\bseed\b", re.I)),
]
STAGE_NAMES = ["Pre-seed", "Seed", "Pre-Series A", "Series A", "Series B", "Series C+"]

ROUNDUP = re.compile(r"\bas many as \d+|\b\d+ (indian )?startups\b|\bstartups (raise|raised|bag|secure)|"
                     r"funding (roundup|round-up|tracker|galore)|weekly (funding|roundup)|\bthese startups\b", re.I)
ABROAD = re.compile(r"\b(abu dhabi|dubai|hub71|uae|saudi|riyadh|singapore|indonesia\w*|pakistan\w*|nigeria\w*|"
                    r"israel\w*|china|chinese|japan\w*|korea\w*|london|uk-based|us-based|berlin|paris)\b", re.I)
INDIA = re.compile(r"\b(india\w*|bharat|bengaluru|bangalore|mumbai|delhi|hyderabad|chennai|pune|noida|gurugram|"
                   r"gurgaon|kochi|ahmedabad|iit|iisc|isro)\b", re.I)
TALKS = re.compile(r"\b(in talks|to raise|eyes|looks? to raise|plans? to raise|likely to raise)\b", re.I)

MONEY = re.compile(
    r"(₹|\brs\.?|\binr|us\$|\$|\busd)\s?(\d[\d,]*(?:\.\d+)?)\s?"
    r"(crores?|cr|lakhs?|million|mln|mn|m|billion|bln|bn|b|k)?(?![\w])", re.I)
UNIT = {"crore": 1e7, "crores": 1e7, "cr": 1e7, "lakh": 1e5, "lakhs": 1e5, "million": 1e6, "mln": 1e6,
        "mn": 1e6, "m": 1e6, "billion": 1e9, "bln": 1e9, "bn": 1e9, "b": 1e9, "k": 1e3}
VERB = re.compile(r"\b(raises?|raised|bags|secures|lands|closes|gets|mops up|nabs|picks up|receives|announces)\b", re.I)
STOP = (r"(?=\s+(?:at|to|for|with|in|as|amid|alongside|along|on|round|through|that|via|who|which|after|ahead)\b"
        r"|[;|]|\.(?:\s|$)|$)")
LED_BY = re.compile(r"\bled\s+by\s+(.+?)" + STOP, re.I)
X_LED = re.compile(r"\b((?:[A-Z][\w&.]*\s){0,3}[A-Z][\w&.]*)-[Ll]ed\b")
FROM = re.compile(r"\bfrom\s+(.+?)" + STOP)


# ---------- reading one headline ----------

def clean_title(title):
    t = re.sub(r"\s+-\s+[^-]{2,40}$", "", title.strip())
    return re.sub(r"\s+\|\s+.{2,60}$", "", t).strip()


def guess_company(title):
    """Company name, or '' when the headline does not name one."""
    t = clean_title(title)
    m = VERB.search(t)
    if not m:
        return ""
    name = t[: m.start()].strip(" :,-")
    name = re.sub(r"\s+(in talks to|set to|likely to|plans to|looks to|to)$", "", name, flags=re.I)
    name = re.sub(r"^[^:]{2,40}:\s+", "", name)
    for rx in (r"^.*\b(?:start-?up|firm|company|maker|venture|unicorn|(?-i:brand|platform|app|chain|provider|player))\b\s*",
               r"^.*\bco-?founder[’']s\s+", r"^.*[’']s\s+(?=\S)", r"^.*-backed\s+", r"^.*-based\s+",
               r"^(?:indian|exclusive|breaking)\s+"):
        name = re.sub(rx, "", name, flags=re.I)
    words = name.split()
    if not words or len(words) > 5:
        return ""
    if any(re.fullmatch(r"[a-z][a-z'’-]*", w) and w not in ("of", "and", "the", "by") for w in words):
        return ""
    return name.strip(" ,:-")


def find_money(text):
    """(round size, valuation), each {'value', 'cur'} or None."""
    amount = valuation = None
    for m in MONEY.finditer(text):
        num = float(m.group(2).replace(",", ""))
        unit = (m.group(3) or "").lower()
        value = num * UNIT.get(unit, 1)
        if value < 10_000:
            continue
        money = {"value": value, "cur": "USD" if ("$" in m.group(1) or "usd" in m.group(1).lower()) else "INR"}
        after, before = text[m.end(): m.end() + 30], text[max(0, m.start() - 25): m.start()]
        if re.match(r"\s*(?:post-money|pre-money)?\s*valuation", after, re.I) or \
                re.search(r"(valuation of|valued at)\s*$", before, re.I):
            valuation = valuation or money
        else:
            amount = amount or money
    return amount, valuation


def usd(money, rate=None):
    if not money:
        return None
    return money["value"] if money["cur"] == "USD" else money["value"] / (rate or INR_PER_USD)


def show_money(money):
    if not money:
        return ""
    v = money["value"]
    if money["cur"] == "INR":
        for div, suf in ((1e7, " Cr"), (1e5, " lakh")):
            if v >= div:
                return f"₹{v / div:,.2f}".rstrip("0").rstrip(".") + suf
        return f"₹{v:,.0f}"
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if v >= div:
            return f"${v / div:,.2f}".rstrip("0").rstrip(".") + suf
    return f"${v:,.0f}"


def find_stage(text):
    return next((name for name, rx in STAGES if rx.search(text)), "")


def find_sectors(text):
    text += " " + re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)  # so "SpaceRelays" counts as space
    return [s for s, rx in SECTOR_RX.items() if rx.search(text)]


def _names(chunk):
    out = []
    for part in re.split(r",|\band\b|&(?=\s)", chunk):
        p = re.sub(r"^(existing investors?|investors?)\s+", "", part.strip(" .'\"’"), flags=re.I)
        if p and len(p) <= 45 and re.search(r"[A-Z]", p) and not re.search(r"\bothers?\b|government", p, re.I):
            out.append(p)
    return out


def find_investors(text):
    """(lead investors, other named investors)"""
    leads, m = [], LED_BY.search(text)
    if m:
        leads = _names(m.group(1))
    elif X_LED.search(text):
        leads = [X_LED.search(text).group(1)]
    v = VERB.search(text)
    m = FROM.search(text, v.end()) if v else None
    return leads, [n for n in (_names(m.group(1)) if m else []) if n not in leads]


def read(article):
    """Everything one article says. 'skip' holds the reason it cannot be a deal."""
    title = clean_title(article["title"])
    # Google News descriptions only repeat the headline and the publisher's name,
    # and publisher names ("Silicon ...") caused wrong sector tags in the first live run.
    body = "" if article.get("source") == "Google News" else (article.get("text") or "")
    full = f"{title}. {body}"
    amount, valuation = find_money(title)
    if not amount:
        amount, v2 = find_money(body)
        valuation = valuation or v2
    leads, others = find_investors(title)
    if not leads:
        l2, o2 = find_investors(body)
        leads, others = l2, others or o2
    sectors = find_sectors(title)
    if sectors in ([], ["Software & AI"]):  # "Nova AI" says little, so look further
        sectors = list(dict.fromkeys(find_sectors(body) + sectors))
    f = {"id": article["id"], "title": title, "link": article["link"], "source": article["source"],
         "published": article["published"], "company": guess_company(title), "amount": amount,
         "valuation": valuation, "stage": find_stage(title) or find_stage(body),
         "sectors": sectors or [OTHER], "abroad": bool(ABROAD.search(title) and not INDIA.search(title)),
         "leads": leads, "investors": others, "talks": bool(TALKS.search(title)), "skip": ""}
    if not FUNDING.search(title):
        f["skip"] = "not about funding"
    elif ROUNDUP.search(title):
        f["skip"] = "roundup of many startups"
    return f


# ---------- merging articles into deals ----------

_SUFFIX = {"technologies", "technology", "pvt", "private", "limited", "ltd", "inc", "india"}


@lru_cache(maxsize=20_000)
def _norm(name):
    words = re.findall(r"[a-z0-9]+", name.lower())
    while len(words) > 1 and words[-1] in _SUFFIX:
        words.pop()
    return tuple(words)


def norm(name):
    """The company's name as plain lower-case words, without 'Technologies', 'Pvt Ltd' and so on."""
    return list(_norm(name))


@lru_cache(maxsize=5_000)
def _day(s):
    try:
        return date.fromisoformat(s).toordinal()
    except (TypeError, ValueError):
        return None


def _days(a, b):
    x, y = _day(a), _day(b)
    return abs(x - y) if x and y else 0


def _close(a, b, rate):
    x, y = usd(a, rate), usd(b, rate)
    return bool(x and y and abs(x - y) / max(x, y) <= 0.06)


def same_round(a, b, rate=None):
    days = _days(a["published"], b["published"])
    both = a["amount"] and b["amount"]
    close = _close(a["amount"], b["amount"], rate)
    if not a["company"] or not b["company"]:
        return bool(close and days <= 5 and (set(a["sectors"]) & set(b["sectors"])) - {OTHER})
    x, y = norm(a["company"]), norm(b["company"])
    if x == y:
        two_rounds = a["stage"] and b["stage"] and a["stage"] != b["stage"] and both and not close
        return days <= 75 and not two_rounds
    if x[: len(y)] == y or y[: len(x)] == x:           # "Astrobase" / "Astrobase Space Technologies"
        return days <= 45 and (close or not both)
    alike = SequenceMatcher(None, "".join(x), "".join(y)).ratio()
    return bool(close and days <= 10 and alike >= 0.7)  # a misspelt name with the same amount


def _merge_names(lists):
    out = []
    for n in (n for names in lists for n in names):
        hit = next((i for i, o in enumerate(out) if norm(o)[: len(norm(n))] == norm(n)
                    or norm(n)[: len(norm(o))] == norm(o)), None)
        if hit is None:
            out.append(n)
        elif len(n) > len(out[hit]):
            out[hit] = n
    return out


def cluster(facts, rate=None):
    """Merge readable articles into deals. Returns (deals, skipped articles)."""
    skipped = [f for f in facts if f["skip"]]
    usable = sorted((f for f in facts if not f["skip"]), key=lambda f: (not f["company"], f["published"], f["id"]))
    groups, by_word, by_size = [], {}, {}
    for f in usable:
        # Only groups that share the first word of the name, or a similar amount in the same weeks, can be the same round.
        # Looking just at those keeps thousands of headlines fast.
        word = norm(f["company"])[:1]
        value = usd(f["amount"], rate)
        size = (int(math.log(value) / math.log(1.06)), (_day(f["published"]) or 0) // 10) if value else None
        near = set(by_word.get(word[0], ())) if word else set()
        if size is not None:
            near.update(*(by_size.get((size[0] + d, size[1] + t), ()) for d in (-1, 0, 1) for t in (-1, 0, 1)))
        home = next((i for i in sorted(near) if any(same_round(f, o, rate) for o in groups[i])), None)
        if home is None:
            if not f["company"]:
                skipped.append({**f, "skip": "headline does not name the company"})
                continue
            home = len(groups)
            groups.append([])
        groups[home].append(f)
        if word:
            by_word.setdefault(word[0], set()).add(home)
        if size is not None:
            by_size.setdefault(size, set()).add(home)
    return [_deal(g, rate) for g in groups], skipped


def _deal(group, rate):
    group = sorted(group, key=lambda f: (f["published"], f["id"]))
    named = [f for f in group if f["company"]]
    votes = Counter(" ".join(norm(f["company"])) for f in named)
    best = max(votes, key=lambda k: (votes[k], -len(k)))
    company = min((f["company"] for f in named if " ".join(norm(f["company"])) == best), key=len)
    amounts = [f["amount"] for f in group if f["amount"]]
    counts = Counter((a["value"], a["cur"]) for a in amounts)
    amount = max(amounts, key=lambda a: counts[(a["value"], a["cur"])]) if amounts else None
    sect = Counter(s for f in group for s in f["sectors"] if s != OTHER) or Counter([OTHER])
    leads = _merge_names(f["leads"] for f in group)
    return {"id": group[0]["id"], "company": company, "amount": amount, "usd": usd(amount, rate),
            "amount_text": show_money(amount), "valuation": next((f["valuation"] for f in group if f["valuation"]), None),
            "stage": next((f["stage"] for f in reversed(named) if f["stage"]), ""),
            "sectors": [s for s, _ in sect.most_common(3)], "leads": leads,
            "investors": [n for n in _merge_names(f["investors"] for f in group) if n not in _merge_names([leads])],
            "talks": all(f["talks"] for f in group), "abroad": all(f["abroad"] for f in group), "published": group[0]["published"], "latest": group[-1]["published"],
            "articles": [{k: f[k] for k in ("id", "title", "link", "source", "published")} for f in group]}


def fit(deal, want):
    """Compare a deal with what this person asked for, and nothing else.
    Strong: everything they chose matches. Weak: nothing matches, or more than half does not. Medium: the rest,
    including deals where the news did not say."""
    seen = []  # (what was compared, "yes" / "no" / "unknown", in words)
    if want.get("sectors"):
        ok = any(s in want["sectors"] for s in deal["sectors"])
        seen.append(("yes" if ok else "no", ", ".join(deal["sectors"])))
    if want.get("stages"):
        seen.append(("unknown", "Stage not reported") if not deal["stage"] else ("yes" if deal["stage"] in want["stages"] else "no", deal["stage"]))
    if want.get("min") or want.get("max"):
        v = deal.get("usd")
        ok = v and v >= (want.get("min") or 0) and v <= (want.get("max") or float("inf"))
        seen.append(("unknown", "Size not reported") if not v else ("yes" if ok else "no", deal["amount_text"]))
    if want.get("place"):
        seen.append(("yes" if deal["abroad"] == (want["place"] == "abroad") else "no", "Outside India" if deal["abroad"] else "India"))
    miss, hit = sum(x[0] == "no" for x in seen), any(x[0] == "yes" for x in seen)
    level = "" if not seen else "strong" if all(x[0] == "yes" for x in seen) else "weak" if miss * 2 > len(seen) or (miss and not hit) else "medium"
    return {"level": level, "points": sum({"yes": 2, "unknown": 1, "no": 0}[x[0]] for x in seen), "why": [{"match": a, "text": b} for a, b in seen]}


# ---------- feeds ----------

def parse_feed(xml_text, source=""):
    items = []
    for it in ET.fromstring(xml_text).iter("item"):
        title = " ".join((it.findtext("title") or "").split())
        if not title:
            continue
        try:
            when = parsedate_to_datetime(it.findtext("pubDate") or "")
            when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError, IndexError):
            when = None
        link = (it.findtext("link") or "").strip()
        items.append({"title": title, "link": link if link.startswith(("http://", "https://")) else "",
                      "text": " ".join(re.sub(r"<[^>]+>", " ", it.findtext("description") or "").split())[:1500],
                      "published": when.date().isoformat() if when else "", "source": source})
    return items


def google_news_url(query, days=None):
    """days keeps old stories out, so the feed's limit of about 100 is spent on recent ones."""
    if days and "when:" not in query:
        query += f" when:{days}d"
    return f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}&hl=en-IN&gl=IN&ceid=IN:en"


SOURCE = "google"  # or "gdelt". Google News is for personal use only; GDELT allows commercial use.
_gdelt_turn, _gdelt_last = threading.Lock(), [0.0]
GOOGLE_GAP, GOOGLE_WAIT, GOOGLE_REST = 1.5, 20, 600  # seconds between searches, before the one retry, and off after a second refusal
_google_turn, _google_last, _google_rest = threading.Lock(), [0.0], [0.0]


def _gdelt_title(t):
    """GDELT puts spaces around punctuation: 'raises Rs 47 . 65 crore' becomes 'raises Rs 47.65 crore'."""
    t = re.sub(r"(?<=\d) ([.,]) (?=\d)", r"\1", " ".join(t.split()))
    t = re.sub(r"\s+([,.;:!?%)’])", r"\1", t)
    t = re.sub(r"([$₹(])\s+", r"\1", t)
    return re.sub(r"(?<=\w) - (?=(?:seed|founder|founders|backed|based|led|stage|series)\b)", "-", t, flags=re.I)


def gdelt(query, days=None, india=False):
    q = re.sub(r'"([^"\s]+)"', r"\1", query)  # it refuses quotes around a single word
    q = re.sub(r"\bsite:", "domain:", q)
    q += " sourcecountry:india" if india else ""
    url = "https://api.gdeltproject.org/api/v2/doc/doc?" + urllib.parse.urlencode(
        {"query": q + " sourcelang:english", "mode": "artlist", "format": "json", "maxrecords": 150, "sort": "datedesc", "timespan": f"{min(days or 90, 90)}d"})
    with _gdelt_turn:  # it allows one request every five seconds
        for attempt in range(3):
            if http.FETCHER is None:
                http.pause(5.5 * (attempt + 1) - (time.time() - _gdelt_last[0]))
            try:
                raw = http.get(url, ttl_hours=1)
                break
            except http.FetchError as e:
                if "429" not in str(e) or attempt == 2:
                    raise
            finally:
                _gdelt_last[0] = time.time()
    try:
        rows = json.loads(raw or "{}", strict=False).get("articles", [])
    except ValueError:
        raise http.FetchError("GDELT said: " + " ".join(raw.split())[:140])
    out = []
    for a in rows:
        d, link = a.get("seendate") or "", a.get("url") or ""
        if a.get("title") and link.startswith(("http://", "https://")):
            out.append({"title": _gdelt_title(a["title"]), "link": link, "text": "", "source": a.get("domain") or "GDELT",
                        "published": f"{d[:4]}-{d[4:6]}-{d[6:8]}" if len(d) >= 8 else ""})
    return out


def google(url, ttl):
    """Google News, one search at a time. When it says there are too many, wait and try once more, then leave it
    alone for ten minutes. Meanwhile the last saved copy of a search, up to three days old, is better than nothing."""
    saved = http.cached(url, ttl)
    if saved is not None:
        return saved
    with _google_turn:
        for attempt in range(2):
            if time.time() < _google_rest[0]:
                break
            if http.FETCHER is None:
                http.pause((GOOGLE_WAIT if attempt else GOOGLE_GAP) - (time.time() - _google_last[0]))
            try:
                return http.get(url, ttl_hours=ttl)
            except http.FetchError as e:
                if "429" not in str(e):
                    raise
                if attempt:
                    _google_rest[0] = time.time() + GOOGLE_REST
            finally:
                _google_last[0] = time.time()
    old = http.cached(url, 72)
    if old is not None:
        return old
    raise http.FetchError("Google News is limiting requests (HTTP 429). Try again in ten minutes")


def search(query, days=None, india=False, ttl=6):
    """One news search, through whichever source the portal is set to use."""
    if SOURCE == "gdelt":
        return gdelt(query, days, india)
    return parse_feed(google(google_news_url(query, days), ttl), "Google News")


def fetch_all(queries, feeds, progress=None, days=30):
    """Read every feed. One failing feed never stops the others."""
    jobs = [(None, "GDELT" if SOURCE == "gdelt" else "Google News", q) for q in queries]
    jobs += [(u, urllib.parse.urlparse(u).netloc, urllib.parse.urlparse(u).netloc) for u in feeds]
    done = []

    def one(job):
        url, source, label = job
        r = {"label": label, "source": source, "items": [], "error": ""}
        try:
            r["items"] = parse_feed(http.get(url, ttl_hours=0.25), source) if url else search(label, days, True, 0.25)
        except ET.ParseError:
            r["error"] = "answered, but not with a readable feed"
        except Exception as e:
            r["error"] = str(e)
        done.append(1)
        if progress:
            progress(len(done), len(jobs), label)
        return r

    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(one, jobs))
