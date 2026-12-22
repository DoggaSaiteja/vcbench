// Research, Portfolio list, Settings
import { S, html, on, api, job, toast, dialog, field, options, day, monthName, money, ext, plural, raw, $, formData, linkDialog } from "./lib.js";
import { reload, render } from "./app.js";
import { investorCard } from "./company.js";

const R = { kind: "papers", q: "", trend: true, org: false, busy: "", papers: null, repos: null, investor: null, guide: null, err: "" };
on("r-kind", el => { R.kind = el.dataset.kind; R.err = ""; render(); });
on("r-search", async () => {
  R.q = $("#rq").value; const kind = R.kind, box = $("#ropt")?.checked; if (kind === "investor") { /* no option */ } else kind === "papers" ? (R.trend = box) : (R.org = box); R.err = "";
  await api(kind === "investor" ? "investor" : "research/" + kind, { name: R.q, query: R.q, trend: R.trend, org: R.org }); R.busy = "Starting"; render();
  try { R[kind] = await job(kind, m => { R.busy = m; const e = $("#rbusy"); if (e) e.textContent = m; }); } catch (e) { R.err = e.message; } finally { R.busy = ""; render(); }
});
document.addEventListener("keydown", e => { if (e.key === "Enter" && e.target.id === "rq" && !R.busy) $('[data-do="r-search"]').click(); });
on("save-link", el => {
  const live = S.data.companies; if (!live.length) throw new Error("Add a company to the pipeline first");
  dialog({ title: "Save to a company", body: html`<p>${el.dataset.title}</p><label><span>Company</span><select name="cid">${live.map(c => html`<option value="${c.id}">${c.name}</option>`)}</select></label>${field("Why it matters", "why", "")}`,
    onSave: async f => { await api(`company/${f.cid}/link`, { kind: el.dataset.kind, title: el.dataset.title, url: el.dataset.url, detail: f.why || el.dataset.detail }); await reload(); toast("Saved to the company"); } });
});

