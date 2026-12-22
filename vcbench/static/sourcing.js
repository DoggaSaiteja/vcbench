// Today, Sourcing, Pipeline
import { S, html, on, api, job, toast, dialog, field, options, checklist, day, ago, ext, plural, raw, $, team, money, readMoney } from "./lib.js";
import { reload, render, go } from "./app.js";

const F = { q: "", level: "", only: "", period: "30", sort: "fit", tab: "deals", open: null, limit: 50, pick: false };
let busy = "";

const investors = d => d.leads.length ? `Led by ${d.leads.join(", ")}` : d.investors.length ? `From ${d.investors.join(", ")}` : "Investors not reported";
const round = d => [d.amount_text, d.stage].filter(Boolean).join(", ") || "Amount not reported";
const cap = t => t && t[0].toUpperCase() + t.slice(1);
const chosen = w => w.sectors.length || w.stages.length || w.min || w.max || w.place;
const SAYS = { yes: "matches", no: "does not match", unknown: "unknown" };

function dealRow(d) {
  const open = F.open === d.id;
  return html`<div class="deal"><div><button class="who" data-do="open-deal" data-id="${d.id}" aria-expanded="${open}">${d.company}</button> ${d.new && html`<span class="tag new">new</span>`}
      <div>${round(d)}${d.talks && html` <span class="soft">(in talks)</span>`}</div></div>
    <div class="inv"><div>${d.sectors.join(", ")}${d.abroad && html` <span class="soft">(outside India)</span>`}</div><div class="soft small">${investors(d)}</div></div>
    <div class="when">${day(d.published)}</div><div class="fit ${d.fit.level}">${cap(d.fit.level)}</div>
    <div class="actions">${d.company_id ? html`<a class="btn sm" href="#/company/${d.company_id}">Open</a>` : html`<button class="btn sm" data-do="track" data-id="${d.id}">Track</button>`}</div>
    ${open && html`<div class="more"><div><h3>${plural(d.articles.length, "article")}</h3><ul>${d.articles.map(a => html`<li>${ext(a.link, a.title)} <span class="soft">${a.source}</span></li>`)}</ul></div>
      <div>${d.fit.why.length > 0 && html`<h3>Against your choices</h3><ul>${d.fit.why.map(w => html`<li>${w.text}: ${SAYS[w.match]}</li>`)}</ul>`}
      <div class="actions" style="margin-top:10px"><button class="btn sm" data-do="fix-deal" data-id="${d.id}">Correct</button><button class="btn sm" data-do="hide-deal" data-id="${d.id}" data-hidden="${d.hidden ? "" : "1"}">${d.hidden ? "Show again" : "Hide"}</button></div></div></div>`}
  </div>`;
}

export const refreshButton = () => html`<button class="btn main" data-do="refresh" ${busy ? raw("disabled") : ""}>${busy || "Get latest"}</button>`;
on("refresh", async () => {
  await api("refresh", {});
  busy = "Starting"; render();
  try {
    const r = await job("refresh", m => { busy = m; document.querySelectorAll('[data-do="refresh"]').forEach(b => (b.textContent = m)); });
    const bad = r.feeds.filter(f => f.error).length;
    if (bad === r.feeds.length) toast("No feed could be read. Check your internet connection. Details are in Settings.", true);
    else toast(`${plural(r.added, "new article")} read${bad ? `. ${plural(bad, "feed")} failed, see Settings` : ""}`);
  } finally { busy = ""; await reload(); }
});
on("track", async el => { const r = await api("deal/track", { id: el.dataset.id }); await reload(); toast(S.data.settings.auto_research && !S.data.demo ? "Tracked. The report is being written, and will be ready in a few minutes." : "Added to your pipeline"); return r; });
on("open-deal", el => { F.open = F.open === el.dataset.id ? null : el.dataset.id; if (!location.hash.startsWith("#/sourcing")) { F.q = F.level = F.only = F.period = ""; F.tab = "deals"; go("sourcing"); } else render(); });
on("hide-deal", async el => { await api("deal/hide", { id: el.dataset.id, hidden: !!el.dataset.hidden }); await reload(); });
on("fix-deal", el => {
  const L = S.data.lists, d = S.data.deals.find(x => x.id === el.dataset.id), s = S.data.skipped.find(x => x.id === el.dataset.id);
  const v = d || { company: "", amount_text: "", stage: "", sectors: [], leads: [] };
  dialog({ title: d ? `Correct ${d.company}` : "Add this as a deal", body: html`<p class="soft">${d ? "Your corrections stay, even after the next fetch." : s.title}</p><div class="grid2">
    ${field("Company", "company", v.company)}${field("Amount", "amount", v.amount_text, { ph: "₹20 Cr or $5M" })}${field("Stage", "stage", v.stage, { options: L.stages, blank: "Not reported" })}
    ${field("Lead investors", "leads", v.leads.join(", "), { hint: "Separate with commas" })}${checklist("Sectors", "sectors", L.sectors, v.sectors)}</div>`,
    onSave: async f => { await api("deal/fix", { ...f, id: el.dataset.id }); await reload(); toast("Saved"); } });
});
on("filter", el => { F[el.name] = el.value; F.limit = 50; render(); });
on("level", el => { F.level = el.dataset.level; F.limit = 50; render(); });
on("more-deals", () => { F.limit += 50; render(); });
on("deal-tab", el => { F.tab = el.dataset.tab; render(); });
document.addEventListener("input", ev => { if (ev.target.id === "dealq") { F.q = ev.target.value; const p = ev.target.selectionStart; render(); const q = $("#dealq"); q.focus(); q.setSelectionRange(p, p); } });

