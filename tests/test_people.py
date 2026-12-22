"""Founders, investors, the playbook and automatic updates."""
import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from vcbench import dossier, http, people, playbook, server
from vcbench.store import PIPELINE, Problem, Store

TEAM = """<html><body><h1>Team</h1><div><h3>Meera Rao</h3><p>Co-founder & CEO</p><a href="https://www.linkedin.com/in/meera-rao-123">in</a>
<p>Meera Rao spent nine years on infrared sensors at a national laboratory before Nova.</p></div>
<div><p>Dr. Arjun K. Menon, Co-Founder and CTO</p></div><div><h3>Leadership Team</h3><p>Founders</p></div><h3>Sunil Das</h3><p>Office Manager</p></body></html>"""


def rss(*items):
    return "<rss><channel>" + "".join(f"<item><title>{t} - Paper</title><link>https://n.example/{i}</link><pubDate>{d}</pubDate></item>"
                                      for i, (t, d) in enumerate(items)) + "</channel></rss>"


NEWS = rss(("Nova Spectral raises Rs 21 crore seed led by Shastra VC", "Tue, 15 Dec 2026 08:00:00 GMT"),
           ("Nova Spectral raises $400,000 pre-seed from Activate", "Mon, 03 Mar 2025 08:00:00 GMT"),
           ("Kosmos Drones raises $3M led by Shastra VC, Activate", "Mon, 02 Nov 2026 08:00:00 GMT"),
           ("Meera Rao of Nova Spectral on sensors", "Mon, 02 Nov 2026 08:00:00 GMT"),
           ("Singer Rao wins award", "Mon, 02 Nov 2026 08:00:00 GMT"))


def net(url, headers):
    if "news.google.com" in url:
        return NEWS
    if url == "https://nova.example":
        return '<html><body><h1>Nova</h1><a href="/team">Team</a></body></html>'
    if url.endswith("/team"):
        return TEAM
    if "openalex" in url:
        return json.dumps({"results": [{"display_name": "Meera Rao", "id": "https://openalex.org/A1", "works_count": 31, "cited_by_count": 840,
                                        "affiliations": [{"institution": {"display_name": "IISc"}}], "topics": [{"display_name": "Sensors"}]}]})
    if "wikipedia" in url:
        if "Activate" in url:
            return json.dumps({"query": {"pages": {"1": {"extract": "Activate is a song by a band.", "fullurl": "https://w"}}}})
        return json.dumps({"query": {"pages": {"1": {"extract": "Shastra VC is a venture capital firm.", "fullurl": "https://en.wikipedia.org/wiki/S"}}}})
    raise http.FetchError(f"{url} is offline")


class Base(unittest.TestCase):
    def setUp(self):
        http.FETCHER = net
        self.tmp = tempfile.TemporaryDirectory()
        self.st = Store(Path(self.tmp.name) / "t.db")
        self.cid = self.st.add_company("Nova Spectral", {"url": "https://nova.example"})

    def tearDown(self):
        http.FETCHER = None
        self.st.db.close()
        self.tmp.cleanup()


class PeopleTests(Base):
    def research(self, key=""):
        d, found, founders = dossier.research(self.st.company(self.cid), key)
        self.st.save_evidence(self.cid, d, dossier.checklist(d))
        self.st.save_people(self.cid, found, founders)
        return found, founders

    def test_founders_come_from_the_team_page_and_others_do_not(self):
        _, founders = self.research()
        self.assertEqual([(f["name"], f["role"]) for f in founders], [("Meera Rao", "Co-founder & CEO"), ("Arjun K. Menon", "Co-Founder and CTO")])
        self.assertIn("meera-rao", founders[0]["linkedin"])

    def test_history_investors_and_background(self):
        found, _ = self.research("KEY")
        self.assertEqual([(r["amount_text"], r["stage"], r["leads"] + r["investors"]) for r in found["rounds"]],
                         [("₹21 Cr", "Seed", ["Shastra VC"]), ("$400K", "Pre-seed", ["Activate"])])
        s = found["investors"]["Shastra VC"]
        self.assertEqual({d["company"] for d in s["deals"]}, {"Nova Spectral", "Kosmos Drones"})
        self.assertIn("venture", s["about"]["text"])
        self.assertIsNone(found["investors"]["Activate"]["about"])  # the song, not the fund
        m = found["found"]["Meera Rao"]
        self.assertEqual([n["headline"] for n in m["news"]], ["Meera Rao of Nova Spectral on sensors"])  # not Singer Rao
        self.assertEqual(m["scholar"][0]["places"], ["IISc"])
        self.assertIn("nine years", m["bio"][0]["text"])

    def test_one_dead_source_is_reported_not_fatal(self):
        found, founders = self.research()
        self.assertTrue(any("Papers by" in p for p in found["problems"]))
        self.assertEqual(len(founders), 2)

    def test_my_corrections_survive_new_research(self):
        self.research()
        self.st.save_founder(self.cid, "Meera Rao", {"name": "Meera Rao", "role": "CEO", "background": "Confirmed"})
        self.st.drop_founder(self.cid, "Arjun K. Menon")
        _, founders = self.research()
        self.assertEqual([(f["name"], f["background"]) for f in founders], [("Meera Rao", "Confirmed")])