export function research() {
  const P = R.kind === "papers", I = R.kind === "investor";
  return html`<div class="top"><div><h1>Research</h1><p>${I ? "What an investor has backed, at what stage and with whom, read from news headlines." : P ? "Recent scientific papers from arXiv: is a field heating up, and who keeps publishing in it?" : "Public code on GitHub: what is active, and is a company's code maintained?"}</p></div></div>
  <div class="tabs">${[["papers", "Papers"], ["repos", "Code"], ["investor", "Investors"]].map(([k, t]) => html`<a href="#/research" data-do="r-kind" data-kind="${k}" ${R.kind === k ? raw('aria-current="page"') : ""}>${t}</a>`)}</div>
  <div class="filters"><input type="search" id="rq" style="width:min(420px,100%)" value="${R.q}" placeholder="${I ? "Speciale Invest" : P ? '"quantum dot" infrared' : "infrared camera"}" aria-label="Topic"><button class="btn main" data-do="r-search" ${R.busy ? raw("disabled") : ""}>Search</button>
    ${!I && html`<label><input type="checkbox" id="ropt" ${(P ? R.trend : R.org) ? raw("checked") : ""}>${P ? "Count papers per quarter (about 30 seconds)" : "This is an organisation's name"}</label>`}</div>
  ${R.busy && html`<p class="banner" id="rbusy">${R.busy}</p>`}${R.err && html`<p class="banner bad">${R.err}</p>`}
  ${I ? R.investor ? html`<section class="panel">${investorCard(R.investor)}</section>` : html`<section class="panel"><p class="empty">Type an investor's name. Use it to see who could lead a round, or who is likely to compete for one.</p></section>` : P ? papers() : repos()}`;
}
function papers() {
  const p = R.papers; if (!p) return html`<section class="panel"><p class="empty">Search a topic. Put exact phrases in quotes, such as "solid state battery".</p></section>`;
  if (!p.papers.length) return html`<section class="panel"><p class="empty">arXiv has no papers for this. Try fewer or broader words.</p></section>`;
  const top = Math.max(1, ...p.trend.map(t => t[1])), full = p.trend.slice(0, -1), a = full.slice(0, 3).reduce((s, x) => s + x[1], 0), b = full.slice(-3).reduce((s, x) => s + x[1], 0);
  return html`<div class="cols"><section class="panel"><header><h2>${p.total.toLocaleString("en-IN")} papers, latest first</h2></header>${p.papers.slice(0, 25).map(x => html`<div class="item"><div style="display:flex;justify-content:space-between;gap:14px"><b>${ext(x.link, x.title)}</b><button class="btn sm" data-do="save-link" data-kind="Paper" data-title="${x.title}" data-url="${x.link}" data-detail="${x.authors.slice(0, 3).join(", ")}, ${x.published}">Save</button></div><div class="soft small">${x.authors.slice(0, 4).join(", ")}${x.authors.length > 4 && " and others"}. ${day(x.published)} ${x.published.slice(0, 4)}</div><details class="small"><summary>Summary</summary>${x.summary}</details></div>`)}</section>
  <div class="stack">${p.trend.length > 0 && html`<section class="panel pad"><h2>Papers per quarter</h2><p class="soft small" style="margin-bottom:14px">${a ? `The last three full quarters had ${b} papers, against ${a} in the first three shown.` : `The last three full quarters had ${b} papers.`} The striped quarter is not over.</p><div class="columns">${p.trend.map(([q, n], i) => html`<div class="${i === p.trend.length - 1 ? "part" : ""}" title="${q}: ${n} papers">${n}<i style="height:${n / top * 110}px"></i>${q.slice(5)}<br>${q.slice(2, 4)}</div>`)}</div></section>`}
    <section class="panel pad"><h2>People who keep appearing</h2>${p.authors.length ? html`<ul class="log">${p.authors.map(([n, k]) => html`<li>${ext("https://scholar.google.com/scholar?q=" + encodeURIComponent(`author:"${n}"`), n)} <span class="soft">${k} of the last ${p.papers.length} papers</span></li>`)}</ul>` : html`<p class="soft">Nobody wrote more than one of these papers.</p>`}</section></div></div>`;
}
function repos() {
  const r = R.repos; if (!r) return html`<section class="panel"><p class="empty">Search a topic, or tick the box and type a company's GitHub name to see how well its code is kept.</p></section>`;
  if (!r.rows.length) return html`<section class="panel"><p class="empty">GitHub has no active repositories for this.</p></section>`;
  return html`<section class="panel scroll"><table><tr><th>Repository</th><th class="r">Stars</th><th class="r">Stars a month</th><th class="r">Days since last change</th><th>Licence</th><th>Watch for</th><th></th></tr>${r.rows.map(x => html`<tr><td><b>${ext(x.url, x.name)}</b><div class="soft small">${x.description}</div></td><td class="r">${x.stars.toLocaleString("en-IN")}</td><td class="r">${x.stars_per_month}</td><td class="r">${x.days_since_push}</td><td>${x.license}</td><td>${x.flags.join(", ")}</td><td><button class="btn sm" data-do="save-link" data-kind="Code" data-title="${x.name}" data-url="${x.url}" data-detail="${x.stars} stars">Save</button></td></tr>`)}</table></section><p class="soft small" style="margin-top:10px">Stars show attention, not quality or use.</p>`;
}