const before = n => new Date(new Date(S.data.today) - n * 864e5).toISOString().slice(0, 10);
// ---------- What this person is looking for ----------
const STOPS = [null, 1e5, 2.5e5, 5e5, 1e6, 2e6, 3e6, 5e6, 1e7, 2e7, 3e7, 5e7, 1e8, 2.5e8, 5e8, null], END = STOPS.length - 1;
const stop = (v, end) => !v ? (end ? END : 0) : STOPS.reduce((best, x, i) => x && Math.abs(Math.log(x / v)) < Math.abs(Math.log((STOPS[best] || 1) / v)) ? i : best, 1);
const rupees = v => money(v * S.data.settings.inr_per_usd, "INR").replace(/\.\d+/, "");
const sizeText = (min, max) => !min && !max ? "Any size" : `${!min ? "Up to " : ""}${min ? money(min, "USD") : ""}${min && max ? " to " : ""}${max ? money(max, "USD") : ""}${min && !max ? " and above" : ""}`;
const sizeRupees = (min, max) => !min && !max ? "" : `About ${[min, max].filter(Boolean).map(rupees).join(" to ")}`;
const wide = () => matchMedia("(min-width:901px)").matches;
async function choose(change) {
  const id = document.activeElement?.id; S.data.want = { ...S.data.want, ...change };
  await api("want", S.data.want); await reload(); if (id) document.getElementById(id)?.focus();
}
on("want-list", el => { const k = el.name, now = new Set(S.data.want[k]); el.checked ? now.add(el.value) : now.delete(el.value); return choose({ [k]: [...now] }); });
on("want-place", el => choose({ place: el.value }));
on("want-clear", () => { F.level = ""; return choose({ sectors: [], stages: [], min: null, max: null, place: "" }); });
on("want-exact", el => { const t = el.value.trim(), rupee = /₹|rs|inr|cr|lakh|\bl\b/i.test(t), v = t ? readMoney(t) : null; return choose({ [el.name]: v ? (rupee ? v / S.data.settings.inr_per_usd : v) : null }); });
const ends = () => { const a = Number($("#lo").value), b = Number($("#hi").value); return [Math.min(a, b), Math.max(a, b)]; };
document.addEventListener("input", ev => {          // while dragging, only the words move. The list follows on release.
  if (ev.target.id !== "lo" && ev.target.id !== "hi") return;
  const [a, b] = ends(); $("#sizetext").textContent = sizeText(STOPS[a], STOPS[b]); $("#sizerupees").textContent = sizeRupees(STOPS[a], STOPS[b]);
  $(".range i").style.cssText = `left:${a / END * 100}%;right:${100 - b / END * 100}%`;
});
on("want-size", () => { const [a, b] = ends(); return choose({ min: a === 0 ? null : a === END ? STOPS[END - 1] : STOPS[a], max: b === END ? null : b === 0 ? STOPS[1] : STOPS[b] }); });
document.addEventListener("toggle", ev => { if (ev.target.classList?.contains("pick") && !wide()) F.pick = ev.target.open; }, true);

