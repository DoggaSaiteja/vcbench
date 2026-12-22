"""Everything the portal remembers, in one SQLite file (data/vcbench.db).
One lock guards the connection because the web server uses several threads."""
import hashlib
import json
import os
import re
import sqlite3
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

from . import docs, dossier, news, people

PIPELINE = ["New", "Screening", "First meeting", "Diligence", "Committee", "Invested", "Passed"]
CHECK_STATUS = ["open", "found", "verified", "concern", "not relevant"]
NOTE_KINDS = ["General", "Founder call", "Customer reference", "Technical review", "Expert call", "Committee discussion"]
FIELDS = {"url", "sector", "round", "one_liner", "founders", "hq", "github_org", "owner", "priority", "raising",
          "lead", "pass_reason", "source_link", "currency", "invested_amount", "invested_date", "ownership", "post_money"}
MEMO_SECTIONS = [
    ("recommendation", "Recommendation", "Pass, track, meet or invest, with the main reason in one or two lines."),
    ("what_it_does", "What the company does", "Two sentences that someone outside the field would understand."),
    ("why_now", "Why now", "What changed that makes this possible or necessary today?"),
    ("technology", "Technology and defensibility", "Is it hard to copy, and why? What would a competitor need?"),
    ("market", "Market", "Is the market model believable? Which assumption do you trust least?"),
    ("traction", "Traction", "What have customers done, not said? Separate paid from free."),
    ("team", "Team", "Why these people, and who is missing?"),
    ("risks", "Risks", "The three things most likely to kill this company."),
    ("terms", "Round and terms", "Amount, price, ownership, use of funds and what the next round needs."),
    ("needs", "What must be true before investing", "The checks that would change your mind."),
    ("case_for", "The case for", "The strongest honest argument for investing."),
    ("case_against", "The case against", "The strongest honest argument for walking away."),
]
DEFAULTS = {"firm": "", "analyst": "", "inr_per_usd": news.INR_PER_USD, "queries": [], "feeds": [], "auto_hours": 6, "openalex_key": "", "auto_research": True, "ai_key": "", "ai_notes": True}
WANT = {"sectors": [], "stages": [], "min": None, "max": None, "place": ""}  # what one person looks for. Empty means anything.
OLD_QUERIES = ["India deeptech startup raises seed", "India semiconductor startup raises funding", "India space tech startup raises funding",
               "India defence tech startup raises funding", "India robotics startup raises funding", "India quantum startup raises funding",
               "India battery energy startup raises seed", "India advanced materials startup raises seed"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS articles(id TEXT PRIMARY KEY, title TEXT, link TEXT, text TEXT, source TEXT, published TEXT,
  run INTEGER, seen TEXT, hidden INTEGER DEFAULT 0, company_id INTEGER, fix TEXT);
CREATE TABLE IF NOT EXISTS companies(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, pipeline TEXT, created TEXT, updated TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY AUTOINCREMENT, company_id INTEGER, kind TEXT, title TEXT, html TEXT, created TEXT, updated TEXT);
CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY AUTOINCREMENT, company_id INTEGER, title TEXT, due TEXT, done INTEGER DEFAULT 0, created TEXT);
CREATE TABLE IF NOT EXISTS activity(id INTEGER PRIMARY KEY AUTOINCREMENT, company_id INTEGER, at TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS metrics(company_id INTEGER, month TEXT, revenue REAL, burn REAL, cash REAL, headcount INTEGER, note TEXT,
  PRIMARY KEY(company_id, month));
CREATE TABLE IF NOT EXISTS votes(company_id INTEGER, user_id INTEGER, name TEXT, verdict TEXT, score INTEGER, reason TEXT, at TEXT,
  PRIMARY KEY(company_id, user_id));
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, email TEXT UNIQUE, role TEXT, pw TEXT, active INTEGER, created TEXT);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER, expires TEXT);
CREATE TABLE IF NOT EXISTS invites(token TEXT PRIMARY KEY, role TEXT, user_id INTEGER, expires TEXT);
CREATE TABLE IF NOT EXISTS shares(id INTEGER PRIMARY KEY AUTOINCREMENT, token TEXT UNIQUE, company_id INTEGER, kind TEXT, name TEXT, data TEXT,
  created TEXT, expires TEXT, opened TEXT);