// ---------- Playbook ----------
export async function loadGuide() { R.guide = await api("playbook"); }
export function playbook() {
  const g = R.guide, all = g.path.flatMap(w => w.steps), done = all.filter(s => s.done).length, next = all.find(s => !s.done);
  return html`<div class="top"><div><h1>Playbook</h1><p>How we work, the same for everyone.</p></div></div>
  <section class="panel" style="margin-bottom:48px"><header><div><h2>Your first four weeks</h2><p class="soft">${done} of ${all.length} done. ${next ? `Next: ${next.title}.` : "You know the job now. Teach the next person."}</p></div></header><div class="weeks">${g.path.map(w => html`<div><h3>${w.week}</h3>${w.steps.map(s => html`<div class="step ${s.done ? "done" : ""}"><input type="checkbox" data-do="path-tick" data-key="${s.key}" ${s.done ? raw("checked") : ""} ${s.auto ? raw("disabled title='Ticks itself when the work is in the portal'") : ""} aria-label="${s.title}"><div><a href="#/${s.page}"><b>${s.title}</b></a><p class="soft">${s.how}</p></div></div>`)}</div>`)}</div></section>
  <div class="cols"><div><h2 style="margin-bottom:4px">How every company moves</h2><p class="soft" style="margin-bottom:14px">Each company page shows its next step. Moving on early needs a written reason. Expect to say no often: ${ext("https://corpgov.law.harvard.edu/2019/08/20/how-do-venture-capitalists-make-decisions", "in a survey of almost 900 investors")}, the average firm looked at 200 companies a year and invested in four.</p>
    <ol class="stages">${g.stages.map(s => html`<li><section class="panel"><header><div><h2>${s.stage}</h2><p class="soft">${s.goal}</p></div></header>${s.steps.map(x => html`<details class="item"><summary><b>${x.title}</b></summary><p>${x.why} ${x.how}</p>${x.own && html`<button class="link small" data-do="step-drop" data-key="${x.key}">Remove this step</button>`}</details>`)}<div class="item"><b>Move on when:</b> ${s.ends} <button class="link" data-do="step-add" data-stage="${s.stage}">Add a step</button></div></section></li>`)}</ol></div>
  <div class="stack"><section class="panel"><header><h2>The rhythm</h2></header>${g.rhythm.map(([w, t]) => html`<div class="item"><b>${w}</b><p>${t}</p></div>`)}</section>
    <section class="panel"><header><h2>Words you will hear</h2></header>${g.words.map(([w, t]) => html`<div class="item"><b>${w}</b><p>${t}</p></div>`)}</section></div></div>`;
}
on("path-tick", async el => { await api("playbook/tick", { key: el.dataset.key, done: el.checked }); await reload(); });
on("step-add", el => dialog({ title: `Add a step to ${el.dataset.stage}`, save: "Add step", body: html`<p class="soft">Everyone will see it on every company.</p>${field("What to do", "title", "")}`, onSave: async f => { await api("playbook/add", { stage: el.dataset.stage, title: f.title }); await reload(); } }));
on("step-drop", async el => { await api("playbook/drop", { key: el.dataset.key }); await reload(); });

export function portfolioPage() {
  const P = S.data.portfolio;
  return html`<div class="top"><div><h1>Portfolio</h1><p>Runway is cash divided by last month's net burn.</p></div></div><section class="panel">${P.length ? html`<div class="scroll"><table><tr><th>Company</th><th class="r">Invested</th><th class="r">We own</th><th>Latest month</th><th class="r">Revenue</th><th class="r">Net burn</th><th class="r">Cash</th><th class="r">Runway</th><th>Alerts</th></tr>${P.map(c => { const m = c.metrics.at(-1) || {}, u = c.currency || "INR"; return html`<tr><td><a href="#/company/${c.id}/portfolio"><b>${c.name}</b></a><div class="soft small">${c.sector}</div></td><td class="r nowrap">${money(c.invested_amount, u)}</td><td class="r">${c.ownership && c.ownership + "%"}</td><td class="nowrap">${m.month && monthName(m.month)}</td><td class="r nowrap">${money(m.revenue, u)}</td><td class="r nowrap">${money(m.burn, u)}</td><td class="r nowrap">${money(m.cash, u)}</td><td class="r nowrap">${c.runway != null && c.runway + " months"}</td><td>${c.alerts.map(a => html`<div><span class="tag warn">${a}</span></div>`)}</td></tr>`; })}</table></div>` : html`<p class="empty">Companies appear here when you move them to Invested in the pipeline.</p>`}</section>`;
}