function picker(pool) {
  const w = S.data.want, L = S.data.lists, lo = stop(w.min, false), hi = stop(w.max, true);
  const opts = (k, list, count) => list.map(x => html`<label class="opt"><input type="checkbox" id="w-${x.replace(/\W/g, "")}" name="${k}" value="${x}" data-do="want-list" ${w[k].includes(x) ? raw("checked") : ""}><span>${x}</span><small>${count(x) || ""}</small></label>`);
  return html`<details class="pick" ${wide() || F.pick ? raw("open") : ""}><summary>What are you looking for?${chosen(w) ? " (chosen)" : ""}</summary>
    <fieldset><legend>Round size</legend><div id="sizetext">${sizeText(w.min, w.max)}</div><div class="range"><i style="left:${lo / END * 100}%;right:${100 - hi / END * 100}%"></i>
      <input type="range" id="lo" min="0" max="${END}" value="${lo}" data-do="want-size" aria-label="Smallest round" aria-valuetext="${w.min ? money(w.min, "USD") : "Any"}"><input type="range" id="hi" min="0" max="${END}" value="${hi}" data-do="want-size" aria-label="Largest round" aria-valuetext="${w.max ? money(w.max, "USD") : "Any"}"></div>
      <div class="soft small" id="sizerupees">${sizeRupees(w.min, w.max)}</div>
      <div class="exact"><label>From<input name="min" id="w-min" data-do="want-exact" value="${w.min ? money(w.min, "USD") : ""}" placeholder="Any"></label><label>To<input name="max" id="w-max" data-do="want-exact" value="${w.max ? money(w.max, "USD") : ""}" placeholder="$5M or ₹40 Cr"></label></div></fieldset>
    <fieldset><legend>Stage</legend>${opts("stages", L.stages, x => pool.filter(d => d.stage === x).length)}</fieldset>
    <fieldset><legend>Sector</legend>${opts("sectors", L.sectors, x => pool.filter(d => d.sectors.includes(x)).length)}</fieldset>
    <fieldset><legend>Where</legend>${[["", "Anywhere"], ["india", "India"], ["abroad", "Outside India"]].map(([v, t]) => html`<label class="opt"><input type="radio" id="w-p${v}" name="place" value="${v}" data-do="want-place" ${w.place === v ? raw("checked") : ""}><span>${t}</span></label>`)}</fieldset>
    ${chosen(w) && html`<button class="link" data-do="want-clear">Clear all choices</button>`}</details>`;
}

