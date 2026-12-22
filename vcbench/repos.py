"""Technical signals from code: GitHub repositories on a topic, and a quick
health summary of one organisation's repos. Set GITHUB_TOKEN to raise the rate
limit (60 requests per hour without it)."""
import json
import os
import urllib.parse
from datetime import datetime, timezone

from . import http


def _headers():
    h = {"Accept": "application/vnd.github+json"}
    if os.environ.get("GITHUB_TOKEN"):
        h["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    return h


def search_url(query, pushed_after, n=30):
    q = urllib.parse.quote(f"{query} pushed:>{pushed_after}")
    return f"https://api.github.com/search/repositories?q={q}&sort=stars&order=desc&per_page={n}"


def _days(ts, now):
    if not ts:
        return None
    return (now - datetime.fromisoformat(ts.replace("Z", "+00:00"))).days


def summarize(repo, now=None):
    now = now or datetime.now(timezone.utc)
    age = _days(repo.get("created_at"), now)
    since_push = _days(repo.get("pushed_at"), now)
    stars = repo.get("stargazers_count", 0)
    lic = (repo.get("license") or {}).get("spdx_id")
    flags = []
    if since_push is not None and since_push > 180:
        flags.append("no push in 6+ months")
    if not lic or lic == "NOASSERTION":
        flags.append("no clear licence")
    if repo.get("archived"):
        flags.append("archived")
    return {"name": repo["full_name"], "stars": stars, "forks": repo.get("forks_count", 0),
            "age_days": age, "days_since_push": since_push,
            "stars_per_month": round(stars / max(age / 30, 1), 1) if age else None,
            "license": lic or "none", "open_issues": repo.get("open_issues_count", 0),
            "description": (repo.get("description") or "")[:120], "url": repo["html_url"], "flags": flags}


def search(query, pushed_after, now=None):
    data = json.loads(http.get(search_url(query, pushed_after), headers=_headers()))
    return [summarize(r, now) for r in data.get("items", [])]


def org_repos(org, now=None):
    url = f"https://api.github.com/orgs/{urllib.parse.quote(org)}/repos?sort=pushed&per_page=30"
    data = json.loads(http.get(url, headers=_headers()))
    return [summarize(r, now) for r in data]


def report(title, rows):
    L = [f"# {title}", f"{len(rows)} repositories.", "",
         "| Repo | Stars | Stars/month | Last push (days) | Licence | Flags |", "|---|---|---|---|---|---|"]
    for r in rows:
        L.append(f"| [{r['name']}]({r['url']}) | {r['stars']} | {r['stars_per_month']} | "
                 f"{r['days_since_push']} | {r['license']} | {', '.join(r['flags']) or '-'} |")
    L += ["", "Note: stars measure attention, not quality or usage. Read the code and the issues before drawing a conclusion."]
    return "\n".join(L)