export function settings() {
  const s = S.data.settings, L = S.data.lists, f = S.data.last_refresh?.feeds || [];
  return html`<div class="top"><div><h1>Settings</h1></div></div><div class="cols"><section class="panel pad"><form id="settings" class="stack"><div class="grid2">${field("Firm name", "firm", s.firm, { hint: "Printed on memos and briefs" })}${field("Your name", "analyst", s.analyst)}</div>
    <p class="soft">What you look for is set beside the list in <a href="#/sourcing">Startups</a>.</p><div class="grid2">${field("Rupees per US dollar", "inr_per_usd", s.inr_per_usd, { hint: "Used to compare round sizes" })}</div>
    <div><h2>Automatic updates</h2><p class="soft">While the portal is open it reads the news by itself. After days away, it catches up when you open it.</p></div><label style="max-width:320px"><span>Read the news</span><select name="auto_hours">${[[3, "Every 3 hours"], [6, "Every 6 hours"], [12, "Twice a day"], [24, "Once a day"], [0, "Only when I press the button"]].map(([v, t]) => html`<option value="${v}" ${s.auto_hours === v ? raw("selected") : ""}>${t}</option>`)}</select></label>
    <div><h2>Automatic reports</h2></div><fieldset><div class="checks"><label><input type="checkbox" name="auto_research" ${s.auto_research ? raw("checked") : ""}>Research a company and write its report as soon as it is tracked</label></div></fieldset>
    ${field("Claude key, optional", "ai_key", s.ai_key, { type: "password", hint: "Lets Claude search the web and write the full report. Get one at platform.claude.com. It is paid: roughly half a dollar per company by our estimate." })}
    <fieldset><div class="checks"><label><input type="checkbox" name="ai_notes" ${s.ai_notes ? raw("checked") : ""}>Let Claude read our notes and founders' answers too. They are sent to Anthropic with the research</label></div></fieldset>
    <div><h2>Research sources</h2></div>${field("OpenAlex key, optional", "openalex_key", s.openalex_key, { hint: "Adds founders' research profiles. Free from openalex.org/settings/api. Stored only in this portal." })}
    <div><h2>News sources</h2></div><label style="max-width:420px"><span>News search</span><select name="news_source">${[["google", "Google News: widest, personal use only"], ["gdelt", "GDELT: allowed for business use"]].map(([v, t]) => html`<option value="${v}" ${s.news_source === v ? raw("selected") : ""}>${t}</option>`)}</select><div class="hint">Google's terms allow personal, non-commercial use. A firm should use GDELT, which covers about the last three months.</div></label>${field("News searches, one per line", "queries", s.queries.join("\n"), { area: true })}${field("News feeds, one address per line", "feeds", s.feeds.join("\n"), { area: true })}<div><button class="btn main" data-do="save-settings">Save settings</button></div></form></section>
  <div class="stack">${S.data.team ? teamPanel() : livePanel()}<section class="panel"><header><h2>Last fetch</h2></header>${f.length ? f.map(x => html`<div class="item"><b>${x.label}</b><div class="${x.error ? "err" : "soft"}">${x.error || plural(x.count, "item")}</div></div>`) : html`<p class="empty">News has not been fetched yet.</p>`}</section>
    <section class="panel pad"><h2>Where the data comes from</h2><dl class="facts" style="margin-top:10px"><dt>New rounds</dt><dd>News searches (Google News or the ${ext("https://www.gdeltproject.org/", "GDELT Project")}) and the feeds listed here. Only headlines and short summaries are read.</dd><dt>Company</dt><dd>Its own website, if the site allows tools to read it, and recent news that names it.</dd><dt>Founders</dt><dd>The company's team page, news, arXiv and, with a key, OpenAlex. Matches by name can be wrong, so you confirm them.</dd><dt>Investors</dt><dd>Rounds that name them in headlines, and Wikipedia.</dd><dt>Not covered</dt><dd>LinkedIn, company filings, court records and paid databases. Links open them for you.</dd></dl></section>
    <section class="panel pad"><h2>Backup</h2><p class="soft" style="margin:4px 0 12px">${S.data.team ? "The portal keeps a daily copy for two weeks on its own disk. Also save one elsewhere every week." : "Everything is stored on this computer, in the data folder, with a daily copy for two weeks. Also save one elsewhere."}</p><div class="actions"><a class="btn" href="/export/backup.json">Download backup</a><button class="btn" data-do="pick-backup">Restore backup</button><input type="file" id="backup" accept=".json" hidden data-do="restore"></div></section></div></div>`;
}
function livePanel() {
  return html`<section class="panel"><header><h2>Put this online</h2></header><p style="padding-top:10px">Then anyone you invite opens it from a web address, on any device.</p><ol class="steps">
    <li>Create a private repository on ${ext("https://github.com/new", "GitHub")}.</li><li>There, choose <b>uploading an existing file</b> and drag in everything from the vcbench folder except <b>data</b>.</li>
    <li>Paste its address here.<input id="repo" placeholder="https://github.com/you/vcbench" aria-label="GitHub address" style="margin-top:6px"></li>
    <li><button class="btn sm main" data-do="go-live">Open Render</button> Approve the plan. It is paid monthly.</li><li>In Render, open <b>Logs</b> and click the link containing <b>/join/</b>. That makes your account.</li></ol>
    <p class="soft small">Bring your work across: Download backup here, then Restore backup there.</p></section>`;
}
on("go-live", () => { const m = $("#repo").value.trim().match(/^https:\/\/github\.com\/[\w.-]+\/[\w.-]+/); if (!m) throw new Error("Paste the repository's address first, like https://github.com/you/vcbench"); window.open("https://render.com/deploy?repo=" + encodeURIComponent(m[0].replace(/\.git$/, "")), "_blank", "noopener"); });
on("copy-site", async () => { await navigator.clipboard.writeText(S.data.site); toast("Address copied"); });
function teamPanel() {
  const P = S.data.me.role === "Partner";
  return html`<section class="panel"><header><h2>Team</h2><button class="link small" data-do="copy-site">Copy web address</button>${P && html`<button class="btn sm main" data-do="invite">Invite</button>`}</header>${S.data.people.map(u => html`<div class="item" style="display:flex;justify-content:space-between;gap:10px"><div><b>${u.name}</b><div class="soft small">${u.email}</div></div>${P ? html`<div><select data-do="set-role" data-id="${u.id}" aria-label="Role of ${u.name}">${options(S.data.lists.roles, u.role)}</select><div class="small" style="margin-top:4px"><button class="link small" data-do="reset-pw" data-id="${u.id}" data-name="${u.name}">Reset password</button> <button class="link small" data-do="remove-user" data-id="${u.id}" data-name="${u.name}">Remove</button></div></div>` : html`<span>${u.role}</span>`}</div>`)}</section>`;
}
on("invite", () => dialog({ title: "Invite a teammate", save: "Make link", body: html`${field("Role", "role", "Analyst", { options: S.data.lists.roles })}<p class="soft">Partners vote and manage the portal. Associates and analysts do everything else. Viewers can read all companies but change nothing. For founders, experts and vendors, use a private link on the company page instead.</p>`,
  onSave: async f => { const r = await api("team/invite", f); setTimeout(() => linkDialog("Invite ready", "Send this to one person. It works once, for 7 days.", r.link), 50); } }));
