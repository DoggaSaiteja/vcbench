"""The portal's web server. On a laptop it listens only on this computer (127.0.0.1).
As a team portal it runs on a host behind HTTPS, and everything except the sign-in page needs an account.

Two guards stop other websites from reaching it through your browser: the Host
header must be local, and every change needs a header that other sites cannot send."""
import hashlib
import json
import os
import re
import threading
import traceback
import urllib.parse
import urllib.request
import time
import webbrowser
from datetime import date, datetime, timedelta
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__, autopilot, docs, http, market, news, papers, people, playbook, reports, repos
from .accounts import ROLES, Accounts
from .store import VERDICTS, CHECK_STATUS, MEMO_SECTIONS, NOTE_KINDS, PIPELINE, Problem, now

STATIC = Path(__file__).resolve().parent / "static"
MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
        ".woff2": "font/woff2", ".svg": "image/svg+xml"}
CSP = ("default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'none'; "
       "frame-ancestors 'none'; form-action 'self'")
MAX_BODY = 60_000_000


class App:
    def __init__(self, store, demo=False, site=""):
        self.store, self.demo, self.jobs = store, demo, {}
        self.turns, self.tried = threading.Semaphore(2), set()
        self.quit = None  # set on a laptop, where the portal can be closed from the page
        self.id = hashlib.sha256(f"{__version__}{store.path.resolve()}".encode("utf-8")).hexdigest()[:16]
        self.site = site.rstrip("/")  # the public address of a team portal, or "" on a laptop
        self.team = Accounts(store) if site else None
        if site:
            store.news_source, http.PUBLIC_ONLY = "gdelt", True

    def mine(self, key):
        """Searches belong to the person who ran them, not to the whole team."""
        return f"{key}-{self.store.user['id']}" if self.store.user and key in ("papers", "repos", "investor") else key

    # ----- slow work runs in the background, and the page asks how it is going -----
    def start(self, key, fn):
        key, user = self.mine(key), self.store.user
        news.SOURCE = self.store.settings()["news_source"]
        j = self.jobs.get(key)
        if j and j["state"] == "running":
            return
        j = self.jobs[key] = {"state": "running", "message": "Starting", "result": None}

        def go():
            self.store.me.user = user
            try:
                j["result"] = fn(lambda msg: j.update(message=msg))
                j["state"] = "done"
            except (Problem, http.FetchError, ValueError) as e:
                j.update(state="failed", message=str(e)[:1].upper() + str(e)[1:])
            except Exception as e:
                traceback.print_exc()
                j.update(state="failed", message=f"Something went wrong ({type(e).__name__}). Details are in data/portal.log, or in the window that started the portal.")
        threading.Thread(target=go, daemon=True).start()

    def refresh(self, say):
        s = self.store.settings()
        say("Reading feeds")
        res = news.fetch_all(s["queries"], s["feeds"], lambda i, n, _: say(f"Read {i} of {n} feeds"))
        added = self.store.add_articles([it for r in res for it in r["items"]])
        feeds = [{"label": r["label"], "source": r["source"], "count": len(r["items"]), "error": r["error"]} for r in res]
        out = {"at": now(), "added": added, "feeds": feeds, "mentions": 0}
        if any(not f["error"] for f in feeds):
            out["mentions"] = self.watch(say)
            self.store.set_kv("last_refresh", out)
        return out

    def watch(self, say):
        """Look for new stories about the companies being followed, at most 25 per run."""
        live = sorted(self.store.companies(), key=lambda c: c["pipeline"] == "Passed")[:25]  # passed ones too, for the second look
        n = 0
        for i, c in enumerate(live, 1):
            say(f"News about your companies, {i} of {len(live)}")
            want = " ".join(news.norm(c["name"]))
            try:
                items = news.search(f'"{c["name"]}"', 30, ttl=3)
            except Exception:
                continue  # a missed look is repeated at the next fetch
            hits = [{"headline": news.clean_title(x["title"]), "link": x["link"], "published": x["published"]} for x in items
                    if want in " ".join(re.findall(r"[a-z0-9]+", x["title"].lower()))]
            n += len(self.store.save_coverage(c["id"], hits[:20]))
        return n

    def due(self, at=None):
        """Is it time for an automatic fetch?"""
        hours, last = self.store.settings()["auto_hours"], (self.store.kv("last_refresh") or {}).get("at", "")
        if self.demo or not hours:
            return False
        try:
            return (at or datetime.now()) - datetime.fromisoformat(last) >= timedelta(hours=hours)
        except ValueError:
            return True

    def keep_fresh(self):
        """Runs while the portal is open. It fetches at once if the last fetch is old, then checks every few
        minutes. After a failure it waits half an hour, so an offline laptop does not hammer the feeds."""
        tried = 0.0
        while True:
            try:
                if not self.demo:
                    self.store.snapshot()
                if not self.demo and self.store.settings()["auto_research"]:  # tracked before, but never researched
                    waiting = [c for c in self.store.to_research() if c not in self.tried]
                    if waiting:
                        self.added(waiting[0])
                if self.due() and time.time() - tried > 1800:
                    tried = time.time()
                    self.start("refresh", self.refresh)
            except Exception:
                traceback.print_exc()
            time.sleep(120)

    def evidence(self, cid):
        """Research a company and write its report, two companies at a time."""
        if self.demo:
            raise Problem("Sample companies are invented, so there is nothing to research. Try this in the normal portal.")
        self.store.company(cid, light=True)

        def go(say):
            say("Waiting for another company to finish")
            with self.turns:
                return autopilot.run(self.store, cid, say)
        self.start(f"evidence-{cid}", go)

    def added(self, cid):
        """A company was just tracked, so the work starts without being asked."""
        if self.store.settings()["auto_research"] and not self.demo and cid in self.store.to_research():
            self.tried.add(cid)
            self.evidence(cid)
        return {"company_id": cid}

    def bootstrap(self):
        st = self.store
        st.visit()
        deals, skipped = st.deals()
        me, settings = st.user, st.settings()
        if me and me["role"] != "Partner":
            settings["openalex_key"] = "set" if settings["openalex_key"] else ""
        settings["ai_key"] = "saved" if st.ai_key() else ""  # the key itself never goes back to a browser
        voted = {r["company_id"] for r in st.q("SELECT company_id FROM votes WHERE user_id=?", me["id"] if me else 0)}
        return {"me": me, "team": bool(self.team), "site": self.site, "people": [u for u in self.team.users() if u["active"]] if self.team else [],
                "vote_on": [c["id"] for c in st.companies() if c["pipeline"] == "Committee" and c["id"] not in voted] if not me or me["role"] == "Partner" else [],
                "second_look": st.second_look(deals), "coverage": st.coverage(), "version": __version__, "demo": self.demo, "deals": deals, "skipped": skipped, "companies": st.companies(),
                "tasks": st.tasks(), "portfolio": st.portfolio(), "settings": settings, "want": st.want(), "last_refresh": st.kv("last_refresh"),
                "today": date.today().isoformat(), "lists": {
                    "pipeline": PIPELINE, "sectors": [*news.SECTORS, news.OTHER], "stages": news.STAGE_NAMES, "check_status": CHECK_STATUS,
                    "note_kinds": NOTE_KINDS, "verdicts": VERDICTS, "roles": ROLES, "memo": [{"key": k, "title": t, "hint": h} for k, t, h in MEMO_SECTIONS]}}

    # ----- API -----
    def get(self, path, qs):
        st = self.store
        if path == "/api/ping":
            return {"app": "vcbench", "id": self.id}
        if path == "/api/pulse":
            j = self.jobs.get("refresh") or {"state": "none", "message": ""}
            return {"at": (st.kv("last_refresh") or {}).get("at"), "running": j["state"] == "running", "message": j["message"]}
        if path == "/api/playbook":
            return playbook.guide(st)
        if path == "/api/bootstrap":
            return self.bootstrap()
        if m := re.fullmatch(r"/api/company/(\d+)", path):
            c = st.company(int(m[1]))
            j = self.jobs.get(f"evidence-{c['id']}")
            c["working"] = j["message"] if j and j["state"] == "running" else ""
            c.pop("drafts", None)
            if self.team:
                c["shares"] = self.team.shares(c["id"])
            if c.get("market"):
                c["market_result"] = market.analyse(c["market"])
            return c
        if m := re.fullmatch(r"/api/job/([\w-]+)", path):
            return self.jobs.get(self.mine(m[1])) or {"state": "none"}
        return None

    def allowed(self, path):
        """Viewers read. Only partners change settings, people, the shared steps, or remove things for good."""
        me = self.store.user
        if not me or me["role"] == "Partner":
            return
        if me["role"] == "Viewer" and path not in ("/api/market/compute", "/api/playbook/tick", "/api/want"):
            raise Problem("Your account can read but not change things. Ask a partner if you need more.")
        if re.match(r"/api/(settings|restore|team/|playbook/(add|drop))|/api/company/\d+/(delete|vote)$", path):
            raise Problem("Only partners can do that")

    def team_post(self, path, b):
        t = self.team
        if path == "/api/team/invite":
            return {"link": f"{self.site}/join/{t.invite(b.get('role'))}"}
        if path == "/api/team/reset":
            return {"link": f"{self.site}/join/{t.reset(int(b['id']))}"}
        if path == "/api/team/change":
            t.change(int(b["id"]), b.get("role"), b.get("active"))
            return {"ok": True}
        return None

    def post(self, path, b):
        st = self.store
        self.allowed(path)
        if self.team and path.startswith("/api/team/"):
            return self.team_post(path, b)
        if path == "/api/quit":
            if not self.quit:
                raise Problem("The team portal cannot be closed from here")
            self.quit()
        elif path == "/api/refresh":
            if self.demo:
                raise Problem("This is the sample portal, so it does not fetch news. Start the normal portal for live deals.")
            self.start("refresh", self.refresh)
        elif path == "/api/settings":
            out = st.save_settings(b)
            return {**out, "ai_key": "saved" if out["ai_key"] else ""}
        elif path == "/api/want":
            return st.save_want(b)
        elif path == "/api/playbook/tick":
            st.set_kv(playbook.path_key(st), {**st.kv(playbook.path_key(st), {}), str(b["key"])[:40]: bool(b.get("done"))})
        elif path == "/api/playbook/add":
            st.add_step(b.get("stage"), b.get("title"))
        elif path == "/api/playbook/drop":
            st.drop_step(b.get("key"))
        elif path == "/api/investor":
            name = str(b.get("name") or "").strip()[:80]
            if not name:
                raise Problem("Type an investor's name")
            self.start("investor", lambda say: self.investor(name, say))
        elif path == "/api/deal/track":
            return self.added(st.track(b["id"]))
        elif path == "/api/deal/hide":
            st.hide_deal(b["id"], b.get("hidden", True))
        elif path == "/api/deal/fix":
            st.fix_deal(b["id"], b)
        elif path == "/api/company":
            cid = st.add_company(b.get("name"), {})
            st.update_company(cid, {k: v for k, v in b.items() if k != "name" and v})
            return self.added(cid)
        elif path == "/api/task":
            return {"id": st.add_task(b.get("title"), b.get("due"), b.get("company_id"), b.get("who"))}
        elif path == "/api/task/done":
            st.run("UPDATE tasks SET done=? WHERE id=?", int(bool(b.get("done", True))), int(b["id"]))
        elif path == "/api/market/compute":
            return market.analyse(b)
        elif path == "/api/research/papers":
            self.start("papers", lambda say: self.papers(b, say))
        elif path == "/api/research/repos":
            self.start("repos", lambda say: self.repos(b))
        elif path == "/api/restore":
            st.restore(b)
        elif m := re.fullmatch(r"/api/company/(\d+)/(\w+)", path):
            return self.company_post(int(m[1]), m[2], b)
        else:
            return None
        return {"ok": True}

    def company_post(self, cid, what, b):
        st = self.store
        st.company(cid)  # a clear error if it was deleted in another tab
        if what == "update":
            st.update_company(cid, b)
        elif what == "missing":
            return {"steps": playbook.missing(st.company(cid, light=True), b.get("to"), st.kv("extra_steps", {}))}
        elif what == "tick":
            st.tick(cid, str(b["key"])[:40], b.get("done"))
        elif what == "founder":
            st.save_founder(cid, b.get("old"), b)
        elif what == "dropfounder":
            st.drop_founder(cid, b.get("name"))
        elif what == "round":
            st.add_round(cid, b)
        elif what == "approve":
            st.approve(cid, b.get("path"))
        elif what == "vote":
            st.vote(cid, b.get("verdict"), b.get("score"), b.get("reason"))
        elif what == "lookedagain":
            st.looked_again(cid)
        elif what == "share":
            if not self.team:
                raise Problem("Links need the shared team portal. See SETUP.md.")
            return {"link": f"{self.site}/s/{self.team.share(cid, b.get('kind'), b.get('name'), b)}"}
        elif what == "endshare" and self.team:
            self.team.end_share(cid, int(b["id"]))
        elif what == "dropround":
            st.drop_round(cid, int(b["index"]))
        elif what == "move":
            st.move(cid, b.get("to"), b.get("reason", ""))
        elif what == "delete":
            st.delete_company(cid)
        elif what == "evidence":
            self.evidence(cid)
        elif what == "check":
            st.set_check(cid, b["id"], b.get("status"), b.get("comment"))
        elif what == "question":
            st.add_check(cid, b.get("area"), b.get("question"))
        elif what == "note":
            html = docs.clean(b.get("html"))
            return {"id": st.save_note(cid, b.get("id"), b.get("title"), b.get("kind"), html, b.get("was"))}
        elif what == "deletenote":
            st.run("DELETE FROM notes WHERE id=? AND company_id=?", int(b["id"]), cid)
        elif what == "memo":
            if b.get("key") not in {k for k, _, _ in MEMO_SECTIONS}:
                raise Problem("Unknown memo section")
            html = docs.clean(b.get("html"))
            st.save_memo(cid, b["key"], html, b.get("was"))
            return {"html": html}
        elif what == "market":
            model = market.clean(b)
            st.patch(cid, lambda d: d.update(market=model))
            return market.analyse(model)
        elif what == "link":
            st.add_link(cid, b)
        elif what == "droplink":
            st.drop_link(cid, b.get("url"))
        elif what == "metric":
            st.save_metric(cid, b)
        else:
            return None
        return {"ok": True}

    def investor(self, name, say):
        say(f"Reading what {name} has backed")
        out, problems = people.investor(name, self.store.deals()[0])
        return {**out, "problems": problems}

    def papers(self, b, say):
        q = str(b.get("query") or "").strip()[:300]
        if not q:
            raise Problem("Type a topic first")
        if not re.search(r"\b(all|ti|abs|au|cat):", q):  # plain words become a proper arXiv query
            terms = re.findall(r'"[^"]+"|\S+', q.replace("“", '"').replace("”", '"'))
            q = " AND ".join(f"all:{t}" for t in terms)
        say("Reading recent papers from arXiv")
        xml = http.get(papers.arxiv_url(q, 50))
        ps = papers.parse_arxiv(xml)
        out = {"query": q, "total": papers.total_results(xml), "papers": ps, "authors": papers.top_authors(ps)[:12], "trend": []}
        if b.get("trend") and ps:
            say("Counting papers per quarter. arXiv asks for a pause between requests, so this takes about 30 seconds")
            out["trend"] = papers.trend(q)
        return out

    def repos(self, b):
        q = str(b.get("query") or "").strip()[:200]
        if not q:
            raise Problem("Type a topic or an organisation first")
        if b.get("org"):
            return {"rows": repos.org_repos(q)}
        return {"rows": repos.search(q, (date.today() - timedelta(days=365)).isoformat())}

    # ----- documents and downloads: (filename, type, bytes) -----
    def document(self, path):
        st, s = self.store, self.store.settings()
        if path == "/export/deals.csv":
            return "deals.csv", "text/csv", reports.deals_csv(st)
        if path == "/export/pipeline.csv":
            return "pipeline.csv", "text/csv", reports.pipeline_csv(st)
        if path == "/export/backup.json":
            if st.user and st.user["role"] != "Partner":
                raise Problem("Only partners can download the backup")
            return (f"vcbench-backup-{date.today()}.json", "application/json",
                    json.dumps(st.backup(), ensure_ascii=False).encode("utf-8"))
        m = re.fullmatch(r"/(print|export)/(memo|questions|prep|note|brief)(?:/(\d+))?(?:/(\d+))?(?:\.docx)?", path)
        if not m or (m[2] != "brief" and not m[3]):
            return None
        kind, c = m[2], None
        if kind == "brief":
            title, sub, html = reports.brief(st)
        else:
            c = st.company(int(m[3]))
            if kind == "note":
                n = next((n for n in c["notes"] if str(n["id"]) == m[4]), None)
                if not n:
                    raise Problem("That note was deleted")
                title, sub, html = reports.note(c, n, s)
            else:
                title, sub, html = getattr(reports, kind)(c, s)
        if m[1] == "print":
            word = path.replace("/print/", "/export/") + ".docx"
            return None, "text/html; charset=utf-8", docs.page(title, sub, html, reports.footer(s), word).encode("utf-8")
        name = re.sub(r"[^\w -]+", "", title).strip().replace(" ", "-") or "document"
        return (f"{name}.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                docs.docx(title, sub, html, reports.footer(s)))


class Handler(BaseHTTPRequestHandler):
    app = None
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def reply(self, code, ctype, body, extra=None):
        self.send_response(code)
        head = {"Content-Type": ctype, "Content-Length": str(len(body)), "Content-Security-Policy": CSP, "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", **(extra or {})}
        if self.app.site.startswith("https"):
            head["Strict-Transport-Security"] = "max-age=31536000"
        for k, v in head.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def json(self, obj, code=200):
        self.reply(code, "application/json; charset=utf-8", json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def local(self):
        """Is this request addressed to us? Another website pointing its own name at this server is refused."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].lower()
        return host in ("127.0.0.1", "localhost") or (self.app.site and host == urllib.parse.urlparse(self.app.site).hostname)

    def token(self):
        try:
            c = SimpleCookie(self.headers.get("Cookie") or "").get("vcbench")
            return c.value if c else ""
        except CookieError:
            return ""

    def cookie(self, token):
        secure = "; Secure" if self.app.site.startswith("https") else ""
        age = 14 * 86400 if token else 0
        return {"Set-Cookie": f"vcbench={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={age}{secure}"}

    def page(self, name):
        self.reply(200, MIME[".html"], (STATIC / name).read_bytes(), {"X-Robots-Tag": "noindex"})

    def guard(self, fn):
        self.app.store.me.user = None  # a connection can carry several requests, so never keep the last person
        try:
            if not self.local():
                self.close_connection = True
                return self.json({"error": "This address is not part of the portal"}, 403)
            fn()
        except (Problem, ValueError) as e:
            self.json({"error": str(e)}, 400)
        except (KeyError, TypeError) as e:
            self.json({"error": f"The request was incomplete ({type(e).__name__})"}, 400)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            traceback.print_exc()
            self.json({"error": f"Something went wrong ({type(e).__name__}). Details are in data/portal.log, or in the window that started the portal."}, 500)

    def do_GET(self):
        if self.path == "/healthz":  # hosting services ask this to see that the portal is up
            return self.reply(200, "text/plain", b"ok")
        self.guard(self._get)

    def _get(self):
        path, team = urllib.parse.urlparse(self.path).path, self.app.team
        if team and not path.startswith("/static/"):
            if m := re.fullmatch(r"/s/([\w-]{20,60})", path):
                return self.shared(m[1])
            if m := re.fullmatch(r"/api/s/([\w-]{20,60})", path):
                return self.json(team.share_view(m[1]))
            if m := re.fullmatch(r"/api/join/([\w-]{20,60})", path):
                i = team.look(m[1])
                return self.json({"role": i["role"], "name": i["name"], "email": i["email"]})
            user = team.who(self.token())
            if path.startswith("/join/") or (not user and path == "/"):
                return self.page("auth.html")
            if not user and path != "/api/ping":
                return self.json({"error": "Sign in first", "signin": True}, 401)
            self.app.store.me.user = user
        if path == "/" or path.startswith("/static/"):
            f = (STATIC / ("index.html" if path == "/" else path[8:])).resolve()
            if STATIC not in f.parents or not f.is_file() or f.suffix not in MIME:
                return self.json({"error": "Not found"}, 404)
            return self.reply(200, MIME[f.suffix], f.read_bytes())
        if path.startswith("/api/"):
            out = self.app.get(path, {})
            return self.json(out) if out is not None else self.json({"error": "Not found"}, 404)
        doc = self.app.document(path)
        if not doc:
            return self.json({"error": "Not found"}, 404)
        name, ctype, body = doc
        extra = {"Content-Disposition": f"attachment; filename*=UTF-8''{urllib.parse.quote(name)}"} if name else {}
        self.reply(200, ctype, body, extra)

    def shared(self, token):
        try:
            s = self.app.team.open_share(token)
        except Problem:
            return self.page("share.html")
        if s["kind"] != "memo":
            return self.page("share.html")
        st = self.app.store
        title, sub, html = reports.memo(st.company(s["company_id"]), st.settings())
        body = docs.page(title, sub, html, f"Shared with {s['name']}. {reports.footer(st.settings())}", "")
        self.reply(200, MIME[".html"], body.encode("utf-8"), {"X-Robots-Tag": "noindex"})

    def do_POST(self):
        self.guard(self._post)

    def _post(self):
        n = int(self.headers.get("Content-Length") or 0)
        small = self.app.team and not self.app.team.who(self.token())  # strangers may only send small requests
        if self.headers.get("X-Vcbench") != "1" or n > (300_000 if small else MAX_BODY):
            self.close_connection = True
            return self.json({"error": "Request refused"}, 403)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            raise Problem("That file or request could not be read")
        body, path, team = body if isinstance(body, dict) else {}, urllib.parse.urlparse(self.path).path, self.app.team
        if team:
            if path == "/api/login":
                return self.signed_in(team.login(body.get("email"), body.get("password")))
            if m := re.fullmatch(r"/api/join/([\w-]{20,60})", path):
                return self.signed_in(team.join(m[1], body.get("name"), body.get("email"), body.get("password")))
            if m := re.fullmatch(r"/api/s/([\w-]{20,60})", path):
                return self.json(team.share_save(m[1], body))
            if path == "/api/logout":
                team.logout(self.token())
                return self.signed_in("")
            self.app.store.me.user = team.who(self.token())
            if not self.app.store.user:
                return self.json({"error": "Your sign-in has expired. Sign in again.", "signin": True}, 401)
        out = self.app.post(path, body)
        self.json(out) if out is not None else self.json({"error": "Not found"}, 404)


    def signed_in(self, token):
        self.reply(200, "application/json; charset=utf-8", b'{"ok": true}', self.cookie(token))


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"  # on Windows this would let two portals share a port


def ours(port, me):
    """Is this same portal (same version, same data) already open on that port?"""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=2) as r:
            return json.load(r).get("id") == me
    except Exception:
        return False


def serve(store, port=8765, demo=False, open_browser=True):
    Handler.app = App(store, demo)
    for p in range(port, port + 20):
        try:
            srv = Server(("127.0.0.1", p), Handler)
            break
        except OSError:
            if ours(p, Handler.app.id):  # opened twice: just show it again
                print(f"The portal is already running: http://127.0.0.1:{p}")
                if open_browser:
                    webbrowser.open(f"http://127.0.0.1:{p}")
                return
    else:
        raise SystemExit("No free port found. Close other programs and try again.")
    Handler.app.quit = lambda: threading.Timer(0.3, srv.shutdown).start()
    url = f"http://127.0.0.1:{p}"
    threading.Thread(target=Handler.app.keep_fresh, daemon=True).start()
    print(f"\n  vcbench is running at {url}\n  News updates by itself while it is running. To stop it, click Close portal in the page.\n")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    http.CLOSING.set()
    srv.server_close()
    print("Stopped.")


def serve_team(store, site, port, host="0.0.0.0"):
    """The shared portal. site is the address people type, and it must be HTTPS unless you are only trying it here."""
    u = urllib.parse.urlparse(site)
    if u.scheme != "https" and u.hostname not in ("localhost", "127.0.0.1"):
        raise SystemExit("A shared portal needs an https:// address, or passwords and notes would travel unprotected. Set VCBENCH_URL.")
    Handler.app = App(store, site=site)
    srv = Server((host if u.scheme == "https" else "127.0.0.1", port), Handler)
    threading.Thread(target=Handler.app.keep_fresh, daemon=True).start()
    print(f"\n  vcbench team portal: {site}", flush=True)
    first = Handler.app.team.first_link()
    if first:
        print(f"  Nobody has an account yet. Open this link once to create the first partner:\n  {Handler.app.site}/join/{first}\n", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")
