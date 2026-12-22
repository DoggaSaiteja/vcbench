"""Bottom-up market model. You supply the assumptions. The tool does the
arithmetic, shows low/base/high cases, and tells you which assumption moves the
answer most, so you know what to go and verify first."""
import json
from copy import deepcopy

SCEN = ("low", "base", "high")
PARAMS = ("count", "acv", "reachable", "share_5y")


def val(x, sc):
    return x[sc] if isinstance(x, dict) else x


def compute(inp):
    out = {}
    for sc in SCEN:
        tam = sam = som = 0.0
        rows = []
        for s in inp["segments"]:
            n, acv = val(s["count"], sc), val(s["acv"], sc)
            reach, share = val(s["reachable"], sc), val(s["share_5y"], sc)
            t = n * acv
            sm = t * reach
            so = sm * share
            tam, sam, som = tam + t, sam + sm, som + so
            rows.append({"segment": s["name"], "tam": t, "sam": sm, "som": so})
        out[sc] = {"tam": tam, "sam": sam, "som": som, "rows": rows}
    return out


def _som(inp, sc="base"):
    return compute(inp)[sc]["som"]


def sensitivity(inp):
    """Swing in 5-year revenue (SOM) when one assumption goes low to high and
    everything else stays at base. Largest swing first."""
    res = []
    for i, s in enumerate(inp["segments"]):
        for p in PARAMS:
            if not isinstance(s[p], dict):
                continue
            vals = {}
            for sc in ("low", "high"):
                t = deepcopy(inp)
                t["segments"][i][p] = val(s[p], sc)
                for q in PARAMS:  # hold everything else at base
                    if q != p:
                        t["segments"][i][q] = val(s[q], "base")
                for j, o in enumerate(t["segments"]):
                    if j != i:
                        for q in PARAMS:
                            o[q] = val(inp["segments"][j][q], "base")
                vals[sc] = _som(t, "base")
            res.append({"segment": s["name"], "param": p, "low": vals["low"], "high": vals["high"],
                        "swing": vals["high"] - vals["low"]})
    return sorted(res, key=lambda r: -r["swing"])


def what_must_be_true(inp):
    target = inp.get("target_arr")
    if not target:
        return None
    segs = inp["segments"]
    n = sum(val(s["count"], "base") for s in segs)
    if not n or not sum(val(s["count"], "base") * val(s["acv"], "base") for s in segs):
        return None
    wacv = sum(val(s["count"], "base") * val(s["acv"], "base") for s in segs) / n
    reachable = sum(val(s["count"], "base") * val(s["reachable"], "base") for s in segs)
    need = target / wacv
    return {"target_arr": target, "weighted_acv": wacv, "customers_needed": need,
            "reachable_customers": reachable, "share_of_reachable": need / reachable if reachable else None}


def fmt(x, cur="USD"):
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(x) >= div:
            return f"{cur} {x/div:.1f}{suf}"
    return f"{cur} {x:.0f}"


def to_markdown(inp, res, sens, wmbt):
    cur = inp.get("currency", "USD")
    L = [f"# Market model: {inp['name']}", "",
         "All inputs below are assumptions supplied by the analyst. Nothing here is a finding until the inputs are sourced.", "",
         "| Case | TAM (all buyers x price) | SAM (reachable) | SOM (5-year share) |", "|---|---|---|---|"]
    L += [f"| {sc} | {fmt(res[sc]['tam'], cur)} | {fmt(res[sc]['sam'], cur)} | {fmt(res[sc]['som'], cur)} |" for sc in SCEN]
    L += ["", "## By segment (base case)", "| Segment | TAM | SAM | SOM |", "|---|---|---|---|"]
    L += [f"| {r['segment']} | {fmt(r['tam'], cur)} | {fmt(r['sam'], cur)} | {fmt(r['som'], cur)} |" for r in res["base"]["rows"]]
    L += ["", "## Which assumption matters most", "Swing in 5-year revenue (SOM) when only this input moves from low to high.",
          "| Segment | Input | Low case | High case | Swing |", "|---|---|---|---|---|"]
    L += [f"| {r['segment']} | {r['param']} | {fmt(r['low'], cur)} | {fmt(r['high'], cur)} | {fmt(r['swing'], cur)} |" for r in sens[:6]]
    if sens:
        L += ["", f"**Verify first:** {sens[0]['param']} for '{sens[0]['segment']}'."]
    if wmbt:
        L += ["", "## What must be true", f"To reach {fmt(wmbt['target_arr'], cur)} ARR at a blended price of "
              f"{fmt(wmbt['weighted_acv'], cur)}, the company needs about {wmbt['customers_needed']:.0f} customers, "
              f"which is {(wmbt['share_of_reachable'] or 0)*100:.0f}% of the {wmbt['reachable_customers']:.0f} reachable ones. "
              "Ask: is that believable in the time given?"]
    L += ["", "## Sources for the inputs"] + [f"- {s}" for s in inp.get("sources", ["(none listed: add them)"])]
    return "\n".join(L)


def clean(inp):
    """Check a model typed into the portal and turn every input into numbers."""
    segs = []
    for s in (inp.get("segments") or [])[:20]:
        seg = {"name": str(s.get("name") or "Unnamed segment")[:120], "source": str(s.get("source") or "")[:500]}
        for p in PARAMS:
            v = s.get(p) or {}
            v = v if isinstance(v, dict) else {sc: v for sc in SCEN}
            seg[p] = {}
            for sc in SCEN:
                try:
                    x = float(v.get(sc) or 0)
                except (TypeError, ValueError):
                    raise ValueError(f"'{v.get(sc)}' in {seg['name']} is not a number")
                if not 0 <= x < 1e15:
                    raise ValueError(f"{seg['name']}: numbers must be zero or more")
                if p in ("reachable", "share_5y") and x > 1:
                    raise ValueError(f"{seg['name']}: percentages must be between 0 and 100")
                seg[p][sc] = x
            if not seg[p]["low"] <= seg[p]["base"] <= seg[p]["high"]:
                raise ValueError(f"{seg['name']}: low must be the smallest and high the largest")
        segs.append(seg)
    return {"name": str(inp.get("name") or ""), "currency": str(inp.get("currency") or "USD")[:3],
            "target_arr": max(0.0, float(inp.get("target_arr") or 0)), "segments": segs}


def analyse(inp):
    inp = clean(inp)
    if not inp["segments"]:
        return {"inputs": inp, "cases": None, "sensitivity": [], "must_be_true": None}
    return {"inputs": inp, "cases": compute(inp), "sensitivity": sensitivity(inp)[:6],
            "must_be_true": what_must_be_true(inp)}


def run(path):
    with open(path, encoding="utf-8") as f:
        inp = json.load(f)
    res = compute(inp)
    sens = sensitivity(inp)
    wmbt = what_must_be_true(inp)
    return inp, res, sens, wmbt, to_markdown(inp, res, sens, wmbt)
