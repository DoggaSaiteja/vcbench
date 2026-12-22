"""The database, the documents and the web server, using a temporary folder and no internet."""
import io
import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from vcbench import demo, docs, http, reports, server
from vcbench.store import Problem, Store
from test_workbench import stub


def art(title, published="2026-12-15"):
    return {"title": title, "link": "https://example.com/a", "text": "", "source": "t", "published": published}


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.st = Store(Path(self.tmp.name) / "t.db")

    def tearDown(self):
        self.st.db.close()
        self.tmp.cleanup()


class StoreTests(Temp):
    def test_new_only_once_and_tracking_survives_later_coverage(self):
        self.assertEqual(self.st.add_articles([art("Alpha Robotics raises $5M seed")]), 1)
        d = self.st.deals()[0][0]
        self.assertTrue(d["new"])
        cid = self.st.track(d["id"])
        self.st.set_kv("visit", {"since": "2999-01-01", "last": "2999-01-01"})
        self.assertEqual(self.st.add_articles([art("Alpha Robotics raises $5M seed"), art("Robotics startup Alpha Robotics bags $5M", "2026-12-14")]), 1)
        deals = self.st.deals()[0]
        self.assertEqual((len(deals), deals[0]["new"], deals[0]["company_id"]), (1, False, cid))

    def test_correction_wins_and_keeps_the_deal_whole(self):
        self.st.add_articles([art("Alpha Robotics raises $5M"), art("Alpha Robotics bags $5M")])
        d = self.st.deals()[0][0]
        self.st.fix_deal(d["id"], {"company": "Alpha Machines", "amount": "₹40 Cr", "stage": "Seed", "sectors": ["Robotics"], "leads": "X Fund, Y"})
        deals = self.st.deals()[0]
        self.assertEqual([(x["company"], x["amount_text"], x["leads"]) for x in deals], [("Alpha Machines", "₹40 Cr", ["X Fund", "Y"])])

    def test_rescue_a_skipped_headline(self):
        self.st.add_articles([art("Three founders raise ₹550 Cr")])
        deals, skipped = self.st.deals()
        self.assertEqual((len(deals), len(skipped)), (0, 1))
        self.st.fix_deal(skipped[0]["id"], {"company": "Acko", "amount": "₹550 Cr"})
        self.assertEqual(len(self.st.deals()[0]), 1)

    def test_new_evidence_keeps_my_work(self):
        c = self.st.add_company("Alpha")
        row = {"area": "Team", "question": "Who?", "status": "no public evidence", "evidence": []}
        self.st.save_evidence(c, {}, [row])
        self.st.set_check(c, "a0", "verified", "Called them")
        self.st.save_evidence(c, {}, [{**row, "status": "third party", "evidence": ["x"]}])
        k = self.st.company(c)["checks"][0]
        self.assertEqual((k["status"], k["comment"], k["label"]), ("verified", "Called them", "third party"))
        self.assertGreater(len(self.st.company(c)["checks"]), 10)

    def test_portfolio_alerts(self):
        c = self.st.add_company("Alpha")
        self.st.move(c, "Invested", "old investment")
        self.st.save_metric(c, {"month": "2026-10", "revenue": 100, "burn": 10, "cash": 100})
        self.st.save_metric(c, {"month": "2026-11", "revenue": 50, "burn": 20, "cash": 60})
        p = self.st.portfolio(date(2026, 12, 22))[0]
        self.assertEqual(p["runway"], 3)
        self.assertEqual(p["alerts"], ["Only 3 months of cash left", "Revenue fell 50% since Oct 2026"])
        self.assertIn("No update since Nov 2026", self.st.portfolio(date(2027, 3, 5))[0]["alerts"])

    def test_backup_round_trip_and_damaged_file(self):
        self.st.add_company("Alpha")
        b = json.loads(json.dumps(self.st.backup()))
        self.st.delete_company(1)
        self.st.restore(b)
        self.assertEqual(self.st.companies()[0]["name"], "Alpha")
        broken = {**b, "metrics": None}
        with self.assertRaises(Problem):
            self.st.restore(broken)
        self.assertEqual(self.st.companies()[0]["name"], "Alpha")

    def test_same_company_is_not_added_twice(self):
        self.assertEqual(self.st.add_company("Alpha Technologies"), self.st.add_company("alpha"))