on("reset-pw", async el => { const r = await api("team/reset", { id: el.dataset.id }); linkDialog("Reset link ready", `Send this to ${el.dataset.name}. It works once, for 7 days.`, r.link); });
on("set-role", async el => { try { await api("team/change", { id: el.dataset.id, role: el.value }); toast("Role changed"); } finally { await reload(); } });
on("remove-user", el => dialog({ title: `Remove ${el.dataset.name}?`, danger: true, save: "Remove", body: html`<p>They are signed out at once. Their notes and votes stay.</p>`, onSave: async () => { await api("team/change", { id: el.dataset.id, active: false }); await reload(); } }));
on("save-settings", async () => { const f = formData($("#settings")); f.queries = f.queries.split("\n"); f.feeds = f.feeds.split("\n"); f.auto_hours = Number(f.auto_hours); await api("settings", f); await reload(); toast("Settings saved"); });
on("pick-backup", () => $("#backup").click());
on("restore", async el => {
  const file = el.files[0]; if (!file) return; let b; try { b = JSON.parse(await file.text()); } catch { throw new Error("That file is not a backup"); } finally { el.value = ""; }
  dialog({ title: "Replace everything with this backup?", danger: true, save: "Restore backup", body: html`<p>${file.name} replaces all companies, notes and deals now in the portal.</p>`, onSave: async () => { await api("restore", b); await reload(); toast("Backup restored"); } });
});
