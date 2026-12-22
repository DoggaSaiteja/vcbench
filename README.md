# vcbench

A deal and research portal for startup investing in India. It covers every sector, stage and round size, and rates each startup only against what you choose. Run it on your own laptop (Windows, Mac or Linux), or as one shared portal for a whole team.

**Setting it up, sharing it, and how it works inside: see [SETUP.md](SETUP.md).**

![Startups screen, sample data](docs/startups.png)

*Screenshots use the built-in sample portal. Every company in it is invented.*

## Start it

You need Python 3.9 or newer. There is nothing else to install and no API key. For a shared portal with logins, follow [SETUP.md](SETUP.md).

| | Your portal | Sample portal (invented data) |
|---|---|---|
| Windows | double-click `Open vcbench.pyw` | double-click `Open sample.pyw` |
| Mac | double-click `start.command` | double-click `start-sample.command` |
| Linux | `bash start.command` | `bash start.command demo` |

Your browser opens. On Windows no other window appears: click **Close portal** at the bottom left to stop it. The news is read by itself the first time. Choose what you look for in **Startups**, then follow **Playbook**.

Moving from an earlier version: close the old portal and copy its `data` folder into this one. Your companies and notes come with it.

## Track a company, get a report

Click **Track** and the portal does the rest: it finds the website, reads it and the news, looks up founders, past rounds and investors, and writes a 12-part report with the case for and against. You read it and click any text to change it. What you change is never overwritten.

Every part is marked **Draft** until a person presses **Looks right**. The report also lists what could not be found.

| | Without a Claude key | With a Claude key |
|---|---|---|
| Cost | Free | Paid to Anthropic. By our estimate, about half a dollar per company |
| How it writes | Joins up what it found, using rules | Claude searches the web, then writes each part with numbered sources |
| Market size numbers | Headlines that quote a figure | A model counted from the buyers up, with assumptions marked |

![Report, sample data](docs/report.png)

## Why each person would open it every morning

| You are | What it takes off your desk |
|---|---|
| Partner | **Second look:** when a company you passed on raises money, it comes back with the reason you gave, and asks if it still holds. **Blind votes:** partners vote alone before they talk, so nobody follows the first voice. |
| Associate | Every company shows its next step and how long it has been quiet. A partner meeting brief writes itself. |
| Analyst | A four-week path, a step-by-step playbook, research in one click, and a one-page prep sheet before each call. |
| Founder | One private link instead of a long email thread, and a date by which the firm promises to reply. |
| Outside expert or vendor | A link with only the questions meant for them. Their review files itself. |

## What it does

| Screen | What it is for |
|---|---|
| Today | What to look at next, tasks, portfolio alerts, and a brief for the partner meeting |
| Playbook | A four-week path for new analysts, the six stages every company goes through, and the words to know. Firms can add steps. |
| Startups | Funding rounds from public news, merged so each appears once. Drag a range for round size and tick stages, sectors and place. Each startup is then rated strong, medium or weak against those choices. Nothing is preset and nothing is hidden. |
| Pipeline | Board from first look to invested or passed. Passing asks for the reason. |
| Company: Report | The written report. Click any text to change it. Exports to Word and PDF. |
| Company: Steps | What a person still has to do, such as calls and checks. Moving on is never blocked, and open steps are noted in the history. |
| Company: Founders and investors | Founders' backgrounds, past rounds, and what each past investor backs and with whom |
| Company: Evidence | Reads the company's site, news and public code into a diligence checklist, plus standard questions for founders |
| Company: Market | Bottom-up market model. Shows which assumption to verify first. |
| Company: Decision | Votes with a reason, hidden until you give your own |
| Company: Notes and Memo | Formatted notes with a starting outline for each kind of call, and an investment memo. Both export to Word or PDF. |
| Research | arXiv papers, papers per quarter, recurring authors, and GitHub activity |
| Portfolio | Monthly numbers, runway, and alerts for low cash, falling revenue or missing updates |

The rule behind it: **the tool collects evidence and never judges a company.** Each finding is marked as a company claim, third party, or not public. Memo sections nobody has written stay marked "Not written yet".

![Evidence checklist, sample data](docs/evidence.png)

![Founders and investors, sample data](docs/people.png)

## Does it stay up to date?