class DocTests(Temp):
    def test_unsafe_html_is_removed(self):
        h = docs.clean('<p onclick="x()">Hi <script>alert(1)</script><img src=x onerror=y><a href="javascript:z">a</a> <a href="https://e.com/?a=1&b=2">b</a></p>')
        for bad in ("onclick", "script", "alert", "img", "javascript"):
            self.assertNotIn(bad, h)
        self.assertIn('href="https://e.com/?a=1&amp;b=2"', h)
        self.assertEqual(docs.clean("<div><br></div>"), "")

    def test_word_file_is_well_formed(self):
        data = docs.docx("₹ & <title>", "s", "<h1>A</h1><p>x <strong>b</strong></p><ol><li>one</li></ol><ol><li>two</li></ol>"
                         "<table><tr><th>k</th></tr><tr><td><a href='https://e.com'>v</a></td></tr></table>")
        z = zipfile.ZipFile(io.BytesIO(data))
        for n in z.namelist():
            ET.fromstring(z.read(n))
        self.assertIn("₹ &amp; &lt;title&gt;", z.read("word/document.xml").decode("utf-8"))

    def test_memo_marks_what_is_not_written(self):
        c = self.st.add_company("Alpha")
        html = reports.memo(self.st.company(c), self.st.settings())[2]
        self.assertEqual(html.count("[Not written yet]"), 12)
        self.st.patch(c, lambda d: d.setdefault("memo", {}).update(team="<p>Good</p>"))
        self.assertEqual(reports.memo(self.st.company(c), self.st.settings())[2].count("[Not written yet]"), 11)

    def test_long_news_links_become_short_ones(self):
        long = "https://news.google.com/rss/articles/" + "A" * 400
        self.assertEqual(reports._linked(f"Raised ({long})"), f'Raised (<a href="{long}">article</a>)')

    def test_csv_cannot_run_formulas(self):
        self.st.add_company("=HYPERLINK(1)")
        self.assertIn("'=HYPERLINK(1)", reports.pipeline_csv(self.st).decode("utf-8-sig"))

    def test_sample_portal_builds(self):
        d = demo.build(Path(self.tmp.name) / "demo.db", {})
        self.assertGreater(len(d.companies()), 5)
        self.assertEqual({c["name"] for c in d.portfolio()}, {"Sindhu Robotics", "Narmada Drones"})
        reports.brief(d)
        d.db.close()


class ServerTests(Temp):
    def setUp(self):
        super().setUp()
        http.FETCHER = stub
        server.Handler.app = server.App(self.st)
        self.srv = server.Server(("127.0.0.1", 0), server.Handler)
        self.base = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        http.FETCHER = None
        super().tearDown()

    def call(self, path, body=None, headers=None):
        h = {"X-Vcbench": "1"} if headers is None else headers
        req = urllib.request.Request(self.base + path, None if body is None else json.dumps(body).encode(), h)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def wait(self, name):
        for _ in range(100):
            j = json.loads(self.call("/api/job/" + name)[1])
            if j["state"] != "running":
                return j
            time.sleep(0.05)
        self.fail("job did not finish")

    def test_other_websites_are_refused(self):
        self.assertEqual(self.call("/api/bootstrap", headers={"Host": "evil.com"})[0], 403)
        self.assertEqual(self.call("/api/company", {"name": "x"}, {})[0], 403)
        self.assertEqual(self.call("/static/../store.py")[0], 404)

    def test_whole_journey(self):
        self.call("/api/settings", {"queries": ["x"], "feeds": [], "auto_research": False})
        self.call("/api/refresh", {})
        self.assertEqual(self.wait("refresh")["state"], "done")
        deal = json.loads(self.call("/api/bootstrap")[1])["deals"][0]
        cid = json.loads(self.call("/api/deal/track", {"id": deal["id"]})[1])["company_id"]
        self.call(f"/api/company/{cid}/update", {"url": "nova.example"})
        self.call(f"/api/company/{cid}/evidence", {})
        self.assertEqual(self.wait(f"evidence-{cid}")["state"], "done")
        self.call(f"/api/company/{cid}/note", {"title": "Call", "kind": "Founder call", "html": "<p>Good</p>"})
        for doc in ("memo", "questions", "note"):
            tail = "/1" if doc == "note" else ""
            self.assertEqual(self.call(f"/print/{doc}/{cid}{tail}")[0], 200)
            self.assertTrue(self.call(f"/export/{doc}/{cid}{tail}.docx")[1].startswith(b"PK"))
        self.assertTrue(self.call("/export/brief.docx")[1].startswith(b"PK"))


class LauncherTests(unittest.TestCase):
    """Opening by double-click on Windows: no window, so sys.stdout does not exist."""

    def test_opens_without_a_window_reuses_itself_and_closes_from_the_page(self):
        import os
        import socket
        import subprocess
        root = Path(__file__).parent.parent
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        with tempfile.TemporaryDirectory() as d:
            env = {**os.environ, "VCBENCH_DATA": d}
            code = "import sys, runpy; sys.stdout = sys.stderr = None; sys.argv = ['x', '--no-browser', '--port', '%d']; runpy.run_path(%r, run_name='__main__')" % (
                port, str(root / "Open vcbench.pyw"))
            first = subprocess.Popen([sys.executable, "-c", code], env=env)
            try:
                for _ in range(100):
                    try:
                        urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1).close()
                        break
                    except OSError:
                        time.sleep(0.1)
                self.assertEqual(subprocess.run([sys.executable, "-c", code], env=env, timeout=30).returncode, 0)  # the second click ends at once
                self.assertIn("already running", (Path(d) / "portal.log").read_text(encoding="utf-8"))
                urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/api/quit", b"{}", {"X-Vcbench": "1"})).close()
                self.assertEqual(first.wait(15), 0)
            finally:
                first.kill()
                first.wait()


if __name__ == "__main__":
    unittest.main()
