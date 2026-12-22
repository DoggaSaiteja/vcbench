"""A sample portal. Every company, person, number and headline here is invented."""
from datetime import date, timedelta

from . import autopilot, dossier
from .store import Store, now


def ago(n):
    return (date.today() - timedelta(days=n)).isoformat()


def month(n):
    y, m = divmod(date.today().year * 12 + date.today().month - 1 - n, 12)
    return f"{y}-{m + 1:02d}"


HEADLINES = [
    (1, "Varuna Photonics raises Rs 18 crore seed led by Example Capital to build infrared sensor chips", "Sample Daily"),
    (2, "Chip startup Varuna Photonics bags ₹18 Cr in seed round led by Example Capital", "Sample Wire"),
    (2, "Kaveri Orbital raises $3.2M pre-seed led by Placeholder Ventures for satellite refuelling", "Sample Daily"),
    (3, "Bengaluru startup raises $3.2 million to refuel satellites in orbit", "Sample Wire"),
    (4, "Dhruva Actuation secures ₹9.5 Cr seed funding for humanoid robot joints", "Sample Daily"),
    (5, "Quantum startup Anahata Cryo raises $6M in Series A led by Fictional Partners", "Sample Wire"),
    (6, "Defence tech startup Garuda Loiter raises Rs 240 crore at $410 million valuation", "Sample Daily"),
    (8, "Agni Cells raises ₹31 Cr pre-Series A led by Example Capital and Sample Fund for sodium battery packs", "Sample Daily"),
    (9, "Sodium battery maker Agni Cells raises Rs 31 crore", "Sample Wire"),
    (11, "Tamra Alloys raises $1.4M seed for 3D-printed copper materials", "Sample Daily"),
    (13, "Between 1 and 6 of the month, as many as 21 Indian startups raised over $190 million", "Sample Wire"),
    (3, "D2C brand Chai Tapri raises Rs 14 crore from Sample Fund", "Sample Wire"),
    (4, "Fintech startup Paisa Setu raises $11M in Series B led by Fictional Partners", "Sample Daily"),
    (7, "Healthtech startup Aarogya Loop bags $900,000 pre-seed", "Sample Wire"),
    (10, "Edtech firm Gurukul Labs secures ₹52 crore Series A", "Sample Daily"),
    (15, "Dubai robotics startup Dune Arms raises $12M", "Sample Wire"),
]
P = lambda *t: "".join(f"<p>{x}</p>" for x in t)


