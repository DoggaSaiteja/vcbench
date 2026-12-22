"""The firm's one way of working. Every company goes through the same steps, and
most steps tick themselves when the work exists in the portal. Moving a company on
with steps missing is possible, but it needs a written reason that stays in its history."""
from .store import MEMO_SECTIONS, WANT

# key, what to do, why it matters, how to do it well, tab where the work happens, test (None = ticked by hand)
def _note(kind, n=1):
    return lambda c: sum(x["kind"] == kind for x in c["notes"]) >= n


def _memo(*keys):
    return lambda c: all(c["memo"].get(k) for k in keys)


def _closed(area, n=1, found=False):
    done = ("verified", "concern", "not relevant") + (("found",) if found else ())  # "found" is the portal's own work
    return lambda c: sum(k["area"] == area and k["status"] in done for k in c["checks"]) >= n


def _read(*keys):
    """Written, and a person has read or changed it."""
    return lambda c: all(c["memo"].get(k) and c["states"].get(f"memo:{k}") != "draft" for k in keys)


STAGES = [
    {"stage": "New", "goal": "Decide in ten minutes whether this deserves an hour.", "ends": "You can say in one line what they do and why it might fit.", "steps": [
        ("one_liner", "Write what they do in one line", "If you cannot say it simply, a partner cannot repeat it.",
         "Name the product, who uses it and what it replaces. Leave out words like platform and revolutionary.", "details", lambda c: c["one_liner"]),
        ("website", "Add their website", "It is the first source, and the research needs it.", "Search the name with the founder or city. Check it is the right company.", "details", lambda c: c["url"]),
        ("owner", "Name one owner", "Companies without an owner get forgotten.", "The owner replies to founders and keeps this page current.", "details", lambda c: c["owner"])]},
    {"stage": "Screening", "goal": "Find out what is publicly known before using a founder's time.", "ends": "You have a reason to meet, and five good questions.", "steps": [
        ("research", "Run the research", "It collects the website, news, code, rounds, founders and investors in one go.",
         "It starts by itself when you track a company.", "report", lambda c: c.get("report") or c.get("people", {}).get("at")),
        ("read_report", "Read the report and fix what is wrong", "The draft is only as good as what is public.", "Click any text to change it. Press Looks right when it is.", "report",
         lambda c: c.get("report_checked")),
        ("founders", "Confirm who the founders are and their background", "Investors weigh the team more than the product or the market.",
         "Check each person on LinkedIn, in papers and in past companies. Then write down only what you have confirmed.", "people",
         lambda c: any(f.get("background") for f in c.get("founders_list", []))),
        ("history", "Know the funding history and who is already in", "It tells you the price so far, who can follow on, and whom to call.",
         "Compare the rounds found with what the company says. Add any that are missing.", "people", lambda c: c.get("people", {}).get("rounds") or c.get("own_rounds")),
        ("rivals", "List three alternatives the customer has", "There is always one, even if it is doing nothing.", "Write them beside the Competition question.", "evidence", _closed("Competition", found=True)),
        ("why_now", "Write why now", "Most good ideas were tried before. Something has to have changed.", "Look for a new law, a cost that fell, a new material or a new buyer.", "report", _memo("why_now"))]},
    {"stage": "First meeting", "goal": "Learn what is not public, and whether you want to work with these people.", "ends": "You would be disappointed to miss this company.", "steps": [
        ("send_questions", "Prepare the questions", "Founders judge you by your questions too.", "Open the question list, keep the best eight, and do not ask what the website already answers.", "evidence", None),
        ("founder_call", "Write up the founder call the same day", "Memory fades by the next morning.", "Use the Founder call note. Separate what they said from what you think.", "notes", _note("Founder call")),
        ("answers", "Record at least five answers", "An answer that is not written down gets asked again.", "Mark each check as verified, a concern or not relevant, with one line of proof.", "evidence",
         lambda c: sum(k["status"] not in ("open", "found") for k in c["checks"]) >= 5),
        ("market_model", "Build a first market model with sources", "Counting buyers yourself shows more than a report's big number.", "Every segment needs a source. Then test the assumption that matters most.", "market",
         lambda c: (c.get("market") or {}).get("segments") and all(s.get("source") for s in c["market"]["segments"]))]},
    {"stage": "Diligence", "goal": "Try to prove yourself wrong.", "ends": "The big risks are either closed or named.", "steps": [
        ("customer_refs", "Speak to two customers or pilots", "What customers do matters more than what the deck says.", "Find one yourself, not only those the founder offers. Ask what they pay and what they would change.", "notes", _note("Customer reference", 2)),
        ("tech_review", "See the technology work", "The main risk is often that it does not work outside the demo.", "Write down the test conditions, not only the result.", "notes", _note("Technical review")),
        ("expert", "Speak to one independent expert", "You are not the expert, and neither is the founder's friend.", "Ask first whether they have a conflict of interest.", "notes", _note("Expert call")),
        ("ip", "Settle who owns the IP", "University research often belongs to the university until it is signed over.", "Ask for the signed assignment, not a promise.", "evidence", _closed("IP")),
        ("founder_refs", "Call two people who worked with the founders", "It is the most honest view you will get.", "Ask: would you work for them again? Get the founder's consent before calling a current employer.", "people", None),
        ("numbers", "Check cash, burn and the cap table", "It decides how much they need and who is already in control.", "Ask for bank statements and the shareholder list. A lawyer or accountant should review them.", "evidence", _closed("Funding"))]},
    {"stage": "Committee", "goal": "Help the partners decide, not sell them the deal.", "ends": "A decision, with the reason written down.", "steps": [
        ("memo", "Finish every memo section", "Writing finds the holes that talking hides.", "Say what you think first, then the evidence. Read and correct every section.", "report", _read(*(k for k, _, _ in MEMO_SECTIONS))),
        ("against", "Write the best case against investing", "If you cannot argue against it, you do not understand it yet.", "A first version is in the report. Ask a colleague to add to it.", "report", _read("case_against")),
        ("vote", "Vote before you talk", "The first person to speak pulls everyone else along.", "Each partner votes alone, with a reason. Votes are shown to a partner only after they cast their own.", "decision", lambda c: c["votes"]["count"] >= 1),
        ("committee_note", "Record the discussion and the decision", "In three years this shows whether you were right for the right reason.", "Use the Committee discussion note.", "notes", _note("Committee discussion"))]},
    {"stage": "Invested", "goal": "Be useful, and notice trouble early.", "ends": "You exit the investment.", "steps": [
        ("terms", "Record the investment", "Ownership and price are needed for every later decision.", "Amount, date, ownership and post-money value.", "portfolio", lambda c: c["invested_amount"] and c["ownership"]),
        ("first_numbers", "Collect monthly numbers", "Cash problems show up in the numbers months before they show up in a call.", "Agree on four numbers with the founder: revenue, burn, cash and people.", "portfolio", lambda c: c["metrics"]),
        ("rhythm", "Agree on a monthly call", "Help offered on schedule is easier to accept than help offered in a crisis.", "Ask what one thing would help most this month.", "portfolio", None)]},
]

