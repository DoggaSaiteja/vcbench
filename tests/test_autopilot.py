"""The portal does the work, and a person's corrections always win."""
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import test_people as tp
from vcbench import ai, autopilot, http, reports, server
from vcbench.store import MEMO_SECTIONS, Store

HOME = ('<html><head><title>Nova Spectral</title><meta name="description" content="Infrared sensors on silicon for drones."></head><body><h1>See through haze</h1>'
        '<p>Nova Spectral is a Bengaluru company building infrared sensor chips. We are running 3 pilots with drone makers in India.</p>'
        '<p>Our readout design is patent-pending.</p><a href="/team">Team</a></body></html>')
OTHER = "<html><head><title>Nova Spectral Dental</title></head><body><h1>Nova Spectral Dental</h1><p>Your friendly dentist in Ohio, open every day of the week for the family.</p></body></html>"


def net(url, headers):
    if url == "https://novaspectral.com":
        return OTHER
    if url == "https://novaspectral.in":
        return HOME
    if url == "https://novaspectral.in/team":
        return tp.TEAM
    if "news.google.com" in url and "market" in url:
        return tp.rss(("India semiconductor market to reach $100 billion by 2030", "Tue, 15 Dec 2026 08:00:00 GMT"), ("Semiconductor startup raises $5M", "Tue, 15 Dec 2026 08:00:00 GMT"))
    if "novaspectral" in url:
        raise http.FetchError("404")
    return tp.net(url, headers)