def build(path, config):
    if path.exists():
        path.unlink()
    st = Store(path, config)
    st.save_settings({"firm": "Sample Ventures", "analyst": "A. Analyst"})
    st.save_want({"sectors": ["Semiconductors", "Space", "Energy", "Quantum"], "stages": ["Pre-seed", "Seed", "Pre-Series A"], "min": 500_000, "max": 5_000_000})
    st.add_articles([{"title": t, "link": "https://example.com/story", "text": "", "source": s, "published": ago(d)} for d, t, s in HEADLINES])
    st.set_kv("last_refresh", {"at": now(), "added": len(HEADLINES), "feeds": []})
    find = lambda name: next(d for d in st.deals()[0] if d["company"] == name)["id"]

    v = st.track(find("Varuna Photonics"))
    st.update_company(v, {"url": "https://varuna.example", "founders": "Meera Sample (sensor design), Arjun Placeholder (chip packaging)", "hq": "Bengaluru",
                          "owner": "A. Analyst", "priority": "High", "one_liner": "Infrared image sensors made on ordinary silicon lines, for drones and inspection robots."})
    page = lambda p, found=True, **k: {"url": f"https://varuna.example/{p}", "found": found, **k}
    d = {"name": "Varuna Photonics", "url": "https://varuna.example", "outside": {}, "github": None, "github_org": None, "problems": [],
         "pages": {"home": page("", title="Varuna Photonics", meta="Infrared vision on standard silicon.", headings=["See through haze"]),
                   "team": page("team"), "careers": page("careers"), "pricing": page("pricing", False), "customers": page("customers", False)},
         "claims": {"customers or pilots": [{"sentence": "Two pilots are running with inspection robot makers.", "source": "https://varuna.example"}],
                    "patents or IP": [{"sentence": "Our readout design is patent-pending in India.", "source": "https://varuna.example"}]},
         "open_roles_estimate": 4, "news": [{"headline": HEADLINES[0][1], "link": "https://example.com/story", "published": ago(1)}],
         "funding_mentions": [{"headline": HEADLINES[0][1], "link": "https://example.com/story", "published": ago(1)}]}
    st.save_evidence(v, d, dossier.checklist(d))
    art = [{"title": HEADLINES[0][1], "link": "https://example.com/story", "source": "Sample Daily", "published": ago(1)}]
    deal = lambda co, d, a, s, sec, led, w: {"company": co, "published": ago(d), "amount": a, "stage": s, "sectors": [sec], "led": led, "with": w, "link": "https://example.com/story"}
    st.save_people(v, {"problems": [], "rounds": [
        {"company": "Varuna Photonics", "published": ago(1), "amount_text": "₹18 Cr", "stage": "Seed", "leads": ["Example Capital"], "investors": ["Sample Fund"], "articles": art},
        {"company": "Varuna Photonics", "published": ago(560), "amount_text": "₹2.4 Cr", "stage": "Pre-seed", "leads": ["Placeholder Ventures"], "investors": [], "articles": art}],
        "found": {"Meera Sample": {"name": "Meera Sample", "bio": [{"text": "Meera Sample led infrared sensor design at an invented institute for nine years before starting Varuna.", "source": "https://varuna.example/team"}],
                                   "news": [{"headline": "Varuna's Meera Sample on building sensors in India", "link": "https://example.com/story", "published": ago(40), "source": "Sample Daily", "sure": True}],
                                   "papers": [{"title": "Low-noise readout for quantum dot sensors (sample)", "link": "https://example.com/paper", "published": ago(700), "with": ["Meera Sample", "A. Example"]}],
                                   "scholar": [{"name": "Meera Sample", "link": "https://example.com/author", "works": 31, "cited": 840, "places": ["Invented Institute of Science"], "topics": ["Infrared sensors", "Readout circuits"]}]},
                  "Arjun Placeholder": {"name": "Arjun Placeholder", "bio": [], "news": [], "papers": [], "scholar": []}},
        "investors": {"Example Capital": {"name": "Example Capital", "about": None, "deals": [deal("Varuna Photonics", 1, "₹18 Cr", "Seed", "Semiconductors", True, ["Sample Fund"]),
                          deal("Agni Cells", 8, "₹31 Cr", "Pre-Series A", "Energy", True, ["Sample Fund"]), deal("Tejas Lidar", 190, "$2M", "Seed", "Semiconductors", True, [])],
                          "sectors": [["Semiconductors", 2], ["Energy", 1]], "stages": [["Seed", 2], ["Pre-Series A", 1]], "partners": [["Sample Fund", 2]]},
                      "Placeholder Ventures": {"name": "Placeholder Ventures", "about": None, "deals": [deal("Kaveri Orbital", 2, "$3.2M", "Pre-seed", "Space", True, [])],
                          "sectors": [["Space", 1]], "stages": [["Pre-seed", 1]], "partners": []}}},
        [{"name": "Meera Sample", "role": "Co-founder and CEO", "linkedin": "", "source": "https://varuna.example/team", "background": "Nine years in infrared sensor design. 31 papers. Confirmed with two former colleagues."},
         {"name": "Arjun Placeholder", "role": "Co-founder and CTO", "linkedin": "", "source": "https://varuna.example/team", "background": ""}])
    for step in ("send_questions",):
        st.tick(v, step, True)
    st.set_check(v, "s11", "verified", "Two importers and one lab project.")
    st.move(v, "Screening")
    st.move(v, "Diligence", "Strong founder call, so we started diligence early")
    st.save_coverage(v, [])
    st.save_coverage(v, [{"headline": "Varuna Photonics opens a test lab in Bengaluru", "link": "https://example.com/story", "published": ago(0)}])
    for cid, status, comment in (("a0", "verified", "Checked both founders' papers and past employers."), ("s2", "verified", "Saw the demo at 40 m in haze."),
                                 ("s5", "concern", "University assignment letter not signed yet."), ("s6", "open", "Asked for the invoices.")):
        st.set_check(v, cid, status, comment)
    st.save_note(v, None, "First call with the founders", "Founder call", P(
        "<strong>What they build.</strong> An infrared sensor grown directly on a finished silicon chip, which avoids a costly bonding step.")
        + "<h2>What I learned</h2><ul><li>First chips came back in March and image quality is close to the imported part.</li>"
          "<li>Two pilots are running. One is paid.</li><li>They need a second foundry before volume.</li></ul>"
          "<h2>What worries me</h2><p>The patent was filed by the university. The assignment letter is not signed.</p>")
    for k, h in {"recommendation": P("<strong>Continue diligence.</strong> The technology works in a demo. The open question is who owns the patent."),
                 "what_it_does": P("Varuna makes image sensors that see through haze and smoke. They are built on ordinary silicon lines, so they could cost far less than imported ones."),
                 "why_now": P("Drones and inspection robots need this vision, and imported sensors are expensive and slow to arrive."),
                 "risks": "<ol><li>The university keeps the patent.</li><li>Yield stays too low for volume.</li><li>An imported sensor drops in price.</li></ol>"}.items():
        st.patch(v, lambda x, k=k, h=h: x.setdefault("memo", {}).update({k: h}))
    seg = lambda n, c, a, r, s: {"name": n, "source": "", **{k: dict(zip(("low", "base", "high"), t)) for k, t in
                                 (("count", c), ("acv", a), ("reachable", r), ("share_5y", s))}}
    st.patch(v, lambda x: x.update(market={"name": "Varuna Photonics", "currency": "USD", "target_arr": 5_000_000, "segments": [
        seg("Drone makers", (80, 150, 300), (20_000, 50_000, 120_000), (.3, .5, .7), (.05, .15, .3)),
        seg("Inspection robots", (40, 90, 160), (30_000, 60_000, 90_000), (.4, .6, .8), (.05, .12, .2))]}))
    facts = [{"text": "India's image sensor market to reach $1.2 billion by 2031 (sample headline)", "link": "https://example.com/story", "published": ago(60)}]
    st.apply_draft(v, {**autopilot.by_rules(st.company(v), st.deals()[0], "strong", facts), "problems": [], "at": True})
    for key in ("recommendation", "what_it_does", "why_now", "risks"):
        st.approve(v, f"memo:{key}")
    st.add_task("Call the university's technology transfer office", ago(-1), v)
    st.add_task("Reference call with the paying pilot", ago(1), v)

    k = st.track(find("Kaveri Orbital"))
    st.move(k, "First meeting", "Founder is in town this week")
    st.update_company(k, {"owner": "A. Analyst", "one_liner": "Docking and refuelling hardware for small satellites."})
    st.add_task("Send the first-meeting questions", ago(-3), k)
    st.move(st.track(find("Dhruva Actuation")), "Screening", "Moved during the weekly review")
    st.track(find("Tamra Alloys"))
    x = st.add_company("Meghna Fusion", {"sector": "Energy"})
    st.move(x, "Passed", "Needs far more capital than our fund can follow")
    st.save_coverage(x, [])
    st.save_coverage(x, [{"headline": "Meghna Fusion raises $9M seed after first plasma test", "link": "https://example.com/story", "published": ago(0)}])
    st.patch(x, lambda d: d.update(passed_at=ago(70) + "T10:00:00", pass_reason="No working device yet."))
    a_ = st.track(find("Agni Cells"))
    st.update_company(a_, {"owner": "A. Analyst", "one_liner": "Sodium battery packs for buses and grid storage, without lithium."})
    st.move(a_, "Committee", "Round closes this week")
    for i, (n, vd, sc, why) in enumerate((("P. Partner", "Invest", 4, "Two paying bus operators, and the cells passed the nail test."), ("Q. Partner", "Not yet", 3, "The cost claim rests on one supplier quote.")), 1):
        st.run("INSERT INTO votes VALUES(?,?,?,?,?,?,?)", a_, i, n, vd, sc, why, now())
    for name, sector, rows, inv in (
        ("Sindhu Robotics", "Robotics", [(4, 14e5, 62e5, 78e6, 17), (3, 17e5, 65e5, 715e5, 19), (2, 21e5, 70e5, 645e5, 22), (1, 26e5, 71e5, 574e5, 24)], ("30000000", "8")),
        ("Narmada Drones", "Defence & Aerospace", [(3, 42e5, 58e5, 36e6, 31), (2, 40e5, 61e5, 299e5, 31), (1, 33e5, 64e5, 235e5, 29)], ("45000000", "11"))):
        c = st.add_company(name, {"sector": sector, "currency": "INR", "invested_amount": inv[0], "ownership": inv[1], "invested_date": ago(400), "owner": "A. Analyst"})
        st.move(c, "Invested", "Invested before we used this portal")
        for back, rev, burn, cash, hc in rows:
            st.save_metric(c, {"month": month(back), "revenue": rev, "burn": burn, "cash": cash, "headcount": hc})
    return st
