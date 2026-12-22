# Setup, sharing, and how it works inside

## Which way should we run it?

| | On one laptop | Shared team portal |
|---|---|---|
| For | Trying it, or working alone | A firm |
| Opens on | That laptop | Any laptop or phone with a browser, including Mac |
| People install | Python and this folder | Nothing |
| Everyone sees the same companies | No, each laptop has its own | Yes |
| Logins, votes, links for founders and experts | No | Yes |
| Updates when your laptop is off | No | Yes |
| Cost | Free | Hosting, paid monthly |

Emailing this folder to people gives each of them a separate, empty portal. To work together, use the shared portal.

## On one laptop

1. Install Python 3.9 or newer from python.org. On Windows, tick **Add python.exe to PATH**.
2. Unzip this folder.
3. Open it:
   - **Windows:** double-click `Open vcbench.pyw`. Your browser opens, and no other window appears. (Windows may show it without the `.pyw` ending.) If Windows asks which app to use, choose **Python**.
   - **Mac:** double-click `start.command`. The first time, macOS blocks it. Open **System Settings, Privacy & Security**, scroll down, and click **Open Anyway**. If the Mac says you do not have permission, open Terminal, type `bash ` with a space after it, drag the file in, and press Return.
4. To stop it, click **Close portal** at the bottom left. On a Mac, a Terminal window stays open while it runs.

## Shared team portal

These steps use Render, because the files for it are included. Any service that runs a Dockerfile, gives HTTPS and has a permanent disk works too.

1. **Put this folder on GitHub**: make a private repository, choose **uploading an existing file**, and drag in everything except the `data` folder.
2. In your laptop portal, open **Settings, Put this online**, paste the repository's address and click **Open Render**. Sign in and connect GitHub when it asks. (Or on render.com choose **New, Blueprint** and pick the repository.)
3. Approve it. It makes one small server and a 1 GB disk. Check the price it shows first. The free plan does not work, because it has no permanent disk and would lose your data. `ANTHROPIC_API_KEY` is optional and can stay empty.
4. When it is live, open the service's **Logs**. You will see a line starting with `https://` and containing `/join/`. Open it once. It creates the first partner, which is you.
5. In the portal, open **Settings, Team, Invite**, pick a role, and send each person their link. A link works once, for 7 days.
6. Bringing work from a laptop? There, use **Settings, Download backup**. Here, use **Restore backup**.
7. Using your own web address? Add it in Render, then set the environment variable `VCBENCH_URL` to the full address, starting with `https://`.

To try the team portal on your own computer first: `python -m vcbench team` (on a Mac, `python3 -m vcbench team`), then open the link it prints.

### Who can do what

| Role | Can do |
|---|---|
| Partner | Everything: vote, settings, invite and remove people, delete, backup |
| Associate, Analyst | Everything on companies. No votes, settings, deletion or backup. |
| Viewer | Read everything, change nothing |
| Founder, expert, vendor | No account. A private link shows only what you chose, for 30 days, and you can switch it off. |

A Viewer sees **every** company. For anyone outside the firm, use a private link.

### Before real confidential data goes in

- Ask someone who works in security to review it. It has automated security tests, but no outside review.
- Save a backup somewhere else every week. The daily copies sit on the same disk.
- Decide how long you keep founders' details, and tell founders. India's data protection law (the DPDP Act) and similar laws may apply. Ask a lawyer.

## Where the data is stored

Everything is in **one SQLite database file**. SQLite is a complete database that lives in a single file, so there is no database server to run.

| What | Where |
|---|---|
| Laptop portal | `data/vcbench.db` inside this folder |
| Team portal | `/data/team.db` on the server's disk |
| Daily copies, two weeks | `backups` folder beside it |
| Web pages already read | `cache` folder. Safe to delete. |

| Table | Holds |
|---|---|
| `articles` | Every funding headline read, untouched |
| `companies` | One row per company: details, checklist, founders, rounds, market model, memo |
| `notes`, `tasks`, `activity` | Notes, to-dos, and the history of who did what |
| `metrics` | Monthly portfolio numbers |
| `votes` | Partner votes |
| `users`, `sessions`, `invites`, `shares` | Accounts and links. Passwords are stored only as salted hashes, and links and sessions only as hashes. |
| `kv` | Settings, what each person looks for, and playbook progress |

Without a Claude key, nothing goes to any AI service. With one, the research on a company goes to Anthropic, including your notes and founders' answers unless you untick that in Settings. The key is kept in the database, never shown again, and left out of backups. Otherwise the portal sends only search words (company, founder and investor names, topics) to the news, arXiv, GitHub, Wikipedia and OpenAlex services, and reads company websites.

## What it is built with

| Part | Tool | Why |
|---|---|---|
| Server and research | Python, standard library only | Nothing to install, starts with a double-click |
| Database | SQLite | One file, easy to back up |
| Pages | HTML, CSS and plain JavaScript | No build step, quick to change |
| Word files | Written directly in the .docx format | No extra package |
| Hosting | Docker, `render.yaml` | Runs the same everywhere |
| News | Google News (laptop) or GDELT (team), Inc42, YourStory, Entrackr (through the search) | GDELT allows business use |
| Research | arXiv, GitHub, Wikipedia, OpenAlex (free key) | Public and free |
| Tests | Python `unittest`, 87 tests | Run without the internet |

It uses rules to read headlines. Claude is used only for reports, and only with your key. It was built with help from Claude.

## How a deal flows through it

1. **Fetch.** Every six hours the portal reads the feeds and searches.
2. **Read.** Rules pull the company, amount, stage, sector and investors from each headline (`news.py`).
3. **Merge.** Headlines about the same round become one deal.
4. **Rank.** Each deal is rated strong, medium or weak against the size, stages, sectors and place you chose.
5. **Track.** One click puts a deal in the pipeline.
6. **Research and write.** This starts by itself. It reads the website, news, papers, code, founders and past investors (`autopilot.py`, `dossier.py`, `people.py`, and `ai.py` with a key), and drafts the report.
7. **Correct.** You read the report and click any text to change it. Your changes are never overwritten.
8. **Decide.** You make the calls and checks a computer cannot, partners vote, and the reason is kept.
9. **Remember.** If you passed and the company later raises, it comes back to you.

## When something goes wrong

| Problem | Try |
|---|---|
| "Python is not installed" | Install it again, and on Windows tick **Add python.exe to PATH** |
| Windows says Smart App Control blocked something | You opened an older version with a `.bat` file, which Windows blocks when it was downloaded. Use this version. Leave Smart App Control on. |
| Nothing happens on Windows | Look at `data/portal.log`, and check that Python came from python.org |
| No news arrives | **Settings, Last fetch** shows which source failed and why |
| Forgot a password | A partner clicks **Reset password** in Settings and sends the link |
| The only partner is locked out | Nobody else can reset it. Have two partners from the start. |
| Team data vanished after a restart | The server has no permanent disk at `/data` |