export function sourcing() {
  const { deals, skipped, want } = S.data, q = F.q.toLowerCase(), rated = chosen(want), since = F.period ? before(Number(F.period)) : "";
  const pool = deals.filter(d => d.hidden === (F.only === "hidden") && d.latest >= since && (F.only !== "new" || d.new) && (F.only !== "untracked" || !d.company_id)
    && (!q || [d.company, ...d.sectors, ...d.leads, ...d.investors, ...d.articles.map(a => a.title)].join(" ").toLowerCase().includes(q)));
  let rows = pool.filter(d => !F.level || !rated || d.fit.level === F.level);
  if (F.sort === "date" || !rated && F.sort === "fit") rows = [...rows].sort((a, b) => b.published.localeCompare(a.published));
  if (F.sort === "size") rows = [...rows].sort((a, b) => (b.usd || 0) - (a.usd || 0));
  const pickOne = (name, list) => html`<select name="${name}" data-do="filter" aria-label="${cap(name)}">${list.map(([v, t]) => html`<option value="${v}" ${F[name] === v ? raw("selected") : ""}>${t}</option>`)}</select>`;
  const top = html`<div class="top"><div><h1>Startups</h1><p>${rated ? "Everything found, rated against what you chose." : "Every funding round found in the news. Choose what you are looking for and each one gets a rating."}</p></div>
    <div class="actions">${deals.length > 0 && html`<a class="btn" href="/export/deals.csv">Excel</a>`}${refreshButton()}</div></div>`;
  if (F.tab === "skipped") return html`${top}<section class="panel"><header><h2>Headlines left out</h2><button class="link" data-do="deal-tab" data-tab="deals">Back to startups</button></header>${skipped.map(s => html`<div class="item" style="display:flex;gap:16px;justify-content:space-between"><div>${ext(s.link, s.title)}<div class="soft small">${day(s.published)}, ${s.skip}</div></div><button class="btn sm nowrap" data-do="fix-deal" data-id="${s.id}">Add</button></div>`)}</section>`;
  return html`${top}<div class="find">${picker(pool)}<div>
    <div class="bar">${[["", "All"], ...(rated ? [["strong", "Strong"], ["medium", "Medium"], ["weak", "Weak"]] : [])].map(([k, t]) => html`<button class="link" data-do="level" data-level="${k}" aria-pressed="${F.level === k || (!rated && !k)}">${t} ${k ? pool.filter(d => d.fit.level === k).length : pool.length}</button>`)}
      <div class="tools"><input type="search" id="dealq" placeholder="Search" aria-label="Search startups" value="${F.q}">${pickOne("period", [["7", "7 days"], ["30", "30 days"], ["90", "90 days"], ["", "Any time"]])}${pickOne("only", [["", "All"], ["new", "New"], ["untracked", "Not tracked"], ["hidden", "Hidden"]])}${pickOne("sort", [...(rated ? [["fit", "Best match"]] : []), ["date", "Latest"], ["size", "Largest"]])}</div></div>
    ${rows.length ? rows.slice(0, F.limit).map(dealRow) : html`<p class="empty">${deals.length ? "Nothing here. Try a longer period or fewer choices." : "Nothing yet. Press Get latest. It takes a minute or two."}</p>`}
    ${rows.length > F.limit && html`<p style="padding:16px 0"><button class="btn" data-do="more-deals">Show ${Math.min(50, rows.length - F.limit)} more</button></p>`}
    <p class="soft small" style="margin-top:18px">${rated && "Strong: everything you chose matches. Weak: most of it does not. A rating is about your choices, not about how good a startup is. "}Read from headlines, so check the article.${S.data.settings.news_source === "gdelt" && html` News search by the ${ext("https://www.gdeltproject.org/", "GDELT Project")}.`} ${skipped.length > 0 && html`<button class="link small" data-do="deal-tab" data-tab="skipped">${plural(skipped.length, "headline")} left out</button>`}</p></div></div>`;
}

// ---------- Today ----------
export const taskRow = (t, showCo = true) => html`<div class="task"><input type="checkbox" data-do="task-done" data-id="${t.id}" aria-label="Done: ${t.title}" ${t.done ? raw("checked") : ""}><div>${t.title}
  <div class="small soft">${showCo && t.company && html`<a href="#/company/${t.company_id}">${t.company}</a>`} ${t.who} ${t.due && html`<span class="${!t.done && t.due < S.data.today ? "late" : ""}">${t.due < S.data.today ? "Was due" : "Due"} ${day(t.due)}</span>`}</div></div></div>`;
on("task-done", async el => { await api("task/done", { id: el.dataset.id, done: el.checked }); await reload(); });
on("add-task", el => dialog({ title: "Add a task", save: "Add task", body: html`${field("What needs doing", "title", "")}${field("Due", "due", "", { type: "date" })}${S.data.team && field("Who", "who", S.data.me.name, { list: team() })}`,
  onSave: async f => { await api("task", { ...f, company_id: Number(el.dataset.company) || null }); await reload(); toast("Task added"); } }));