def claude(calls, fail=False):
    """Stands in for the Claude API, in the documented response shapes."""
    def send(body):
        calls.append(body)
        if fail:
            raise ai.AIError("the Claude key is not accepted")
        if "tools" in body:
            if len(calls) == 1:
                return {"stop_reason": "pause_turn", "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "Searching."}]}
            return {"stop_reason": "end_turn", "content": [
                {"type": "web_search_tool_result", "content": [{"type": "web_search_result", "url": "https://a.example/x", "title": "A"}]},
                {"type": "text", "text": "Nova sells to Acme.", "citations": [{"type": "web_search_result_location", "url": "https://a.example/x", "title": "Paper A", "cited_text": "..."}]}]}
        rng = lambda a, b, c: {"low": a, "base": b, "high": c}
        return {"stop_reason": "end_turn", "content": [{"type": "text", "text": json.dumps({
            "website": "", "one_liner": "Infrared chips for drones [1]", "based_in": "Bengaluru", "founders": [{"name": "Meera Rao", "role": "CEO", "background": "PhD in optics [1]"}],
            "rounds": [{"date": "2024-02-01", "amount": "$100K", "stage": "Pre-seed", "leads": ["Angel X"], "investors": [], "source": "https://a.example/x"}],
            "answers": [{"question": "Who else solves this, including imports and the customer doing nothing?", "answer": "Acme and imports [1]"}, {"question": "Made up?", "answer": "x"}],
            "market": {"currency": "USD", "segments": [{"name": "Drone makers", "source": "assumption", "buyers": rng(10, 20, 30), "price_per_year": rng(1000, 2000, 3000),
                                                        "reachable_percent": rng(10, 20, 50), "share_percent": rng(5, 10, 20)}]},
            "sections": {k: f"Text about {t} [1] <script>x</script>\n- point [9]" for k, t, _ in MEMO_SECTIONS}, "not_found": ["Revenue"]})}]}
    return send


class Auto(unittest.TestCase):
    def setUp(self):
        http.FETCHER = net
        self.tmp = tempfile.TemporaryDirectory()
        self.st = Store(Path(self.tmp.name) / "t.db")
        self.cid = self.st.add_company("Nova Spectral", {"sector": "Semiconductors", "round": "Seed", "raising": "₹21 Cr", "lead": "Shastra VC"})

    def tearDown(self):
        http.FETCHER = ai.SENDER = None
        self.st.db.close()
        self.tmp.cleanup()

    def test_it_finds_the_right_website_and_not_a_namesake(self):
        self.assertEqual(autopilot.find_site("Nova Spectral", "Semiconductors", "Nova Spectral raises for infrared chips"), "https://novaspectral.in")
        self.assertEqual(autopilot.find_site("Zeta Unknown", "Space"), "")

    def test_everything_is_filled_in_with_no_typing(self):
        autopilot.run(self.st, self.cid)
        c = self.st.company(self.cid)
        self.assertEqual((c["url"], c["one_liner"], c["hq"], c["pipeline"]), ("https://novaspectral.in", "Infrared sensors on silicon for drones.", "Bengaluru", "Screening"))
        self.assertEqual({k for k, _, _ in MEMO_SECTIONS} - set(c["memo"]), set())
        self.assertIn("nine years", c["founders_list"][0]["background"])
        self.assertIn("$100 billion", c["memo"]["market"])
        self.assertNotIn("raises $5M", c["memo"]["market"])
        self.assertIn("3 pilots", c["memo"]["traction"])
        html = reports.memo(c, self.st.settings())[2]
        self.assertIn("12 of 12 sections have not been checked", html)
        self.assertNotIn("Not written yet", html)

    def test_corrections_survive_new_research(self):
        autopilot.run(self.st, self.cid)
        self.st.save_memo(self.cid, "team", "<p>I met them. Strong.</p>")
        self.st.update_company(self.cid, {"one_liner": "My words"})
        self.st.approve(self.cid, "memo:risks")
        risks = self.st.company(self.cid)["memo"]["risks"]
        self.st.apply_draft(self.cid, {"fields": {"one_liner": "new"}, "memo": {"team": "<p>new</p>", "risks": "<p>new</p>", "why_now": "<p>new</p>"}})
        c = self.st.company(self.cid)
        self.assertEqual((c["memo"]["team"], c["one_liner"], c["memo"]["risks"], c["memo"]["why_now"]), ("<p>I met them. Strong.</p>", "My words", risks, "<p>new</p>"))
        self.assertEqual([c["states"]["memo:" + k] for k in ("team", "risks", "why_now")], ["edited", "checked", "draft"])

    def test_nothing_found_still_gives_an_honest_report(self):
        cid = self.st.add_company("Zeta Unknown", {"sector": "Space"})
        autopilot.run(self.st, cid)
        c = self.st.company(cid)
        self.assertIn("No website that could be read", c["report"]["missing"])
        self.assertIn("No founders were found", c["memo"]["team"])

    def test_claude_writes_it_with_sources(self):
        calls = []
        ai.SENDER = claude(calls)
        self.st.save_settings({"ai_key": "sk-test"})
        self.st.save_note(self.cid, None, "Call", "Founder call", "<p>PRIVATE NOTE</p>")
        autopilot.run(self.st, self.cid)
        c = self.st.company(self.cid)
        self.assertEqual((c["report"]["by"], c["report"]["sources"]), ("Claude", [{"title": "Paper A", "url": "https://a.example/x"}]))
        self.assertIn('<a href="https://a.example/x">[1]</a>', c["memo"]["risks"])
        for bad in ("<script>", "[9]"):
            self.assertNotIn(bad, c["memo"]["risks"])
        self.assertEqual(c["market"]["segments"][0]["reachable"]["base"], 0.2)
        self.assertIn("2024-02-01", [x["published"] for x in c["people"]["rounds"]])
        self.assertEqual(next(k for k in c["checks"] if k["area"] == "Competition")["status"], "found")
        self.assertEqual(calls[1]["messages"][-1]["role"], "assistant")  # a paused search is continued
        self.assertNotIn("tools", calls[2])
        self.assertIn("PRIVATE NOTE", calls[0]["messages"][0]["content"])
        self.assertTrue(all("temperature" not in b for b in calls))

    def test_notes_stay_home_when_switched_off(self):
        calls = []
        ai.SENDER = claude(calls)
        self.st.save_settings({"ai_key": "sk-test", "ai_notes": False})
        self.st.save_note(self.cid, None, "Call", "Founder call", "<p>PRIVATE NOTE</p>")
        autopilot.run(self.st, self.cid)
        self.assertNotIn("PRIVATE NOTE", json.dumps(calls))

    def test_a_bad_key_still_gives_a_report(self):
        ai.SENDER = claude([], fail=True)
        self.st.save_settings({"ai_key": "sk-bad"})
        r = autopilot.run(self.st, self.cid)
        self.assertEqual(r["by"], "rules")
        self.assertIn("key is not accepted", r["problems"][0])

    def test_the_key_never_leaves(self):
        self.st.save_settings({"ai_key": "sk-secret"})
        app = server.App(self.st)
        self.assertNotIn("sk-secret", json.dumps(app.bootstrap()) + json.dumps(self.st.backup()) + json.dumps(app.post("/api/settings", {"firm": "F", "ai_key": "saved"})))
        self.st.restore(self.st.backup())
        self.assertEqual(self.st.ai_key(), "sk-secret")

    def test_tracking_starts_the_work(self):
        app = server.App(self.st)
        self.st.add_articles([{"title": "Nova Spectral raises Rs 21 crore for infrared chips", "link": "", "text": "", "source": "t", "published": "2026-12-15"}])
        self.st.delete_company(self.cid)
        cid = app.post("/api/deal/track", {"id": self.st.deals()[0][0]["id"]})["company_id"]
        for _ in range(100):
            if app.jobs[f"evidence-{cid}"]["state"] != "running":
                break
            time.sleep(0.05)
        self.assertEqual(app.jobs[f"evidence-{cid}"]["state"], "done")
        self.assertEqual(self.st.to_research(), [])


if __name__ == "__main__":
    unittest.main()