RHYTHM = [("Every morning, 20 minutes", "Read Today. Open the new rounds, track or hide each one, and clear tasks that are due."),
          ("Every week", "Open the partner meeting brief before the Monday meeting. Move or pass every company that has not moved in two weeks."),
          ("Every month", "Update portfolio numbers. Read the reasons you passed on companies and see what you got wrong.")]

# The analyst's own path. test looks at the whole portal.
PATH = [
    {"week": "Week 1: learn to look", "steps": [
        ("thesis", "Choose what you are looking for", "Agree the sectors, stages and round size with a partner. A clear choice makes it easy to say no.", "sourcing", lambda p: p["thesis"]),
        ("track3", "Read 20 rounds and track three", "For each, ask who pays for this and why now. Hide the ones that do not fit.", "sourcing", lambda p: p["companies"] >= 3),
        ("words", "Learn the words listed on this page", "Be able to explain each to a friend.", "playbook", None)]},
    {"week": "Week 2: learn to ask", "steps": [
        ("research1", "Research one company fully", "Track a startup, wait for its report, then check every claim that matters by hand.", "pipeline", lambda p: p["researched"] >= 1),
        ("call1", "Join a founder call and write the note", "Listen more than you talk. Write it up the same day.", "pipeline", lambda p: p["kinds"].get("Founder call", 0) >= 1),
        ("pass1", "Pass on one company, with a real reason", "Tell the founder quickly and kindly. A clear no is a favour.", "pipeline", lambda p: p["passed"] >= 1)]},
    {"week": "Week 3: learn to check", "steps": [
        ("model1", "Build one market model from the bottom up", "Count real buyers. Give every number a source.", "pipeline", lambda p: p["models"] >= 1),
        ("ref1", "Make a customer reference call", "Ask what they used before and what they would miss.", "pipeline", lambda p: p["kinds"].get("Customer reference", 0) >= 1),
        ("expert1", "Talk to an expert in one field you cover", "Start a list of people you can call again.", "research", lambda p: p["kinds"].get("Expert call", 0) >= 1)]},
    {"week": "Week 4: learn to decide", "steps": [
        ("memo1", "Write one full memo", "Even for a company you would pass on. It is the best practice there is.", "pipeline", lambda p: p["memos"] >= 1),
        ("present", "Present it to a partner in five minutes", "Start with your recommendation. Then the one thing that worries you most.", "pipeline", None),
        ("review", "Look back at the month", "Which companies do you wish you had called sooner? Tell a partner.", "today", None)]},
]