class PlaybookTests(Base):
    def test_every_stage_has_steps(self):
        self.assertEqual([s["stage"] for s in playbook.STAGES], [p for p in PIPELINE if p != "Passed"])
        keys = [x[0] for s in playbook.STAGES for x in s["steps"]]
        self.assertEqual(len(keys), len(set(keys)))

    def test_steps_tick_themselves_and_lead_to_the_next_stage(self):
        self.assertEqual(self.st.company(self.cid)["playbook"]["next"]["key"], "one_liner")
        self.st.update_company(self.cid, {"one_liner": "Sensors"})
        self.assertEqual(self.st.company(self.cid)["playbook"]["ready_for"], "Screening")

    def test_moving_on_is_never_blocked_but_open_steps_are_recorded(self):
        self.st.move(self.cid, "Diligence")
        self.assertRegex(self.st.company(self.cid)["activity"][0]["text"], r"with \d+ steps unfinished")
        self.st.move(self.cid, "Passed")
        self.assertEqual(self.st.company(self.cid)["pipeline"], "Passed")

    def test_firm_steps_and_analyst_path(self):
        self.st.add_step("New", "Check our conflict list")
        self.assertIn("Check our conflict list", [s["title"] for s in self.st.company(self.cid)["playbook"]["stages"][0]["steps"]])
        g = playbook.guide(self.st)
        done = {s["key"]: s["done"] for w in g["path"] for s in w["steps"]}
        self.assertFalse(done["pass1"])
        self.st.move(self.cid, "Passed", "Too early")
        self.assertTrue({s["key"]: s["done"] for w in playbook.guide(self.st)["path"] for s in w["steps"]}["pass1"])


class FreshTests(Base):
    def test_when_an_automatic_fetch_is_due(self):
        app = server.App(self.st)
        self.assertTrue(app.due())  # never fetched
        self.st.set_kv("last_refresh", {"at": "2026-12-22T09:00:00"})
        self.assertFalse(app.due(datetime(2026, 12, 22, 14, 0)))
        self.assertTrue(app.due(datetime(2026, 12, 22, 15, 0)))
        self.assertTrue(app.due(datetime(2027, 1, 5, 9, 0)))  # two weeks later
        self.st.save_settings({"auto_hours": 0})
        self.assertFalse(app.due(datetime(2027, 1, 5, 9, 0)))

    def test_news_about_followed_companies(self):
        app = server.App(self.st)
        self.assertEqual(app.watch(lambda m: None), 0)  # first look is the baseline
        global NEWS
        old, NEWS = NEWS, rss(("Nova Spectral opens a lab", "Wed, 23 Dec 2026 08:00:00 GMT"))
        try:
            self.assertEqual(app.watch(lambda m: None), 1)
        finally:
            NEWS = old
        self.assertEqual([m["headline"] for m in self.st.coverage()], ["Nova Spectral opens a lab"])

    def test_new_lasts_until_the_next_visit(self):
        self.st.visit("2026-12-22T09:00:00")
        self.st.visit("2026-12-22T10:00:00")
        self.assertEqual(self.st.kv("visit")["since"], "")
        self.st.visit("2027-01-05T09:00:00")
        self.assertEqual(self.st.kv("visit")["since"], "2026-12-22T10:00:00")

    def test_data_from_version_2_opens(self):
        p = Path(self.tmp.name) / "old.db"
        import sqlite3
        db = sqlite3.connect(p)
        db.execute("CREATE TABLE articles(id TEXT PRIMARY KEY, title TEXT, link TEXT, text TEXT, source TEXT, published TEXT, run INTEGER, hidden INTEGER DEFAULT 0, company_id INTEGER, fix TEXT)")
        db.execute("INSERT INTO articles VALUES('a','Alpha Robotics raises $5M','','','t','2026-12-01',1,0,NULL,NULL)")
        db.commit()
        db.close()
        st = Store(p)
        self.assertEqual(st.deals()[0][0]["company"], "Alpha Robotics")
        st.db.close()


if __name__ == "__main__":
    unittest.main()
