"""Commands. With none, it opens the portal."""
import argparse
import json
import os
import sys
from pathlib import Path

from . import demo, dossier, market, news, papers, reports, repos, server
from .http import DATA
from .store import Store

ROOT = Path(__file__).resolve().parent.parent


def config():
    return json.loads((ROOT / "config.json").read_text(encoding="utf-8"))


def main(argv=None):
    for s in (sys.stdout, sys.stderr):  # older Windows terminals cannot print the rupee sign otherwise
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="vcbench", description="Research and deal workbench for deep tech investing.")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("open", help="open the portal (the default)")
    t = sub.add_parser("team", help="run the shared portal with logins")
    t.add_argument("--url", default=os.environ.get("VCBENCH_URL") or os.environ.get("RENDER_EXTERNAL_URL") or "", help="the address people will open")
    sub.add_parser("demo", help="open a separate portal filled with invented companies")
    n = sub.add_parser("news", help="fetch funding news into the portal and list it here")
    n.add_argument("--file", help="read one RSS file instead of the live feeds")
    p = sub.add_parser("papers", help="recent arXiv papers on a topic")
    p.add_argument("query")
    p.add_argument("--trend", action="store_true")
    r = sub.add_parser("repos", help="GitHub repositories of one organisation")
    r.add_argument("org")
    d = sub.add_parser("dossier", help="public evidence on one company")
    d.add_argument("--name", required=True)
    d.add_argument("--url", required=True)
    m = sub.add_parser("market", help="market model from a JSON file")
    m.add_argument("inputs")
    a = ap.parse_args(argv)

    if a.cmd == "demo":
        return server.serve(demo.build(DATA / "demo.db", config()), a.port + 20, True, not a.no_browser)
    if a.cmd == "papers":
        return print(papers.report(a.query, papers.parse_arxiv(papers.http.get(papers.arxiv_url(a.query, 50))),
                                   papers.trend(a.query) if a.trend else None))
    if a.cmd == "repos":
        return print(repos.report(f"GitHub organisation: {a.org}", repos.org_repos(a.org)))
    if a.cmd == "dossier":
        d_ = dossier.collect(a.name, a.url)
        return print(dossier.to_markdown(d_, dossier.checklist(d_)))
    if a.cmd == "market":
        return print(market.run(a.inputs)[4])
    if a.cmd == "team":
        port = int(os.environ.get("PORT") or a.port)
        return server.serve_team(Store(DATA / "team.db", config()), a.url or f"http://localhost:{port}", port)
    store = Store(DATA / "vcbench.db", config())
    if a.cmd == "news":
        if a.file:
            added = store.add_articles(news.parse_feed(Path(a.file).read_text(encoding="utf-8"), "file"))
        else:
            out = server.App(store).refresh(lambda msg: print(msg.ljust(60), end="\r"))
            added = out["added"]
            for f in out["feeds"]:
                print(f"{'FAILED' if f['error'] else 'ok':7}{f['count']:4} items  {f['label']}  {f['error']}")
        deals = store.deals()[0]
        for x in deals:
            print(f"{'NEW ' if x['new'] else '    '}{x['company'][:32]:33}{x['amount_text']:12}{x['stage']:14}{', '.join(x['sectors'])}")
        (DATA / "deals.csv").write_bytes(reports.deals_csv(store))
        return print(f"\n{added} new articles, {len(deals)} deals. Also saved to data/deals.csv")
    server.serve(store, a.port, False, not a.no_browser)