const quiet = c => Math.floor((new Date(S.data.today) - new Date(c.updated.slice(0, 10))) / 864e5);
on("reopen", async el => { await api(`company/${el.dataset.id}/move`, { to: "Screening", reason: "Worth a second look" }); await reload(); go("company/" + el.dataset.id); });
on("still-pass", async el => { await api(`company/${el.dataset.id}/lookedagain`, {}); await reload(); toast("Noted. You will hear if they make funding news again."); });
export function today() {
  const D = S.data, myWork = D.companies.filter(c => !["Invested", "Passed"].includes(c.pipeline) && c.owner === D.me?.name), live = D.companies.filter(c => !["Invested", "Passed"].includes(c.pipeline)), seen = D.deals.filter(d => !d.hidden);
  const month = before(30), recent = seen.filter(d => d.published >= month);
  const rated = chosen(D.want), fresh = recent.filter(d => !d.company_id), next = (rated ? fresh.filter(d => d.fit.level === "strong" || d.fit.level === "medium") : [...fresh].sort((a, b) => b.published.localeCompare(a.published))).slice(0, 8);
  const bySector = D.lists.sectors.map(s => [s, recent.filter(d => d.sectors[0] === s).length]).filter(x => x[1]).sort((a, b) => b[1] - a[1]), top = bySector[0]?.[1] || 1;
  const alerts = D.portfolio.flatMap(c => c.alerts.map(a => [c, a]));
  return html`<div class="top"><div><h1>${new Date(D.today + "T00:00").toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" })}</h1><p>${D.last_refresh ? `News updated ${ago(D.last_refresh.at)}.` : "No news read yet."}</p></div>
    <div class="actions"><a class="btn" href="/print/brief" target="_blank" rel="noopener">Meeting brief</a>${refreshButton()}</div></div>
  <div class="cols"><div class="stack">${D.vote_on.length > 0 && html`<section class="panel"><header><h2>Waiting for your vote</h2></header>${D.vote_on.map(id => D.companies.find(c => c.id === id)).map(c => html`<div class="item" style="display:flex;justify-content:space-between;gap:14px"><div><a href="#/company/${c.id}"><b>${c.name}</b></a><div class="soft">${c.one_liner}</div></div><div class="actions"><a class="btn sm" href="/print/memo/${c.id}" target="_blank" rel="noopener">Read report</a><a class="btn sm main" href="#/company/${c.id}/decision">Vote</a></div></div>`)}</section>`}
    ${D.second_look.length > 0 && html`<section class="panel"><header><div><h2>Worth a second look</h2><p class="soft">You passed on these. They have been in funding news since.</p></div></header>${D.second_look.map(x => html`<div class="item"><a href="#/company/${x.company_id}"><b>${x.company}</b></a><div>${ext(x.link, x.headline)} <span class="soft small">${day(x.published)}</span></div><p>You passed ${x.passed_at && day(x.passed_at)} because: <b>${x.reason || "no reason recorded"}</b>. Is that still true?</p><div class="actions" style="margin-top:8px"><button class="btn sm" data-do="reopen" data-id="${x.company_id}">Look again</button><button class="btn sm" data-do="still-pass" data-id="${x.company_id}">Still true</button></div></div>`)}</section>`}
    <section class="panel"><header><h2>${rated ? "Best matches this month" : "Latest startups"}</h2><a href="#/sourcing">${rated ? "All startups" : "Choose what you look for"}</a></header>${next.length ? next.map(dealRow) : html`<div class="empty">${seen.length ? "Nothing untracked matches your choices this month." : "Press Get latest to read the news."}</div>`}</section>
    ${live.length > 0 && html`<section class="panel"><header><h2>${D.team && myWork.length ? "Your companies" : "Pipeline"}</h2><a href="#/pipeline">Open board</a></header><div class="scroll"><table><tr><th>Company</th><th>Stage</th><th>Next step</th><th>Concerns</th></tr>${[...(D.team && myWork.length ? myWork : live)].sort((a, b) => D.lists.pipeline.indexOf(b.pipeline) - D.lists.pipeline.indexOf(a.pipeline)).slice(0, 8).map(c => html`<tr><td><a href="#/company/${c.id}">${c.name}</a></td><td>${c.pipeline}</td><td>${c.next}${quiet(c) > 13 && html`<div class="small" style="color:var(--red)">Nothing has changed for ${quiet(c)} days</div>`}</td><td>${c.concerns ? html`<span class="tag warn">${c.concerns}</span>` : "None"}</td></tr>`)}</table></div></section>`}</div>
  <div class="stack"><section class="panel"><header><h2>To do</h2><button class="btn sm" data-do="add-task">Add task</button></header>${D.tasks.length ? D.tasks.slice(0, 8).map(t => taskRow(t)) : html`<div class="empty">Nothing to do.</div>`}</section>
    ${D.coverage.length > 0 && html`<section class="panel"><header><h2>News about your companies</h2></header>${D.coverage.map(m => html`<div class="item"><a href="#/company/${m.company_id}">${m.company}</a><div>${ext(m.link, m.headline)} <span class="soft small">${day(m.published)}</span></div></div>`)}</section>`}
    ${alerts.length > 0 && html`<section class="panel"><header><h2>Portfolio alerts</h2><a href="#/portfolio">Portfolio</a></header>${alerts.map(([c, a]) => html`<div class="item"><a href="#/company/${c.id}/portfolio">${c.name}</a><div>${a}</div></div>`)}</section>`}
    ${bySector.length > 0 && html`<section class="panel pad"><h2>By sector, last 30 days</h2><div class="bars">${bySector.map(([s, n]) => html`<span>${s}</span><i style="width:${Math.round(n / top * 100)}%" title="${s}: ${n}"></i><b>${n}</b>`)}</div><p class="soft small" style="margin-top:12px">Startups found in the news.</p></section>`}</div></div>`;
}

