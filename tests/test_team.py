"""The shared portal: accounts, roles, private links, votes, and the business-safe news source."""
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from vcbench import accounts, http, news, reports, server
from vcbench.store import Problem, Store

PW = "correct horse battery"


class Team(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rounds, accounts.ROUNDS = accounts.ROUNDS, 1000  # keeps the tests quick

    @classmethod
    def tearDownClass(cls):
        accounts.ROUNDS = cls.rounds

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.st = Store(Path(self.tmp.name) / "t.db")
        self.st.save_settings({"auto_research": False})
        self.app = server.Handler.app = server.App(self.st, site="http://localhost")
        self.t = self.app.team
        self.srv = server.Server(("127.0.0.1", 0), server.Handler)
        self.base = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.partner = self.join(self.t.first_link(), "Priya", "p@f.in")

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.st.db.close()
        self.tmp.cleanup()
        http.PUBLIC_ONLY, news.SOURCE = False, "google"

    def call(self, path, body=None, cookie="", extra=None):
        req = urllib.request.Request(self.base + path, None if body is None else json.dumps(body).encode(),
                                     {"X-Vcbench": "1", "Cookie": f"vcbench={cookie}", **(extra or {})})
        try:
            with urllib.request.urlopen(req) as r:
                self.headers = r.headers
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")

    def join(self, token, name, email):
        code, _ = self.call(f"/api/join/{token}", {"name": name, "email": email, "password": PW})
        self.assertEqual(code, 200)
        return self.headers["Set-Cookie"].split(";")[0].split("=")[1]

    def member(self, role, name="Asha", email="a@f.in"):
        return self.join(self.t.invite(role), name, email)

    def test_nothing_is_visible_without_signing_in(self):
        self.st.add_company("Secret Co")
        for path in ("/api/bootstrap", "/api/company/1", "/export/backup.json", "/print/memo/1", "/export/deals.csv", "/print/brief", "/api/job/refresh"):
            code, body = self.call(path)
            self.assertEqual(code, 401, path)
            self.assertNotIn("Secret", body)
        self.assertEqual(self.call("/api/company", {"name": "x"})[0], 401)
        self.assertIn("auth.js", self.call("/")[1])
        self.assertEqual(self.call("/api/bootstrap", cookie=self.partner, extra={"Host": "evil.com"})[0], 403)

    def test_passwords_and_tokens_are_not_stored(self):
        dump = json.dumps(self.st.q("SELECT * FROM users") + self.st.q("SELECT * FROM sessions"))
        self.assertNotIn(PW, dump)
        self.assertNotIn(self.partner, dump)
        self.assertNotIn("users", self.st.backup())

    def test_cookie_is_locked_down_on_https(self):
        self.app.site = "https://localhost"
        self.call("/api/login", {"email": "P@f.in", "password": PW})
        for flag in ("HttpOnly", "SameSite=Lax", "Secure"):
            self.assertIn(flag, self.headers["Set-Cookie"])

    def test_guessing_is_stopped(self):
        for _ in range(8):
            self.assertEqual(self.call("/api/login", {"email": "p@f.in", "password": "wrong"})[0], 400)
        self.assertIn("Too many", self.call("/api/login", {"email": "p@f.in", "password": PW})[1])

    def test_invites_work_once_and_resets_sign_out_other_devices(self):
        token = self.t.invite("Analyst")
        self.join(token, "Asha", "a@f.in")
        self.assertEqual(self.call(f"/api/join/{token}", {"name": "B", "email": "b@f.in", "password": PW})[0], 400)
        uid = self.t.users()[0]["id"] if self.t.users()[0]["name"] == "Asha" else self.t.users()[1]["id"]
        old = self.call("/api/login", {"email": "a@f.in", "password": PW}) and self.headers["Set-Cookie"].split(";")[0].split("=")[1]
        self.call(f"/api/join/{self.t.reset(uid)}", {"password": "a new long password"})
        self.assertEqual(self.call("/api/bootstrap", cookie=old)[0], 401)
        self.assertEqual(self.call("/api/login", {"email": "a@f.in", "password": PW})[0], 400)

    def test_roles(self):
        analyst, viewer = self.member("Analyst"), self.member("Viewer", "Vik", "v@f.in")
        self.assertEqual(self.call("/api/company", {"name": "Alpha"}, analyst)[0], 200)
        for path, body in (("/api/settings", {"firm": "x"}), ("/api/restore", {}), ("/api/team/invite", {"role": "Partner"}), ("/api/company/1/delete", {}),
                           ("/api/company/1/vote", {"verdict": "Invest", "score": 5, "reason": "x"}), ("/api/playbook/add", {"stage": "New", "title": "x"})):
            self.assertIn("Only partners", self.call(path, body, analyst)[1], path)
        self.assertEqual(self.call("/export/backup.json", cookie=analyst)[0], 400)
        self.assertEqual(self.call("/api/bootstrap", cookie=viewer)[0], 200)
        self.assertIn("can read but not change", self.call("/api/company/1/update", {"name": "y"}, viewer)[1])
        self.call("/api/settings", {"openalex_key": "SECRETKEY"}, self.partner)
        self.assertNotIn("SECRETKEY", self.call("/api/bootstrap", cookie=analyst)[1])

    def test_the_last_partner_cannot_be_removed(self):
        with self.assertRaises(Problem):
            self.t.change(1, active=False)

    def test_votes_stay_hidden_until_you_vote(self):
        second, analyst = self.member("Partner", "Rohan", "r@f.in"), self.member("Analyst")
        self.st.add_company("Alpha")
        self.call("/api/company/1/vote", {"verdict": "Pass", "score": 5, "reason": "SECRETREASON"}, self.partner)
        for who in (second, analyst):
            body = self.call("/api/company/1", cookie=who)[1]
            self.assertNotIn("SECRETREASON", body)
            self.assertIn('"count": 1', body)
        self.call("/api/company/1/vote", {"verdict": "Invest", "score": 3, "reason": "Team"}, second)
        self.assertIn("SECRETREASON", self.call("/api/company/1", cookie=second)[1])
        self.assertNotIn("SECRETREASON", self.call("/api/company/1", cookie=analyst)[1])
        self.st.move(1, "Passed", "No")
        self.assertIn("SECRETREASON", self.call("/api/company/1", cookie=analyst)[1])

    def founder_link(self):
        self.st.add_company("Alpha")
        self.st.set_check(1, "s0", "concern", "PRIVATE COMMENT")
        q = self.st.company(1)["checks"][0]["question"]
        link = json.loads(self.call("/api/company/1/share", {"kind": "founder", "name": "Meera", "questions": [q], "reply_by": "2027-01-10"}, self.partner)[1])["link"]
        return link.split("/s/")[1], q

    def test_founder_link_shows_only_what_was_chosen(self):
        token, q = self.founder_link()
        self.assertEqual(self.call(f"/s/{token}")[0], 200)
        body = self.call(f"/api/s/{token}")[1]
        self.assertIn(q[:20], body)
        for private in ("PRIVATE", "concern", self.st.company(1)["checks"][1]["question"]):
            self.assertNotIn(private, body)
        self.assertEqual(self.call(f"/api/s/{token}", {"answers": {q: "<b>We are three</b>", "made up question": "x"}, "send": True})[0], 200)
        k = self.st.company(1)["checks"][0]
        self.assertEqual((k["answers"][0]["by"], k["answers"][0]["text"], k["comment"]), ("Meera", "<b>We are three</b>", "PRIVATE COMMENT"))
        self.assertEqual([(t["title"][:14], t["due"]) for t in self.st.tasks()], [("Reply to Meera", "2027-01-10")])
        self.assertIn("&lt;b&gt;We are three", reports.prep(self.st.company(1), self.st.settings())[2])
        self.st.save_evidence(1, {}, [])  # new research must not lose the answers
        self.assertEqual(len(self.st.company(1)["checks"][0]["answers"]), 1)
        self.call(f"/api/s/{token}", {"answers": {q: "We are four"}, "send": True})  # a change replaces, and adds no second task
        self.assertEqual(([a["text"] for a in self.st.company(1)["checks"][0]["answers"]], len(self.st.tasks())), (["We are four"], 1))

    def test_a_link_opens_nothing_else_and_can_be_switched_off(self):
        token, _ = self.founder_link()
        self.assertEqual(self.call("/api/company/1", cookie=token)[0], 401)
        self.call("/api/company/1/endshare", {"id": 1}, self.partner)
        self.assertEqual(self.call(f"/api/s/{token}")[0], 400)

    def test_expert_review_becomes_a_note(self):
        self.st.add_company("Alpha")
        token = self.t.share(1, "expert", "Dr Iyer", {"ask": "Is it sound?"})
        self.assertIn("any link", self.call(f"/api/s/{token}", {"answers": {"Is it sound?": "Yes"}, "send": True})[1])
        self.call(f"/api/s/{token}", {"answers": {"Is it sound?": "Yes <script>"}, "conflict": "none", "send": True})
        n = self.st.company(1)["notes"][0]
        self.assertEqual((n["kind"], n["author"]), ("Expert call", "Dr Iyer"))
        self.assertNotIn("<script>", n["html"])

    def test_memo_link_reads_only_the_memo(self):
        self.st.add_company("Alpha")
        token = self.t.share(1, "memo", "LP", {})
        body = self.call(f"/s/{token}")[1]
        self.assertIn("investment report", body)
        self.assertNotIn("/export/", body)

    def test_two_people_cannot_overwrite_each_other(self):
        self.st.add_company("Alpha")
        self.st.save_memo(1, "team", "<p>one</p>", "")
        with self.assertRaises(Problem):
            self.st.save_memo(1, "team", "<p>two</p>", "")
        n = self.st.save_note(1, None, "t", "General", "a")
        self.st.run("UPDATE notes SET updated='2020-01-01'")
        with self.assertRaises(Problem):
            self.st.save_note(1, n, "t", "General", "b", "2019-01-01")

    def test_history_says_who(self):
        self.call("/api/company", {"name": "Alpha"}, self.partner)
        self.assertEqual(self.st.company(1)["activity"][0]["who"], "Priya")

    def test_the_server_cannot_be_sent_into_a_private_network(self):
        for url in ("http://127.0.0.1/x", "http://169.254.169.254/latest/meta-data", "http://10.0.0.5", "http://[::1]/"):
            with self.assertRaises(http.FetchError):
                http.check_public(url)

    def test_a_shared_portal_needs_https(self):
        with self.assertRaises(SystemExit):
            server.serve_team(self.st, "http://portal.example.com", 1)


class SecondLook(unittest.TestCase):
    def test_a_company_we_passed_on_comes_back_when_it_raises(self):
        with tempfile.TemporaryDirectory() as d:
            st = Store(Path(d) / "t.db")
            c = st.add_company("Alpha Robotics")
            st.move(c, "Passed", "No revenue")
            st.patch(c, lambda x: x.update(passed_at="2026-10-01T10:00:00"))
            self.assertEqual(st.second_look(st.deals()[0]), [])
            st.add_articles([{"title": "Alpha Robotics raises $5M seed", "link": "", "text": "", "source": "t", "published": "2026-12-15"}])
            x = st.second_look(st.deals()[0])[0]
            self.assertEqual((x["company"], x["reason"]), ("Alpha Robotics", "No revenue"))
            st.looked_again(c)
            self.assertEqual(st.second_look(st.deals()[0]), [])
            st.db.close()


class Gdelt(unittest.TestCase):
    def tearDown(self):
        http.FETCHER, news.SOURCE = None, "google"

    def test_reading_gdelt(self):
        seen = []
        http.FETCHER = lambda u, h: seen.append(u) or json.dumps({"articles": [
            {"title": "Unmannd raises Rs 47 . 65 crore in seed round led by Accel , others", "url": "https://x.in/a", "domain": "x.in", "seendate": "20261216T080000Z"},
            {"title": "Kara raises $ 8 . 2 million", "url": "javascript:x", "domain": "y"}]})
        news.SOURCE = "gdelt"
        a = news.search('"Unmannd" (raises OR seed)', 30, True)
        self.assertEqual([(x["title"], x["published"], x["source"]) for x in a], [("Unmannd raises Rs 47.65 crore in seed round led by Accel, others", "2026-12-16", "x.in")])
        self.assertIn("sourcecountry%3Aindia", seen[0])
        self.assertNotIn("%22", seen[0])
        f = news.read({"id": "1", **a[0]})
        self.assertEqual((f["company"], news.show_money(f["amount"]), f["leads"]), ("Unmannd", "₹47.65 Cr", ["Accel"]))

    def test_its_error_messages_are_shown(self):
        http.FETCHER = lambda u, h: "Your query was too short"
        with self.assertRaises(http.FetchError) as e:
            news.gdelt("a")
        self.assertIn("too short", str(e.exception))


if __name__ == "__main__":
    unittest.main()