While the portal is open it reads the news every six hours (you can change this), and checks for stories about companies in your pipeline. When you open it after days away, it catches up at once: Google News searches cover the last 30 days, and other feeds hold only their latest stories. When your computer is off, nothing runs. "New" means new since your last visit.

## Where the data comes from

| What | Source | How sure |
|---|---|---|
| New rounds | News search (Google News on a laptop, GDELT in the team portal), Inc42 and YourStory feeds, Entrackr through the news search | Read from headlines. Open the article. |
| Company | Its own website, following `robots.txt`, and news | Company claims are marked as claims |
| Founders | Team page, news, arXiv, and OpenAlex with a free key | Matched by name, so the analyst confirms each one. Unconfirmed text is marked as a draft. |
| Investors | Rounds that name them in headlines, and Wikipedia | Incomplete. Small investors are often left out. |
| By hand | LinkedIn, patents, company filings, court records | Links open the right search |

Research on people covers work history only.

## What broke in the first live run, and the fix

On 22 December 2026 the first version ran on real news and listed 47 "deals". They were about 25 companies.

| Problem | Cause | Fix |
|---|---|---|
| One company listed nine times | Merged only on identical names | `same_round()` in `news.py` compares name, amount and date, and copes with a misspelt name |
| Weekly roundups read as companies | Any text before "raised" was taken as a name | Roundup rule, and a check that the text looks like a name |
| An insurer tagged Life Sciences | "gene" matched "**Gene**ral Atlantic" | Whole-word matching |
| Lead investors missed | Only lower-case "led by" was read | Also reads "Led by" and "Gruhas-Led" |
| Two tests failed on Windows | Files were saved without naming UTF-8, so ₹ could not be written | UTF-8 named on every read and write |

Those 47 headlines are now a test file. They give 25 companies, now that no sector or country is left out.

## How it is built

```
news.py     feeds, reading headlines, merging, rating        store.py    the SQLite database and its rules
dossier.py  company website, news and code into a checklist   autopilot.py  finds the website, runs the research, writes the report   ai.py  optional Claude research
server.py   web server, API, automatic updates
market.py   market model                                      reports.py  memo, founder questions, partner brief
people.py   founders, rounds, investors                       playbook.py the steps, the analyst path, the words
accounts.py logins, roles, invites, private links
papers.py   arXiv        repos.py   GitHub                    docs.py     HTML cleaning, print pages, Word files
static/     the pages, in plain JavaScript                    http.py     every web request goes through here
```

Choices and their cost:

- **Rules for headlines, AI only if you add it.** Headlines follow patterns, and rules are free, repeatable and explainable. The cost is unusual wording: a headline that never names its field is filed under Other. You can correct any deal.
- **Articles are stored raw and re-read each time.** Improving a rule also improves old deals. It would need caching at tens of thousands of articles.
- **Standard library only.** It starts with a double-click on Windows. The cost is writing the Word export and the routing by hand.
- **SQLite, one file.** Nothing to install, easy to back up, and enough for one firm. The cost is one server at a time. Hundreds of users would need PostgreSQL.
- **The rating is yours.** Strong means everything you chose matches. Weak means nothing matches, or most of it does not. It says nothing about quality, and with no choices there is no rating.

## Tests

`python -m unittest discover -s tests` runs 87 tests without the internet: sourcing on the real headlines, founders and investors, the playbook, evidence, market arithmetic, database, backup, documents, the server, and the team portal (logins, roles, private links, hidden votes).

## Limits

- Not run live yet in this version: the Claude research, news, GDELT, arXiv, GitHub and company sites were tested with saved responses only.
- Details come from headlines. Open the article before relying on them. Old news can reappear with a new date.
- The laptop version has no login. Use the team portal, never the laptop version, on a server.
- Not checked by an outside security reviewer. Do that before storing other firms' data.
- Not tested on a real Mac, or on a real hosting service.
- Website finding checks that the page names the company and something else agrees. It can still pick a namesake, so look at the address first.
- Patents, company filings and court records are links to check by hand.
- `data/` holds your private notes and is kept out of Git by `.gitignore`. If you upload through the GitHub website, leave that folder out yourself.
- **Google News is for personal, non-commercial use.** The team portal uses [GDELT](https://www.gdeltproject.org/) instead, which allows commercial use and covers about three months. Check the terms of the other feeds before selling this.

Built with help from Claude. The Libre Franklin typeface is under the SIL Open Font License (`vcbench/static/fonts/OFL.txt`).