"""
NEW_COLUMNS = {"articles": "seen", "activity": "who", "notes": "author", "tasks": "who"}  # added since version 2
VERDICTS = ["Invest", "Not yet", "Pass"]
# Accounts, sessions and share links are left out of backups on purpose.
TABLES = ["votes", "kv", "articles", "companies", "notes", "tasks", "activity", "metrics"]


class Problem(ValueError):
    """A mistake the user can fix. The message is shown as it is."""


def now():
    return datetime.now().isoformat(timespec="seconds")


def month_name(m):
    return date.fromisoformat(m + "-01").strftime("%b %Y")


def is_date(s):
    try:
        return bool(date.fromisoformat(s))
    except (TypeError, ValueError):
        return False


class Store:
    def __init__(self, path, config=None):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.config = config or {}
        self.path, self.me, self.news_source = Path(path), threading.local(), "google"
        self._facts, self._deals = {}, None  # headlines already read, and the last merge
        for table, column in NEW_COLUMNS.items():
            if column not in [r["name"] for r in self.q(f"PRAGMA table_info({table})")]:
                self.run(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")

    @property
    def user(self):
        """Who is asking. None in the single-person portal and in background work."""
        return getattr(self.me, "user", None)

    def who(self):
        return self.user["name"] if self.user else ""

    def snapshot(self, keep=14):
        """One copy of the database a day, kept for two weeks."""
        folder = self.path.parent / "backups"
        f = folder / f"{self.path.stem}-{date.today()}.db"
        if f.exists():
            return
        folder.mkdir(exist_ok=True)
        copy = sqlite3.connect(str(f))
        with self.lock:
            self.db.backup(copy)
        copy.close()
        for old in sorted(folder.glob(f"{self.path.stem}-*.db"))[:-keep]:
            old.unlink()

    def q(self, sql, *args):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def run(self, sql, *args):
        with self.lock, self.db:
            return self.db.execute(sql, args).lastrowid

    # ----- settings -----
    def kv(self, key, default=None):
        r = self.q("SELECT value FROM kv WHERE key=?", key)
        return json.loads(r[0]["value"]) if r else default

    def set_kv(self, key, value):
        self.run("INSERT OR REPLACE INTO kv VALUES(?,?)", key, json.dumps(value, ensure_ascii=False))

    def settings(self):
        base = {**DEFAULTS, "queries": self.config.get("google_news_queries", []), "feeds": self.config.get("direct_feeds", [])}
        saved = self.kv("settings", {})
        if saved.get("queries") == OLD_QUERIES:  # before version 5 the portal searched deep tech only
            saved.pop("queries")
        if "feeds" in saved:  # Entrackr has no feed at this address
            saved["feeds"] = [f for f in saved["feeds"] if f.rstrip("/") != "https://entrackr.com/feed"]
        return {**base, "news_source": self.news_source, **{k: v for k, v in saved.items() if k in DEFAULTS or k == "news_source"}}

    def ai_key(self):
        return self.settings()["ai_key"] or os.environ.get("ANTHROPIC_API_KEY", "")

    def _want_key(self):
        return f"want:{self.user['id']}" if self.user else "want"

    def want(self):
        """What this person asked to see. Each teammate has their own."""
        return {**WANT, **self.kv(self._want_key(), {})}

    def save_want(self, b):
        def size(k):
            try:
                v = float(b.get(k) or 0)
            except (TypeError, ValueError):
                raise Problem("The round size must be a number")
            return v if 0 < v < 1e13 else None
        w = {"sectors": [x for x in news.SECTORS if x in (b.get("sectors") or [])] + ([news.OTHER] if news.OTHER in (b.get("sectors") or []) else []),
             "stages": [x for x in news.STAGE_NAMES if x in (b.get("stages") or [])], "min": size("min"), "max": size("max"),
             "place": b.get("place") if b.get("place") in ("india", "abroad") else ""}
        if w["min"] and w["max"] and w["min"] > w["max"]:
            w["min"], w["max"] = w["max"], w["min"]
        self.set_kv(self._want_key(), w)
        return w

    def save_settings(self, new):
        s = self.settings()
        for k in ("firm", "analyst"):
            if k in new:
                s[k] = str(new[k]).strip()[:120]
        if new.get("news_source") in ("google", "gdelt"):
            s["news_source"] = new["news_source"]
        for k in ("auto_research", "ai_notes"):
            if k in new:
                s[k] = bool(new[k])
        if "ai_key" in new and new["ai_key"] != "saved":  # the page never receives the key, only the word "saved"
            s["ai_key"] = re.sub(r"[^\w-]", "", str(new["ai_key"]))[:200]
        if "openalex_key" in new:
            s["openalex_key"] = re.sub(r"[^\w-]", "", str(new["openalex_key"]))[:100]
        if "auto_hours" in new:
            s["auto_hours"] = new["auto_hours"] if new["auto_hours"] in (0, 3, 6, 12, 24) else 6
        for k in ("queries", "feeds"):
            if k in new:
                s[k] = [str(x).strip()[:300] for x in new[k] if str(x).strip()][:40]
        bad = [f for f in s["feeds"] if not f.startswith(("http://", "https://"))]
        if bad:
            raise Problem(f"Feed addresses must start with https:// ({bad[0]})")
        for k in ("inr_per_usd",):
            if k in new:
                try:
                    v = float(new[k])
                except (TypeError, ValueError):
                    raise Problem("The exchange rate must be a number")
                if v <= 0:
                    raise Problem("The exchange rate must be above zero")
                s[k] = v
        self.set_kv("settings", s)
        return s

    # ----- sourcing -----
    def add_articles(self, items):
        """Store what is new. Returns how many articles were not seen before."""
        fresh = {}
        for it in items:
            if news.FUNDING.search(news.clean_title(it["title"])):
                key = hashlib.sha1(news.clean_title(it["title"]).lower().encode("utf-8")).hexdigest()[:12]
                fresh.setdefault(key, it)
        with self.lock, self.db:
            run = (self.kv("run", 0) or 0) + 1
            before = self.db.total_changes
            for key, it in fresh.items():
                self.db.execute("INSERT OR IGNORE INTO articles(id,title,link,text,source,published,run,seen) VALUES(?,?,?,?,?,?,?,?)",
                                (key, it["title"], it["link"], it["text"], it["source"], it["published"] or date.today().isoformat(), run, now()))
            added = self.db.total_changes - before
            self.db.execute("INSERT OR REPLACE INTO kv VALUES('run',?)", (str(run),))
        return added

    def visit(self, at=None):
        """'New' means new since the last time someone sat down with the portal, not since the last
        automatic fetch. A gap of four hours starts a new sitting."""
        at = at or now()
        key = self._visit_key()
        v = self.kv(key, {"since": "", "last": at})
        gap = datetime.fromisoformat(at) - datetime.fromisoformat(v["last"])
        self.set_kv(key, {"since": v["last"] if gap > timedelta(hours=4) else v["since"], "last": at})

    def _visit_key(self):
        return f"visit:{self.user['id']}" if self.user else "visit"

    def deals(self):
        """All deals, newest rules applied, plus the articles that were skipped and why."""
        s, rows, since = self.settings(), self.q("SELECT * FROM articles"), self.kv(self._visit_key(), {"since": ""})["since"]
        state = {r["id"]: r for r in rows}
        facts, want = [], self.want()
        for r in rows:
            key = (r["id"], r["fix"])
            if key not in self._facts:
                f = news.read(r)
                if r["fix"]:  # corrections the user made by hand always win
                    f.update(json.loads(r["fix"]))
                    f["skip"] = ""
                self._facts[key] = f
            facts.append(self._facts[key])
        stamp = (s["inr_per_usd"], frozenset((r["id"], r["fix"]) for r in rows))
        if not self._deals or self._deals[0] != stamp:
            self._deals = (stamp, news.cluster(facts, s["inr_per_usd"]))
        deals, skipped = [dict(d) for d in self._deals[1][0]], self._deals[1][1]
        ours = {" ".join(news.norm(c["name"])): c["id"] for c in self.q("SELECT id,name FROM companies")}
        for d in deals:
            mine = [state[a["id"]] for a in d["articles"]]
            for a in mine:
                if a["fix"]:
                    fix = json.loads(a["fix"])
                    d.update(company=fix["company"], amount=fix["amount"], amount_text=news.show_money(fix["amount"]),
                             usd=news.usd(fix["amount"], s["inr_per_usd"]), stage=fix["stage"], sectors=fix["sectors"],
                             leads=fix["leads"], corrected=True)
            d["hidden"] = any(a["hidden"] for a in mine)
            d["company_id"] = next((a["company_id"] for a in mine if a["company_id"]), None) or ours.get(" ".join(news.norm(d["company"])))
            d["new"] = min(a["seen"] or "" for a in mine) > since
            d["fit"] = news.fit(d, want)
        deals.sort(key=lambda d: d["published"], reverse=True)
        deals.sort(key=lambda d: -d["fit"]["points"])
        keep = ("id", "title", "link", "source", "published", "skip")
        return deals, [{k: f[k] for k in keep} for f in sorted(skipped, key=lambda f: f["published"], reverse=True)]

    def deal(self, deal_id):
        for d in self.deals()[0]:
            if any(a["id"] == deal_id for a in d["articles"]):
                return d
        raise Problem("That deal is no longer in the list. Refresh the page.")

    def _mark(self, deal, column, value):
        for a in deal["articles"]:
            self.run(f"UPDATE articles SET {column}=? WHERE id=?", value, a["id"])

    def hide_deal(self, deal_id, hidden=True):
        self._mark(self.deal(deal_id), "hidden", int(hidden))

    def fix_deal(self, article_id, f):
        """Save the user's correction to a deal, or rescue a skipped headline."""
        if not str(f.get("company") or "").strip():
            raise Problem("Enter the company name")
        amount, _ = news.find_money(str(f.get("amount") or ""))
        if str(f.get("amount") or "").strip() and not amount:
            raise Problem("Write the amount like ₹20 Cr or $5M")
        fix = {"company": f["company"].strip()[:100], "amount": amount, "stage": f.get("stage") if f.get("stage") in news.STAGE_NAMES else "",
               "sectors": [x for x in f.get("sectors", []) if x in news.SECTORS] or [news.OTHER],
               "leads": [x.strip()[:60] for x in str(f.get("leads") or "").split(",") if x.strip()]}
        if not self.q("SELECT id FROM articles WHERE id=?", article_id):
            raise Problem("That article is no longer stored")
        # Correct every article in the deal, or the others would split off under the old name.
        ids = next(([a["id"] for a in d["articles"]] for d in self.deals()[0] if any(a["id"] == article_id for a in d["articles"])),
                   [article_id])
        for i in ids:
            self.run("UPDATE articles SET fix=? WHERE id=?", json.dumps(fix, ensure_ascii=False), i)

    def track(self, deal_id):
        d = self.deal(deal_id)
        if d["company_id"]:
            return d["company_id"]
        cid = self.add_company(d["company"], {
            "sector": d["sectors"][0] if d["sectors"] else "", "round": d["stage"], "raising": d["amount_text"],
            "lead": ", ".join(d["leads"] or d["investors"]), "source_link": d["articles"][-1]["link"]},
            f"Added from sourcing: {d['articles'][-1]['title']}")
        self._mark(d, "company_id", cid)
        return cid

    # ----- companies -----
    def _company(self, r):
        c = {**{f: "" for f in FIELDS}, **json.loads(r["data"])}
        return {**c, "id": r["id"], "name": r["name"], "pipeline": r["pipeline"], "created": r["created"], "updated": r["updated"]}

    def companies(self):
        from . import playbook
        extra = self.kv("extra_steps", {})
        notes = {r["company_id"]: r["n"] for r in self.q("SELECT company_id, COUNT(*) n FROM notes GROUP BY company_id")}
        out = []
        for r in self.q("SELECT * FROM companies ORDER BY updated DESC"):
            c = self._company(r)
            checks = [x for x in c.get("checks", []) if x["status"] != "not relevant"]
            memo = c.get("memo", {})
            p = playbook.for_company(self.company(c["id"], light=True), extra)
            out.append({**{k: c[k] for k in ("id", "name", "pipeline", "created", "updated", *FIELDS)},
                        "notes": notes.get(c["id"], 0), "checks_total": len(checks),
                        "checks_done": sum(x["status"] == "verified" for x in checks),
                        "concerns": sum(x["status"] == "concern" for x in checks),
                        "memo_done": sum(bool(memo.get(k)) for k, _, _ in MEMO_SECTIONS), "memo_total": len(MEMO_SECTIONS),
                        "next": p["next"]["title"] if p["next"] else f"Move to {p['ready_for']}" if p["ready_for"] else "", "passed_at": c.get("passed_at", "")})
        return out

    def company(self, cid, light=False):
        r = self.q("SELECT * FROM companies WHERE id=?", cid)
        if not r:
            raise Problem("That company is not in your pipeline")
        c = self._company(r[0])
        c.setdefault("checks", [])
        c.setdefault("memo", {})
        c.setdefault("links", [])
        c["states"] = self._states(c)
        c["notes"] = self.q("SELECT * FROM notes WHERE company_id=? ORDER BY created DESC, id DESC", cid)
        c["tasks"] = self.q("SELECT * FROM tasks WHERE company_id=? ORDER BY done, due", cid)
        c["activity"] = self.q("SELECT * FROM activity WHERE company_id=? ORDER BY id DESC LIMIT 60", cid)
        c["metrics"] = self.q("SELECT * FROM metrics WHERE company_id=? ORDER BY month", cid)
        c["votes"] = self.votes(cid, c["pipeline"])
        if not light:
            from . import playbook  # playbook reads this module's lists
            c["look_up"] = dossier.look_up_links(c["name"])
            c["playbook"] = playbook.for_company(c, self.kv("extra_steps", {}))
            for f in c.get("founders_list", []):
                f["look_up"] = people.links_for_person(f["name"], c["name"])
        return c

    def log(self, cid, text):
        self.run("INSERT INTO activity(company_id,at,text,who) VALUES(?,?,?,?)", cid, now(), text, self.who())
        self.run("UPDATE companies SET updated=? WHERE id=?", now(), cid)

    def add_company(self, name, fields=None, reason="Added by hand"):
        name = str(name or "").strip()[:120]
        if not name:
            raise Problem("Enter the company name")
        same = [c for c in self.q("SELECT id,name FROM companies") if news.norm(c["name"]) == news.norm(name)]
        if same:
            return same[0]["id"]
        data = {k: str(v).strip()[:2000] for k, v in (fields or {}).items() if k in FIELDS}
        data["checks"] = [{"id": f"s{i}", "area": a, "question": q, "label": "ask the founders", "evidence": [], "status": "open",
                           "comment": "", "origin": "standard"} for i, (a, q) in enumerate(dossier.STANDARD) if data.get("sector") in dossier.HARDWARE or q not in dossier.HARDWARE_ONLY]
        data["owner"] = data.get("owner") or self.who() or self.settings()["analyst"] or "Me"
        cid = self.run("INSERT INTO companies(name,pipeline,created,updated,data) VALUES(?,?,?,?,?)", name, "New", now(), now(),
                       json.dumps(data, ensure_ascii=False))
        self.log(cid, reason)
        return cid

    def patch(self, cid, change):
        """Read, change and write one company's data as a single step."""
        with self.lock:
            r = self.q("SELECT data FROM companies WHERE id=?", cid)
            if not r:
                raise Problem("That company is not in your pipeline")
            data = json.loads(r[0]["data"])
            change(data)
            self.run("UPDATE companies SET data=?, updated=? WHERE id=?", json.dumps(data, ensure_ascii=False), now(), cid)

    def update_company(self, cid, f):
        if "name" in f:
            if not str(f["name"]).strip():
                raise Problem("Enter the company name")
            self.run("UPDATE companies SET name=? WHERE id=?", str(f["name"]).strip()[:120], cid)
        clean = {k: str(v).strip()[:2000] for k, v in f.items() if k in FIELDS}
        if clean.get("url") and not clean["url"].lower().startswith(("http://", "https://")):
            clean["url"] = "https://" + clean["url"]
        def change(d):
            d.update(clean)
            have = {k["question"] for k in d.get("checks", [])}
            if clean.get("sector") in dossier.HARDWARE:  # the sector was set later, so add its questions now
                d["checks"] = d.get("checks", []) + [
                    {"id": f"s{i}", "area": a, "question": q, "label": "ask the founders", "evidence": [], "status": "open", "comment": "", "origin": "standard"}
                    for i, (a, q) in enumerate(dossier.STANDARD) if q in dossier.HARDWARE_ONLY and q not in have]
        self.patch(cid, change)

    def move(self, cid, to, reason=""):
        if to not in PIPELINE:
            raise Problem("Unknown pipeline stage")
        from . import playbook
        c = self.company(cid, light=True)
        old, reason = c["pipeline"], str(reason or "").strip()
        left = playbook.missing(c, to, self.kv("extra_steps", {}))
        if old != to:
            self.run("UPDATE companies SET pipeline=? WHERE id=?", to, cid)
            if to == "Passed":
                self.patch(cid, lambda d: d.update(pass_reason=reason[:2000], passed_at=now()))
            self.log(cid, f"Moved from {old} to {to}" + (f" with {len(left)} steps unfinished" if left else "") + (f": {reason}" if reason else ""))

    def delete_company(self, cid):
        for t in ("notes", "tasks", "activity", "metrics", "votes", "shares"):
            self.run(f"DELETE FROM {t} WHERE company_id=?", cid)
        self.run("UPDATE articles SET company_id=NULL WHERE company_id=?", cid)
        self.run("DELETE FROM companies WHERE id=?", cid)

    def save_memo(self, cid, key, html, was=None):
        def change(d):
            memo = d.setdefault("memo", {})
            if was is not None and memo.get(key, "") not in (was, html):
                raise Problem("Someone else changed this section while you were writing. Copy your text, then reload the page.")
            memo[key] = html
        self.patch(cid, change)

    # ----- the decision -----
    def votes(self, cid, stage):
        """Partners see each other's votes only after casting their own, so nobody just follows the first voice."""
        rows, me = self.q("SELECT * FROM votes WHERE company_id=? ORDER BY at", cid), self.user
        mine = next((v for v in rows if v["user_id"] == (me["id"] if me else 0)), None)
        shown = stage in ("Invested", "Passed") or bool(mine)
        partners = [u for u in self.q("SELECT id,name FROM users WHERE role='Partner' AND active=1")]
        cast = {v["user_id"] for v in rows}
        return {"mine": mine, "count": len(rows), "shown": shown, "all": rows if shown else [],
                "waiting": [p["name"] for p in partners if p["id"] not in cast]}

    def vote(self, cid, verdict, score, reason):
        if verdict not in VERDICTS or score not in (1, 2, 3, 4, 5):
            raise Problem("Pick a decision and how sure you are")
        if not str(reason or "").strip():
            raise Problem("Write the main reason. It is what you will want to read in three years.")
        c, me = self.company(cid, light=True), self.user or {"id": 0, "name": self.settings()["analyst"] or "You"}
        self.run("INSERT OR REPLACE INTO votes VALUES(?,?,?,?,?,?,?)", cid, me["id"], me["name"], verdict, score, reason.strip()[:3000], now())
        self.log(cid, "Changed a vote" if c["votes"]["mine"] else "Voted")  # never says which way

    def second_look(self, deals):
        """Companies we passed on that have since raised or made funding news."""
        out = {}
        for r in self.q("SELECT id,name,data FROM companies WHERE pipeline='Passed'"):
            d = json.loads(r["data"])
            after = max(d.get("passed_at", ""), d.get("looked_again", ""))
            hits = [{"headline": m["headline"], "link": m["link"], "published": m["published"], "seen": m["seen"]}
                    for m in d.get("coverage", []) if m.get("fresh") and news.FUNDING.search(m["headline"])]
            hits += [{"headline": a["title"], "link": a["link"], "published": a["published"], "seen": a["published"]}
                     for x in deals if x["company_id"] == r["id"] for a in x["articles"]]
            hits = [h for h in hits if after and h["seen"] > after[: len(h["seen"])]]
            if hits:
                out[r["id"]] = {"company_id": r["id"], "company": r["name"], "reason": d.get("pass_reason", ""), "passed_at": d.get("passed_at", ""), **max(hits, key=lambda h: h["seen"])}
        return list(out.values())

    def looked_again(self, cid):
        self.patch(cid, lambda d: d.update(looked_again=now()))

    # ----- diligence -----
    def save_evidence(self, cid, d, rows):
        """Put fresh evidence into the checklist. The user's own status and comments stay."""
        def change(data):
            old = {c["question"]: c for c in data.get("checks", [])}
            auto = [{"id": f"a{i}", "area": r["area"], "question": r["question"], "label": r["status"], "evidence": r["evidence"],
                     "status": self._seen(old.get(r["question"], {}).get("status", "open"), r["status"]),
                     "comment": old.get(r["question"], {}).get("comment", ""), "answers": old.get(r["question"], {}).get("answers", []), "origin": "evidence"} for i, r in enumerate(rows)]
            data["checks"] = auto + [c for c in data.get("checks", []) if c["origin"] != "evidence"]
            data["evidence"] = {**d, "at": now()}
            if d.get("github_org") and not data.get("github_org"):
                data["github_org"] = d["github_org"]
        self.patch(cid, change)
        self.log(cid, "Collected public evidence")

    @staticmethod
    def _seen(status, label):
        """Evidence turned up, so the question is no longer empty. It still needs a person to check it."""
        return "found" if status == "open" and label in ("company claim", "third party") else status

    # ----- drafts: the portal writes, a person corrects -----
    # drafts[path] is the last text the portal wrote. If the current text is different, a person changed it,
    # and the portal never touches it again.
    @staticmethod
    def _now_at(d, path):
        kind, _, key = path.partition(":")
        if kind == "field":
            return d.get(key, "")
        if kind == "memo":
            return d.get("memo", {}).get(key, "")
        if kind == "founder":
            return next((f.get("background", "") for f in d.get("founders_list", []) if f["name"] == key), "")
        if kind == "check":
            return next((k["comment"] for k in d.get("checks", []) if k["question"] == key), "")
        return d.get("market") or ""

    def _states(self, d):
        done = d.get("approved", [])
        return {p: "checked" if p in done else "draft" if self._now_at(d, p) == v else "edited" for p, v in d.get("drafts", {}).items()}

    def apply_draft(self, cid, draft):
        def change(d):
            drafts, done = d.setdefault("drafts", {}), d.get("approved", [])

            def free(path):
                now_ = self._now_at(d, path)
                return path not in done and (not now_ or now_ == drafts.get(path))
            for k, v in draft.get("fields", {}).items():
                if v and k in FIELDS and free(f"field:{k}"):
                    d[k] = drafts[f"field:{k}"] = v
            for k, v in draft.get("memo", {}).items():
                v = docs.clean(v)
                if v and free(f"memo:{k}"):
                    d.setdefault("memo", {})[k] = drafts[f"memo:{k}"] = v
            people_ = d.setdefault("founders_list", [])
            for f in draft.get("founders", []):
                if f["name"].lower() in [x.lower() for x in d.get("not_founders", [])]:
                    continue
                have = next((x for x in people_ if news.norm(x["name"]) == news.norm(f["name"])), None)
                if not have:
                    have = {"name": f["name"], "role": f["role"], "linkedin": f.get("linkedin", ""), "background": "", "source": f.get("source", "")}
                    people_.append(have)
                have["role"] = have["role"] or f["role"]
                path = f"founder:{have['name']}"
                if f["background"] and free(path):
                    have["background"] = drafts[path] = f["background"]
            if people_ and not d.get("founders"):
                d["founders"] = ", ".join(x["name"] for x in people_)
            for q, a in draft.get("answers", {}).items():
                k = next((k for k in d.get("checks", []) if k["question"] == q), None)
                if k and free(f"check:{q}"):
                    k["comment"] = drafts[f"check:{q}"] = a
                    k["status"] = "found" if k["status"] == "open" else k["status"]
            if draft.get("market") and free("market:"):
                d["market"] = drafts["market:"] = draft["market"]
            for x in draft.get("rounds", []):  # rounds only Claude found
                have = d.setdefault("people", {}).setdefault("rounds", [])
                if not any(y["published"][:7] == x["published"][:7] or (y["amount_text"] and y["amount_text"] == x["amount_text"]) for y in have + d.get("own_rounds", [])):
                    have.append(x)
            if draft.get("at"):
                d["report"] = {"at": now(), "by": draft["by"], "sources": draft["sources"], "missing": draft["missing"], "facts": draft["facts"], "problems": draft["problems"]}
                d["report_checked"] = False
        self.patch(cid, change)
        if draft.get("at"):
            self.log(cid, "Report drafted" + (" by Claude" if draft["by"] == "Claude" else ""))

    def approve(self, cid, path=None):
        """'Looks right': one part, or everything."""
        def change(d):
            every = list(d.get("drafts", {}))
            d["approved"] = sorted(set(d.get("approved", [])) | (set(every) if path is None else {path} & set(every)))
            d["report_checked"] = path is None or all(x != "draft" for p, x in self._states(d).items() if p.startswith("memo:"))
        self.patch(cid, change)
        if path is None:
            self.log(cid, "Checked the report")

    def to_research(self):
        """Companies being considered that nobody has researched yet."""
        out = []
        for r in self.q("SELECT id,data FROM companies WHERE pipeline NOT IN ('Invested','Passed') ORDER BY id"):
            if not json.loads(r["data"]).get("report"):
                out.append(r["id"])
        return out

    def save_people(self, cid, found, founders):
        def change(data):
            data["people"] = {**found, "at": now()}
            data["founders_list"] = founders
            if not data.get("founders"):
                data["founders"] = ", ".join(f["name"] for f in founders)
        self.patch(cid, change)

    def save_founder(self, cid, old, f):
        name = str(f.get("name") or "").strip()[:80]
        if not name:
            raise Problem("Enter the founder's name")
        if f.get("linkedin") and not str(f["linkedin"]).startswith("https://"):
            raise Problem("The LinkedIn address must start with https://")
        item = {"name": name, **{k: str(f.get(k) or "").strip()[:4000] for k in ("role", "linkedin", "background", "source")}}

        def change(data):
            people_ = [x for x in data.get("founders_list", []) if x["name"] not in (old, name)]
            data["founders_list"] = people_ + [item]
            data["founders"] = ", ".join(x["name"] for x in data["founders_list"])
        self.patch(cid, change)
        self.log(cid, f"Updated founder: {name}")

    def drop_founder(self, cid, name):
        def change(data):
            data["founders_list"] = [x for x in data.get("founders_list", []) if x["name"] != name]
            data["not_founders"] = data.get("not_founders", []) + [name]
            data["founders"] = ", ".join(x["name"] for x in data["founders_list"])
        self.patch(cid, change)

    def add_round(self, cid, f):
        if not is_date(f.get("published")):
            raise Problem("Pick the date of the round")
        names = lambda k: [x.strip()[:60] for x in str(f.get(k) or "").split(",") if x.strip()]
        item = {"published": f["published"], "amount_text": str(f.get("amount") or "")[:40], "stage": str(f.get("stage") or "")[:20],
                "leads": names("leads"), "investors": names("investors"), "articles": [], "own": True}
        self.patch(cid, lambda d: d.update(own_rounds=d.get("own_rounds", []) + [item]))
        self.log(cid, f"Added a past round from {f['published']}")

    def drop_round(self, cid, index):
        self.patch(cid, lambda d: d.update(own_rounds=[x for i, x in enumerate(d.get("own_rounds", [])) if i != index]))

    # ----- playbook -----
    def tick(self, cid, key, done):
        self.patch(cid, lambda d: d.setdefault("steps_done", {}).update({key: bool(done)}))

    def add_step(self, stage, title):
        if stage not in PIPELINE or stage == "Passed" or not str(title or "").strip():
            raise Problem("Pick a stage and describe the step")
        extra = self.kv("extra_steps", {})
        extra.setdefault(stage, []).append({"key": "x" + hashlib.sha1((title + now()).encode("utf-8")).hexdigest()[:8], "title": title.strip()[:200]})
        self.set_kv("extra_steps", extra)

    def drop_step(self, key):
        self.set_kv("extra_steps", {s: [x for x in xs if x["key"] != key] for s, xs in self.kv("extra_steps", {}).items()})

    # ----- news about companies we follow -----
    def save_coverage(self, cid, mentions):
        """Returns the headlines not seen before. The first look at a company only sets the baseline."""
        fresh = []

        def change(data):
            old = data.get("coverage")
            seen = {m["headline"] for m in old or []}
            new = [{**m, "seen": now()} for m in mentions if m["headline"] not in seen]
            if old is not None:
                fresh.extend(new)
            data["coverage"] = ([{**m, "fresh": old is not None} for m in new] + (old or []))[:60]
        with self.lock:  # keep the 'updated' date: automatic news is not the analyst working on the company
            was = self.q("SELECT updated FROM companies WHERE id=?", cid)[0]["updated"]
            self.patch(cid, change)
            self.run("UPDATE companies SET updated=? WHERE id=?", was, cid)
        return fresh

    def coverage(self, days=14):
        since, out = (datetime.now() - timedelta(days=days)).isoformat(), []
        for r in self.q("SELECT id,name,data FROM companies WHERE pipeline!='Passed'"):
            out += [{**m, "company_id": r["id"], "company": r["name"]} for m in json.loads(r["data"]).get("coverage", []) if m.get("fresh") and m["seen"] > since]
        return sorted(out, key=lambda m: m["seen"], reverse=True)[:12]

    def set_check(self, cid, check_id, status=None, comment=None):
        if status is not None and status not in CHECK_STATUS:
            raise Problem("Unknown status")

        def change(data):
            for c in data.get("checks", []):
                if c["id"] == check_id:
                    if status is not None:
                        c["status"] = status
                    if comment is not None:
                        c["comment"] = str(comment)[:3000]
        self.patch(cid, change)

    def add_check(self, cid, area, question):
        if not str(question or "").strip():
            raise Problem("Write the question first")
        self.patch(cid, lambda d: d.setdefault("checks", []).append(
            {"id": "u" + hashlib.sha1((question + now()).encode("utf-8")).hexdigest()[:8], "area": str(area or "Other").strip()[:40],
             "question": question.strip()[:400], "label": "your question", "evidence": [], "status": "open", "comment": "", "origin": "own"}))

    def add_link(self, cid, link):
        if not str(link.get("url", "")).startswith(("http://", "https://")):
            raise Problem("That link has no web address")
        item = {k: str(link.get(k, ""))[:400] for k in ("kind", "title", "url", "detail")}
        self.patch(cid, lambda d: d.update(links=[x for x in d.get("links", []) if x["url"] != item["url"]] + [item]))
        self.log(cid, f"Saved {item['kind']}: {item['title']}")

    def drop_link(self, cid, url):
        self.patch(cid, lambda d: d.update(links=[x for x in d.get("links", []) if x["url"] != url]))

    # ----- notes, tasks, portfolio -----
    def save_note(self, cid, note_id, title, kind, html, was=None):
        title = str(title or "").strip()[:200] or "Untitled note"
        kind = kind if kind in NOTE_KINDS else "General"
        if note_id:
            n = self.q("SELECT updated FROM notes WHERE id=? AND company_id=?", note_id, cid)
            if not n:
                raise Problem("That note was deleted. Copy your text into a new note.")
            if was and n[0]["updated"] != was:
                raise Problem("Someone else changed this note while you were writing. Copy your text, close this, and open the note again.")
            self.run("UPDATE notes SET title=?, kind=?, html=?, updated=? WHERE id=? AND company_id=?", title, kind, html, now(), note_id, cid)
            return note_id
        nid = self.run("INSERT INTO notes(company_id,kind,title,html,created,updated,author) VALUES(?,?,?,?,?,?,?)", cid, kind, title, html, now(), now(), self.who())
        self.log(cid, f"Wrote note: {title}")
        return nid

    def add_task(self, title, due="", cid=None, who=None):
        if not str(title or "").strip():
            raise Problem("Write what needs doing")
        if due and not is_date(due):
            raise Problem("Pick a valid date")
        return self.run("INSERT INTO tasks(company_id,title,due,created,who) VALUES(?,?,?,?,?)", cid or None, title.strip()[:300], due or "", now(),
                        str(who or "")[:80])

    def tasks(self):
        return self.q("SELECT t.*, c.name company FROM tasks t LEFT JOIN companies c ON c.id=t.company_id "
                      "WHERE t.done=0 ORDER BY t.due='', t.due, t.id")

    def save_metric(self, cid, m):
        month = str(m.get("month") or "")
        if not is_date(month + "-01"):
            raise Problem("Pick the month")

        def num(k):
            v = m.get(k)
            if v in (None, ""):
                return None
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise Problem(f"{k.capitalize()} must be a number")
            if v < 0:
                raise Problem(f"{k.capitalize()} cannot be negative")
            return v
        hc = num("headcount")
        vals = [num("revenue"), num("burn"), num("cash"), None if hc is None else int(hc)]
        self.run("INSERT OR REPLACE INTO metrics VALUES(?,?,?,?,?,?,?)", cid, month, *vals, str(m.get("note") or "")[:1000])
        self.log(cid, f"Updated numbers for {month}")

    def portfolio(self, today=None):
        today = today or date.today()
        out = []
        for c in self.companies():
            if c["pipeline"] != "Invested":
                continue
            m = self.q("SELECT * FROM metrics WHERE company_id=? ORDER BY month", c["id"])
            last, prev = (m[-1] if m else None), (m[-2] if len(m) > 1 else None)
            runway = round(last["cash"] / last["burn"], 1) if last and last["cash"] is not None and last["burn"] else None
            alerts = []
            if runway is not None and runway < 6:
                alerts.append(f"Only {runway:g} months of cash left")
            if last and prev and last["revenue"] is not None and prev["revenue"] and last["revenue"] < prev["revenue"] * 0.9:
                alerts.append(f"Revenue fell {round(100 - 100 * last['revenue'] / prev['revenue'])}% since {month_name(prev['month'])}")
            if not last:
                alerts.append("No numbers yet")
            elif date.fromisoformat(last["month"] + "-01") < (today.replace(day=1) - timedelta(days=62)).replace(day=1):
                alerts.append(f"No update since {month_name(last['month'])}")
            out.append({**c, "metrics": m, "runway": runway, "alerts": alerts})
        return out

    # ----- backup -----
    def backup(self):
        b = {"vcbench": 2, "saved": now(), **{t: self.q(f"SELECT * FROM {t}") for t in TABLES}}
        for r in b["kv"]:  # keys to paid services never leave in a backup file
            if r["key"] == "settings":
                r["value"] = json.dumps({k: v for k, v in json.loads(r["value"]).items() if k != "ai_key"}, ensure_ascii=False)
        return b

    def restore(self, b):
        """Replace everything, or change nothing if the file is damaged."""
        if not isinstance(b, dict) or b.get("vcbench") != 2:
            raise Problem("That is not a vcbench backup file")
        key = self.settings()["ai_key"]
        try:
            with self.lock, self.db:
                for t in TABLES:
                    cols = [r["name"] for r in self.db.execute(f"PRAGMA table_info({t})")]
                    self.db.execute(f"DELETE FROM {t}")
                    for row in b[t] if t in b or t != "votes" else []:  # votes are new in version 4
                        self.db.execute(f"INSERT INTO {t}({','.join(cols)}) VALUES({','.join('?' * len(cols))})", [row.get(c) for c in cols])
        except (KeyError, AttributeError, TypeError, sqlite3.Error) as e:
            raise Problem(f"The backup file is damaged, so nothing was changed ({type(e).__name__})")
        if key:
            self.set_kv("settings", {**self.kv("settings", {}), "ai_key": key})
