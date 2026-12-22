"""Sourcing rules, checked against the 47 headlines of the first live run (22 Dec 2026).
That run listed Astrobase nine times, read weekly roundups as companies and missed three lead investors."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from vcbench import news

FX = Path(__file__).parent / "fixtures"


def read_all(rows):
    return [news.read({"id": str(i), "link": "", "text": "", **r}) for i, r in enumerate(rows)]


class LiveRun(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows = json.loads((FX / "live_headlines_2026-12-22.json").read_text(encoding="utf-8"))
        cls.total = len(rows)
        deals, cls.skipped = news.cluster(read_all(rows))
        cls.d = {d["company"]: d for d in deals}
        cls.n = len(deals)

    def test_47_entries_become_25_companies(self):
        self.assertEqual((self.total, self.n, len(self.d)), (47, 25, 25))

    def test_every_headline_is_accounted_for(self):
        self.assertEqual(sum(len(d["articles"]) for d in self.d.values()) + len(self.skipped), 47)

    def test_same_round_is_merged(self):
        got = {k: len(self.d[k]["articles"]) for k in ("Astrobase", "Cosine Robots", "Ripik.ai", "ASTRM", "Kara", "InCore")}
        self.assertEqual(got, {"Astrobase": 9, "Cosine Robots": 5, "Ripik.ai": 2, "ASTRM": 2, "Kara": 2, "InCore": 2})

    def test_leads_that_were_missed(self):
        self.assertEqual(self.d["Unmannd"]["leads"], ["Accel"])
        self.assertEqual(self.d["ARKLE Energy"]["leads"], ["Gruhas"])
        self.assertEqual(self.d["SUK-M"]["leads"], ["Speciale Invest"])
        self.assertEqual(self.d["Astrobase"]["leads"], ["Peak XV Partners", "ADIA"])

    def test_amounts_and_valuations(self):
        self.assertEqual(self.d["GroKalp H2CNT"]["amount_text"], "$680K")
        self.assertEqual(self.d["Unmannd"]["amount_text"], "₹47.65 Cr")
        self.assertEqual(news.show_money(self.d["Unmannd"]["valuation"]), "₹306 Cr")
        self.assertEqual(news.show_money(self.d["Raphe mPhibr"]["valuation"]), "$2.25B")

    def test_sectors(self):
        self.assertEqual(self.d["SUK-M"]["sectors"], ["Energy"])
        self.assertEqual(self.d["Unmannd"]["sectors"], ["Defence & Aerospace"])
        self.assertEqual(self.d["SpaceRelays"]["sectors"], ["Space"])

    def test_what_is_set_aside(self):
        why = {s["title"][:12]: s["skip"] for s in self.skipped}
        self.assertEqual(set(why.values()), {"roundup of many startups"})
        self.assertEqual(sum(s["skip"].startswith("roundup") for s in self.skipped), 3)

    def test_nothing_is_left_out_for_its_sector_or_country(self):
        self.assertEqual(self.d["Acko"]["sectors"], ["Other"])
        self.assertTrue(self.d["Electrogenos"]["abroad"])
        self.assertFalse(self.d["Astrobase"]["abroad"])

    def test_fit_uses_only_what_was_chosen(self):
        f = lambda k, **want: news.fit(self.d[k], want)["level"]
        self.assertEqual(f("Unmannd"), "")  # nothing chosen, nothing rated
        self.assertEqual(f("Astrobase", sectors=["Space"]), "strong")
        self.assertEqual(f("Astrobase", sectors=["Fintech"]), "weak")
        self.assertEqual(f("Astrobase", sectors=["Space"], stages=["Seed"]), "medium")
        self.assertEqual(f("Astrobase", sectors=["Space"], max=5e6, stages=["Seed"]), "weak")
        self.assertEqual(f("Kara", sectors=["Space"], stages=["Seed"]), "weak")  # wrong sector, stage unknown: nothing matches
        self.assertEqual(f("Relsym", min=1e6), "medium")  # the news gave no amount
        self.assertEqual(f("Lakshya Aerotech", min=1e5, max=5e5, stages=["Seed"], place="india"), "strong")
        self.assertEqual(f("Raphe mPhibr", min=2e7), "strong")  # big and late is fine if that is what you want


class Rules(unittest.TestCase):
    def pair(self, a, b, days=("2026-12-01", "2026-12-02")):
        return len(news.cluster(read_all([{"title": t, "published": p, "source": "x"} for t, p in zip((a, b), days)]))[0])

    def test_different_companies_same_amount_stay_apart(self):
        self.assertEqual(self.pair("Alpha Robotics raises $5M", "Zenith Drones raises $5M"), 2)

    def test_two_rounds_of_one_company_stay_apart(self):
        self.assertEqual(self.pair("Alpha Robotics raises $1M seed", "Alpha Robotics raises $9M in Series A", ("2026-01-01", "2026-03-01")), 2)

    def test_rupee_and_dollar_reports_of_one_round_merge(self):
        self.assertEqual(self.pair("Bengaluru startup raises Rs 46 crore for drones", "Alpha Drones raises $5M"), 1)

    def test_company_names(self):
        for title, name in {"Bengaluru-based Mandrake Bio raises ₹16 crore": "Mandrake Bio", "Delhi food startup raises Rs 40 crore": "",
                            "CoinDCX Cofounder’s Astrobase Raises $75 Mn": "Astrobase", "Three IIT grads raise $2M": "", "D2C brand Chai Tapri raises Rs 14 crore": "Chai Tapri", "Quick-commerce platform Zipto bags $9M": "Zipto",
                            "Alpha Robotics in talks to raise $5M": "Alpha Robotics"}.items():
            self.assertEqual(news.guess_company(title), name, title)

    def test_feed_reading(self):
        items = news.parse_feed((FX / "news_feed.xml").read_text(encoding="utf-8"), "t")
        deals, _ = news.cluster([news.read({"id": str(i), **x}) for i, x in enumerate(items)])
        by = {d["company"]: d for d in deals}
        self.assertEqual(set(by), {"Nova Spectral AI", "Mandrake Bio", "Discovered Materials"})
        self.assertIn("Defence & Aerospace", by["Nova Spectral AI"]["sectors"])
        self.assertEqual(by["Mandrake Bio"]["leads"], ["Activate", "Antler"])
        self.assertEqual((by["Nova Spectral AI"]["stage"], by["Nova Spectral AI"]["leads"]), ("Seed", ["Shastra VC"]))


if __name__ == "__main__":
    unittest.main()