WORDS = [("Seed, Series A", "Early funding rounds. Seed pays for finding out whether it works. Series A pays for growing what works."),
         ("Lead investor", "The investor who sets the price and terms and usually puts in the most."),
         ("Pre-money, post-money", "The company's agreed value before and after the new cash. Ownership is what you invest divided by post-money."),
         ("Dilution", "Your share shrinks when new shares are issued. 10% becomes 8% after a round that sells 20%."),
         ("Pro rata", "The right to invest again in the next round to keep your share."),
         ("Cap table", "The list of who owns what."), ("Term sheet", "A short summary of the deal. Most of it is not legally binding."),
         ("Liquidation preference", "Investors are paid back first, up to an agreed amount, when a company is sold."),
         ("Burn and runway", "Burn is cash lost per month. Runway is cash divided by burn, in months."),
         ("TAM, SAM, SOM", "The whole market, the part you can reach, and the part you can win."),
         ("TRL", "Technology readiness level, from 1 for a basic idea to 9 for proven in real use."),
         ("SCOMET", "India's export control list for goods and technology with military or dual use.")]


def for_company(c, extra=None):
    """The roadmap for one company: every stage, every step, what is done and what comes next."""
    ticks, out, nxt = c.get("steps_done", {}), [], None
    names = [s["stage"] for s in STAGES]
    at = names.index(c["pipeline"]) if c["pipeline"] in names else -1
    for i, s in enumerate(STAGES):
        steps = []
        for key, title, why, how, tab, test in s["steps"]:
            steps.append({"key": key, "title": title, "why": why, "how": how, "tab": tab, "auto": test is not None,
                          "done": bool(test(c)) if test else bool(ticks.get(key))})
        for x in (extra or {}).get(s["stage"], []):
            steps.append({"key": x["key"], "title": x["title"], "why": "Added by your firm.", "how": "", "tab": "", "auto": False, "done": bool(ticks.get(x["key"]))})
        if nxt is None and 0 <= i <= at and (i == at or names[at] != "Invested"):  # an old investment is not sent back to step one
            step = next((x for x in steps if not x["done"]), None)
            nxt = {**step, "stage": s["stage"]} if step else None
        out.append({"stage": s["stage"], "goal": s["goal"], "ends": s["ends"], "steps": steps, "state": "past" if i < at else "now" if i == at else "later"})
    ready = names[at + 1] if nxt is None and 0 <= at < len(names) - 1 else None
    return {"stages": out, "next": nxt, "ready_for": ready}


def missing(c, to, extra=None):
    """Steps not finished in the stages a move would leave behind."""
    names = [s["stage"] for s in STAGES]
    if to not in names or c["pipeline"] not in names or names.index(to) <= names.index(c["pipeline"]):
        return []
    return [x["title"] for s in for_company(c, extra)["stages"][: names.index(to)] for x in s["steps"] if not x["done"]]


def path_key(store):
    return f"path_done:{store.user['id']}" if store.user else "path_done"


def guide(store):
    """The playbook page: the shared steps, plus the analyst's own progress."""
    full = [store.company(c["id"], light=True) for c in store.companies()]
    me = store.user
    if me:  # in a team, the path counts this person's own work
        full = [c for c in full if c["owner"] == me["name"] or any(n.get("author") == me["name"] for n in c["notes"])]
    kinds = {}
    for c in full:
        for n in c["notes"]:
            if me and n.get("author") != me["name"]:
                continue
            kinds[n["kind"]] = kinds.get(n["kind"], 0) + 1
    p = {"thesis": store.want() != WANT, "companies": len(full), "researched": sum(bool(c.get("report_checked")) for c in full),
         "passed": sum(c["pipeline"] == "Passed" for c in full), "kinds": kinds, "models": sum(bool(c.get("market")) for c in full),
         "memos": sum(_read(*(k for k, _, _ in MEMO_SECTIONS))(c) for c in full)}
    ticks = store.kv(path_key(store), {})
    path = [{"week": w["week"], "steps": [{"key": k, "title": t, "how": h, "page": pg, "auto": test is not None,
                                          "done": bool(test(p)) if test else bool(ticks.get(k))} for k, t, h, pg, test in w["steps"]]} for w in PATH]
    extra = store.kv("extra_steps", {})
    stages = [{"stage": s["stage"], "goal": s["goal"], "ends": s["ends"],
               "steps": [{"key": k, "title": t, "why": w, "how": h} for k, t, w, h, _, _ in s["steps"]]
               + [{**x, "why": "Added by your firm.", "how": "", "own": True} for x in extra.get(s["stage"], [])]} for s in STAGES]
    return {"path": path, "stages": stages, "rhythm": RHYTHM, "words": WORDS}
