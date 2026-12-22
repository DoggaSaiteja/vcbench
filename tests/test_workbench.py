import json, sys, tempfile, unittest
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
FX = Path(__file__).parent / "fixtures"

from vcbench import dossier, http, market, papers, repos


def fx(name):
    return (FX / name).read_text(encoding="utf-8")


def stub(url, headers):
    if "export.arxiv.org" in url:
        return fx("arxiv.xml")
    if "api.github.com/search" in url:
        return fx("github_search.xml".replace("xml", "json"))
    if "news.google.com" in url:
        return fx("company_news.xml")
    if url == "https://nova.example/careers":
        return fx("careers.html")
    if url == "https://nova.example" or url == "https://nova.example/":
        return fx("home.html")
    raise http.FetchError(f"HTTP 404 for {url}")


class Base(unittest.TestCase):
    def setUp(self):
        http.FETCHER = stub

    def tearDown(self):
        http.FETCHER = None


class PaperTests(Base):
    def test_parse_and_authors(self):
        ps = papers.parse_arxiv(fx("arxiv.xml"))
        self.assertEqual(len(ps), 3)
        self.assertEqual(ps[0]["title"], "Colloidal quantum dot photodiodes for SWIR imaging")  # whitespace cleaned
        self.assertEqual(ps[0]["category"], "physics.optics")
        self.assertEqual(papers.top_authors(ps), [("A. Rao", 2)])

    def test_total_results_and_quarters(self):
        self.assertEqual(papers.total_results(fx("arxiv.xml")), 137)
        qs = papers.quarter_ranges(date(2026, 12, 22), 4)
        self.assertEqual([q[0] for q in qs], ["2026-Q1", "2026-Q2", "2026-Q3", "2026-Q4"])
        self.assertEqual(qs[0][1:], ("202601010000", "202603312359"))
        rows = papers.trend("x", 3, date(2026, 12, 22))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0][1], 137)

    def test_year_rollover(self):
        qs = papers.quarter_ranges(date(2026, 2, 1), 3)
        self.assertEqual([q[0] for q in qs], ["2025-Q3", "2025-Q4", "2026-Q1"])


class RepoTests(Base):
    def test_summary_and_flags(self):
        now = datetime(2026, 12, 22, tzinfo=timezone.utc)
        rows = repos.search("swir", "2026-01-01", now)
        a, b = rows
        self.assertEqual(a["stars_per_month"], round(600 / (365 / 30), 1))
        self.assertEqual(a["flags"], [])
        self.assertIn("no push in 6+ months", b["flags"])
        self.assertIn("no clear licence", b["flags"])


class DossierTests(Base):
    def test_collect_and_checklist(self):
        d = dossier.collect("Nova Spectral AI", "https://nova.example")
        self.assertTrue(d["pages"]["home"]["found"])
        self.assertTrue(d["pages"]["careers"]["found"])
        self.assertFalse(d["pages"]["team"]["found"])
        self.assertEqual(d["open_roles_estimate"], 2)
        self.assertNotIn("999", json.dumps(d["claims"]))          # script text ignored
        self.assertIn("patents or IP", d["claims"])
        self.assertIn("certifications or compliance", d["claims"])
        self.assertEqual(len(d["funding_mentions"]), 1)
        rows = dossier.checklist(d)
        q = lambda prefix: next(r for r in rows if r["question"].startswith(prefix))
        self.assertEqual(q("Are the founders")["status"], "no public evidence")
        self.assertEqual(q("Are there named customers")["status"], "company claim")
        self.assertEqual(q("What has been raised")["status"], "third party")
        self.assertEqual(q("Is there a public price")["status"], "no public evidence")
        self.assertEqual(q("How big is the reachable")["status"], "your judgement")

    def test_evidence_is_one_clean_sentence_without_duplicates(self):
        d = dossier.collect("Nova Spectral AI", "https://nova.example")
        ev = [r for r in dossier.checklist(d) if r["question"].startswith("Are there named customers")][0]["evidence"]
        self.assertEqual(len(ev), 1)
        self.assertTrue(ev[0].startswith("We are working with 3 pilots"))   # heading text not glued on

    def test_missing_site_does_not_crash(self):
        d = dossier.collect("Ghost Co", "https://nowhere.example")
        self.assertFalse(any(p["found"] for p in d["pages"].values()))
        self.assertTrue(dossier.checklist(d))


class MarketTests(unittest.TestCase):
    def inp(self):
        return {"name": "t", "currency": "USD", "target_arr": 100000, "segments": [
            {"name": "A", "count": 100, "acv": 10000, "reachable": 0.5, "share_5y": 0.1}]}

    def test_exact_math(self):
        r = market.compute(self.inp())["base"]
        self.assertEqual((r["tam"], r["sam"], r["som"]), (1_000_000, 500_000, 50_000))

    def test_scenarios_and_sensitivity(self):
        inp = self.inp()
        inp["segments"][0]["acv"] = {"low": 5000, "base": 10000, "high": 20000}
        inp["segments"][0]["share_5y"] = {"low": 0.09, "base": 0.1, "high": 0.11}
        res = market.compute(inp)
        self.assertEqual(res["low"]["som"], 100 * 5000 * 0.5 * 0.09)
        sens = market.sensitivity(inp)
        self.assertEqual(sens[0]["param"], "acv")                  # biggest swing first
        self.assertEqual(sens[0]["swing"], 100 * 20000 * .5 * .1 - 100 * 5000 * .5 * .1)

    def test_what_must_be_true(self):
        w = market.what_must_be_true(self.inp())
        self.assertEqual(w["customers_needed"], 10)
        self.assertEqual(w["reachable_customers"], 50)
        self.assertEqual(w["share_of_reachable"], 0.2)

    def test_example_file_runs(self):
        inp, res, sens, wmbt, md = market.run(str(ROOT / "examples" / "market_example.json"))
        self.assertIn("Verify first", md)
        self.assertGreater(res["high"]["som"], res["base"]["som"])
        self.assertGreater(res["base"]["som"], res["low"]["som"])


class CleanModelTests(unittest.TestCase):
    seg = {"name": "A", "count": {"low": 1, "base": 2, "high": 3}, "acv": {"low": 1, "base": 1, "high": 1},
           "reachable": {"low": .1, "base": .5, "high": 1}, "share_5y": {"low": .1, "base": .1, "high": .1}}

    def test_rejects_bad_numbers(self):
        for bad in ({"count": {"low": 5, "base": 2, "high": 3}}, {"reachable": {"low": 0, "base": 1, "high": 40}}, {"acv": {"low": "x"}}):
            with self.assertRaises(ValueError):
                market.analyse({"segments": [{**self.seg, **bad}]})

    def test_empty_and_zero_models_do_not_crash(self):
        self.assertIsNone(market.analyse({})["cases"])
        zero = {k: {"low": 0, "base": 0, "high": 0} for k in market.PARAMS}
        self.assertIsNone(market.analyse({"target_arr": 5, "segments": [{"name": "z", **zero}]})["must_be_true"])


if __name__ == "__main__":
    unittest.main()