// ---------- Pipeline ----------
async function move(id, to) {
  const c = S.data.companies.find(x => x.id === id); if (!c || c.pipeline === to) return;
  if (to === "Passed") return dialog({ title: `Pass on ${c.name}`, save: "Pass", body: html`${field("Why are you passing?", "reason", "", { area: true, hint: "Optional. You will want it when they raise again." })}`,
    onSave: async f => { await api(`company/${id}/move`, { to, reason: f.reason }); await reload(); } });
  await api(`company/${id}/move`, { to }); await reload(); toast(`${c.name} moved to ${to}`);
}
on("move", async el => { const to = el.value; el.value = S.data.companies.find(x => x.id === Number(el.dataset.id)).pipeline; await move(Number(el.dataset.id), to); });
on("add-company", () => dialog({ title: "Add a company", save: "Add company", body: html`<div class="grid2">${field("Company", "name", "")}${field("Website", "url", "", { ph: "https://" })}${field("Sector", "sector", "", { options: S.data.lists.sectors, blank: "Choose" })}${field("Owner", "owner", S.data.me?.name || S.data.settings.analyst, { list: team() })}${field("In one line", "one_liner", "", { full: true })}</div>`,
  onSave: async f => { const r = await api("company", f); await reload(); go("company/" + r.company_id); } }));
document.addEventListener("dragstart", e => { const c = e.target.closest?.(".card"); if (c) e.dataTransfer.setData("text/plain", c.dataset.id); });
document.addEventListener("dragover", e => { const l = e.target.closest?.(".lane"); document.querySelectorAll(".lane.over").forEach(x => x !== l && x.classList.remove("over")); if (l) { e.preventDefault(); l.classList.add("over"); } });
document.addEventListener("drop", e => { const l = e.target.closest?.(".lane"); if (l) { e.preventDefault(); l.classList.remove("over"); move(Number(e.dataTransfer.getData("text/plain")), l.dataset.stage).catch(x => toast(x.message, true)); } });

export function pipeline() {
  const { companies: C, lists: L } = S.data;
  return html`<div class="top"><div><h1>Pipeline</h1><p>Drag a name to move it.</p></div><div class="actions">${C.length > 0 && html`<a class="btn" href="/export/pipeline.csv">Excel</a>`}<button class="btn main" data-do="add-company">Add company</button></div></div>
  ${!C.length && html`<p class="banner">No companies yet. Track one from <a href="#/sourcing">Startups</a>, or add a company yourself.</p>`}
  <div class="board">${L.pipeline.map(s => { const cs = C.filter(c => c.pipeline === s); return html`<section class="lane" data-stage="${s}"><h2><span>${s}</span><span class="soft">${cs.length}</span></h2>${cs.map(c => html`<div class="card" draggable="true" data-id="${c.id}"><a href="#/company/${c.id}" draggable="false">${c.name}</a><div class="soft small">${[c.sector, [c.raising, c.round].filter(Boolean).join(" ")].filter(Boolean).join(", ")}</div>
    ${c.owner && html`<div class="small">${c.owner}</div>`}${c.concerns > 0 && html`<span class="tag warn">${plural(c.concerns, "concern")}</span>`}${s === "Passed" ? html`<div class="small soft">${c.pass_reason}</div>` : html`<div class="meter" title="${c.checks_done} of ${c.checks_total} checks verified"><i style="width:${c.checks_total ? c.checks_done / c.checks_total * 100 : 0}%"></i></div>`}
    <select data-do="move" data-id="${c.id}" aria-label="Move ${c.name}">${options(L.pipeline, s)}</select></div>`)}</section>`; })}</div>`;
}
