// One company: overview, evidence, market, notes, memo, portfolio
import { S, html, on, api, job, toast, dialog, field, options, editor, day, monthName, money, readMoney, ago, ext, plural, raw, formData, $, put, linkDialog, team, checklist } from "./lib.js";
import { reload, render, go } from "./app.js";
import { taskRow } from "./sourcing.js";

let C = null, working = "", M = null, result = null;
export async function load(id) { const fresh = !C || C.id !== id; C = await api("company/" + id); if (fresh) { M = null; working = ""; editing = null; } if (C.working && !working) follow(id); result = C.market_result || null; }
const post = (what, body = {}) => api(`company/${C.id}/${what}`, body);
const TABS = [["", "Report"], ["people", "Founders and investors"], ["evidence", "Evidence"], ["market", "Market"], ["notes", "Notes"], ["decision", "Decision"], ["steps", "Steps"], ["details", "Details"], ["portfolio", "Portfolio"]];

export function company(tab = "") {
  const L = S.data.lists;
  return html`<div class="top"><div><h1>${C.name}</h1><p>${C.one_liner || (working ? "" : "No description yet.")}</p></div>
    <div class="actions"><select data-do="move" data-id="${C.id}" aria-label="Pipeline stage" style="width:auto">${options(L.pipeline, C.pipeline)}</select><button class="btn" data-do="edit-company">Edit details</button><a class="btn" href="/print/prep/${C.id}" target="_blank" rel="noopener">Prep sheet</a>${!S.data.demo && html`<a class="btn" href="#/${S.data.team ? `company/${C.id}/details` : "settings"}">Share</a>`}<a class="btn main" href="/print/memo/${C.id}" target="_blank" rel="noopener">Open report</a></div></div>
  ${nextStep()}<nav class="tabs" aria-label="Company">${TABS.filter(([k]) => k !== "portfolio" || C.pipeline === "Invested").map(([k, t]) => html`<a href="#/company/${C.id}${k && "/" + k}" ${k === (tab === "report" ? "" : tab) ? raw('aria-current="page"') : ""}>${t}</a>`)}</nav>
  ${({ "": report, report, details: overview, steps, people, evidence, market, notes, decision, portfolio }[tab] || report)()}`;
}

// ---------- Playbook: the same steps for every company ----------
const stepLink = s => s.key === "research" ? researchButton() : s.tab === "details" ? html`<button class="btn sm" data-do="edit-company">Edit details</button>` : html`<a class="btn sm" href="#/company/${C.id}/${s.tab}">${{ people: "Founders and investors", report: "Report", evidence: "Evidence", market: "Market", notes: "Notes", decision: "Decision", portfolio: "Portfolio" }[s.tab]}</a>`;
function nextStep() {
  const p = C.playbook, n = p.next; if (C.pipeline === "Passed") return "";
  if (working) return html`<section class="next"><div class="nextbody"><div><h2>Working on the report</h2><p data-working>${working}</p><p>You can leave this page. It carries on by itself.</p></div></div></section>`;
  return html`<section class="next"><ol class="track">${p.stages.map(s => html`<li class="${s.state}" ${s.state === "now" ? raw('aria-current="step"') : ""}><span>${s.stage}</span><small>${s.steps.filter(x => x.done).length} of ${s.steps.length}</small></li>`)}</ol>
    <div class="nextbody">${n ? html`<div><h2>Next: ${n.title}</h2><p>${n.why} ${n.how}</p></div><div class="actions">${n.auto ? stepLink(n) : html`${n.tab && stepLink(n)} <button class="btn sm main" data-do="tick" data-key="${n.key}" data-done="1">Mark as done</button>`}<a class="btn sm" href="#/company/${C.id}/steps">All steps</a></div>`
    : p.ready_for ? html`<div><h2>Every step so far is done</h2><p>${p.stages.find(s => s.state === "now").ends} If that is true, move on. If not, pass.</p></div><div class="actions"><button class="btn main" data-do="advance" data-to="${p.ready_for}">Move to ${p.ready_for}</button></div>` : html`<div><h2>Every step is done</h2><p>Keep the monthly numbers coming.</p></div>`}</div></section>`;
}
on("tick", async el => { await post("tick", { key: el.dataset.key, done: el.type === "checkbox" ? el.checked : true }); await reload(); });
on("advance", async el => { await post("move", { to: el.dataset.to }); await reload(); toast(`Moved to ${el.dataset.to}`); });
function steps() {
  return html`<div class="stack">${C.playbook.stages.map(s => html`<section class="panel"><header><div><h2>${s.stage}</h2><p class="soft">${s.goal}</p></div>${s.state === "now" && html`<span class="tag new">Now</span>`}</header>${s.steps.map(x => html`<div class="step ${x.done ? "done" : ""}"><input type="checkbox" ${x.done ? raw("checked") : ""} ${x.auto ? raw("disabled") : ""} data-do="tick" data-key="${x.key}" aria-label="${x.title}"><div><b>${x.title}</b><p class="soft">${x.why} ${x.how}</p>${x.auto && !x.done && html`<p class="small soft">Ticks itself when the work is in the portal.</p>`}</div>${!x.done && s.state !== "later" && x.tab !== undefined && stepLink(x)}</div>`)}<div class="item"><b>Ready to move on when:</b> ${s.ends}</div></section>`)}</div>`;
}

// ---------- Founders, rounds, investors ----------
const listOf = xs => xs.map(([n, k]) => `${n} (${k})`).join(", ");
export const investorCard = v => html`<div class="item"><h3 style="font-size:17px">${v.name}</h3>${v.about && html`<p>${v.about.text} ${ext(v.about.link, "Wikipedia")}</p>`}
  ${v.deals.length ? html`<dl class="facts" style="margin:8px 0"><dt>Backs</dt><dd>${listOf(v.sectors) || "Not clear"}</dd><dt>Stages</dt><dd>${listOf(v.stages) || "Not reported"}</dd>${v.partners.length > 0 && html`<dt>Invests with</dt><dd>${listOf(v.partners)}</dd>`}</dl>
  <details><summary>${plural(v.deals.length, "round")} found in the news</summary><div class="scroll"><table><tr><th>Company</th><th>Date</th><th>Round</th><th>Role</th></tr>${v.deals.map(d => html`<tr><td>${ext(d.link, d.company)}</td><td class="nowrap">${day(d.published)} ${d.published.slice(0, 4)}</td><td>${[d.amount, d.stage].filter(Boolean).join(" ")}</td><td>${d.led ? "Led" : "Joined"}</td></tr>`)}</table></div></details>` : html`<p class="soft">No rounds found in headlines. Smaller investors are often left out of them, so check their website.</p>`}</div>`;
export const researchButton = () => html`<button class="btn main" data-do="collect" ${working ? raw("disabled") : ""}>${working || (C.people?.at ? "Research again" : "Research everything")}</button>`;
function people() {
  const P = C.people || {}, F = C.founders_list || [], rounds = [...(P.rounds || []), ...(C.own_rounds || []).map((r, i) => ({ ...r, i }))].sort((a, b) => b.published.localeCompare(a.published)), inv = Object.values(P.investors || {});
  return html`<div class="stack"><section class="panel pad"><div class="top" style="margin:0"><div><h2>${P.at ? `Researched ${ago(P.at)}` : "Research this company"}</h2><p>Reads the website, news, arXiv${S.data.settings.openalex_key && ", OpenAlex"}, GitHub and Wikipedia. It takes one to three minutes. ${!C.url && "Add the website first for much better results."}</p>${P.problems?.length > 0 && html`<details class="small"><summary>${plural(P.problems.length, "source")} had a problem</summary>${P.problems.map(x => html`<p>${x}</p>`)}</details>`}</div><div class="actions">${!C.url && html`<button class="btn" data-do="edit-company">Add website</button>`}${researchButton()}</div></div></section>
  <section class="panel"><header><h2>Founders</h2><button class="btn sm" data-do="edit-founder">Add founder</button></header>${F.length ? F.map(f => { const x = P.found?.[f.name]; return html`<div class="item person"><div class="top" style="margin:0 0 6px"><div><h3 style="font-size:17px">${f.name}</h3><p style="margin:0">${f.role}</p></div><div class="actions"><button class="btn sm" data-do="edit-founder" data-name="${f.name}">Change</button></div></div>
      ${f.background ? html`<p>${f.background}</p><p class="small">${mark("founder:" + f.name)}</p>` : html`<p class="soft">No background found.</p>`}
      ${x?.bio.length > 0 && html`<h4>Company website says</h4>${x.bio.map(b => html`<p>${b.text} ${ext(b.source, "Source")}</p>`)}`}
      ${x?.scholar.length > 0 && html`<h4>Possible research profiles</h4><ul>${x.scholar.map(a => html`<li>${ext(a.link, a.name)}: ${a.works} papers, cited ${a.cited} times. ${a.places.join(", ")}. ${a.topics.join(", ")}</li>`)}</ul>`}
      ${x?.papers.length > 0 && html`<h4>Possible papers</h4><ul>${x.papers.map(p => html`<li>${ext(p.link, p.title)} <span class="soft small">${p.published.slice(0, 4)}, with ${p.with.filter(w => w !== f.name).join(", ")}</span></li>`)}</ul>`}
      ${x?.news.length > 0 && html`<h4>News</h4><ul>${x.news.map(n => html`<li>${ext(n.link, n.headline)} <span class="soft small">${day(n.published)} ${n.published.slice(0, 4)}${!n.sure && ", may be someone else"}</span></li>`)}</ul>`}
      ${x && !x.bio.length && !x.scholar.length && !x.papers.length && !x.news.length && html`<p class="soft">Nothing found in public sources. Check by hand and ask them directly.</p>`}
      <div class="checks small" style="margin-top:8px"><span class="soft">Check by hand:</span>${f.linkedin && ext(f.linkedin, "Their LinkedIn")}${f.look_up.map(l => ext(l.url, l.label))}</div></div>`; }) : html`<p class="empty">No founders yet. The research looks for them on the company's team page. You can also add them yourself.</p>`}</section>
  <section class="panel"><header><h2>Funding history</h2><button class="btn sm" data-do="add-round">Add a round</button></header>${rounds.length ? html`<div class="scroll"><table><tr><th>Date</th><th>Round</th><th>Lead</th><th>Other investors</th><th>Source</th></tr>${rounds.map(r => html`<tr><td class="nowrap">${day(r.published)} ${r.published.slice(0, 4)}</td><td>${[r.amount_text, r.stage].filter(Boolean).join(" ") || "Not reported"}</td><td>${r.leads.join(", ") || "Not reported"}</td><td>${r.investors.join(", ")}</td><td>${r.own ? html`Added by you <button class="link small" data-do="drop-round" data-i="${r.i}">Remove</button>` : ext(r.articles[0].link, plural(r.articles.length, "article"))}</td></tr>`)}</table></div>` : html`<p class="empty">No past rounds found yet. Many early rounds are never reported, so ask for the cap table.</p>`}</section>
  <section class="panel"><header><h2>Past investors</h2></header>${inv.length ? inv.map(investorCard) : html`<p class="empty">Investors named in past rounds are researched here: what they back, at what stage, and with whom.</p>`}</section></div>`;
}
on("edit-founder", el => { const f = (C.founders_list || []).find(x => x.name === el.dataset.name) || {};
  dialog({ title: f.name ? f.name : "Add founder", wide: true, body: html`<div class="grid2">${field("Name", "name", f.name)}${field("Role", "role", f.role)}${field("LinkedIn address", "linkedin", f.linkedin, { full: true, ph: "https://www.linkedin.com/in/" })}${field("Background", "background", f.background, { area: true, full: true, hint: "Education, past companies, results, and who confirmed it. Work history only." })}</div>${f.name && html`<p><button type="button" class="link" style="color:var(--red)" data-do="drop-founder" data-name="${f.name}">This is not a founder</button></p>`}`,
    onSave: async v => { await post("founder", { ...v, old: f.name, source: f.source }); await reload(); toast("Saved"); } }); });
on("drop-founder", async el => { await post("dropfounder", { name: el.dataset.name }); $("#dialog").close(); await reload(); });
on("add-round", () => dialog({ title: "Add a past round", save: "Add round", body: html`<div class="grid2">${field("Date", "published", "", { type: "date" })}${field("Stage", "stage", "", { options: S.data.lists.stages, blank: "Not known" })}${field("Amount", "amount", "", { ph: "₹20 Cr or $5M" })}${field("Lead investors", "leads", "", { hint: "Separate with commas" })}${field("Other investors", "investors", "", { full: true })}</div>`, onSave: async f => { await post("round", f); await reload(); } }));
on("drop-round", async el => { await post("dropround", { index: el.dataset.i }); await reload(); });

function overview() {
  const facts = [["Sector", C.sector], ["Round", [C.raising, C.round].filter(Boolean).join(" ")], ["Lead", C.lead], ["Founders", C.founders], ["Based in", C.hq], ["Website", C.url && ext(C.url, C.url.replace(/^https?:\/\//, ""))], ["GitHub", C.github_org && ext("https://github.com/" + C.github_org, C.github_org)], ["Owner", C.owner], ["Priority", C.priority], ["First seen in", C.source_link && ext(C.source_link, "News article")], ["Passed because", C.pipeline === "Passed" && C.pass_reason]].filter(x => x[1]);
  const open = C.checks.filter(c => c.status === "open").length, bad = C.checks.filter(c => c.status === "concern");
  return html`<div class="cols"><div class="stack"><section class="panel pad"><h2 >Facts</h2><dl class="facts">${facts.map(([k, v]) => html`<dt>${k}</dt><dd>${v}</dd>`)}</dl></section>
    ${bad.length > 0 && html`<section class="panel"><header><h2>Concerns</h2><a href="#/company/${C.id}/evidence">Evidence</a></header>${bad.map(c => html`<div class="item">${c.question}<div class="soft">${c.comment}</div></div>`)}</section>`}
    <section class="panel"><header><h2>Saved papers, code and links</h2><button class="btn sm" data-do="add-link">Add link</button></header>${C.links.length ? C.links.map(l => html`<div class="item" style="display:flex;justify-content:space-between;gap:12px"><div>${ext(l.url, l.title)}<div class="soft small">${[l.kind, l.detail].filter(Boolean).join(". ")}</div></div><button class="link small" data-do="drop-link" data-url="${l.url}">Remove</button></div>`) : html`<p class="empty">Nothing saved. Search papers and code in <a href="#/research">Research</a> and save what matters here.</p>`}</section>
    <section class="panel pad"><h2>Check by hand</h2><p class="soft" style="margin:4px 0 12px">Places this portal does not search. Each opens in a new tab.</p><div class="checks">${C.look_up.map(l => ext(l.url, l.label))}</div></section></div>
  <div class="stack"><section class="panel"><header><h2>To do</h2><button class="btn sm" data-do="add-task" data-company="${C.id}">Add task</button></header>${C.tasks.length ? C.tasks.map(t => taskRow(t, false)) : html`<p class="empty">No tasks.</p>`}</section>
    ${S.data.team && sharePanel()}<section class="panel pad"><h2 style="margin-bottom:8px">Diligence</h2><p>${plural(C.checks.filter(c => c.status === "verified").length, "check")} verified, ${open} open.</p><p style="margin-top:10px"><a href="/print/questions/${C.id}" target="_blank" rel="noopener">Question list for the founders</a></p></section>
    <section class="panel pad"><h2>History</h2><ul class="log">${C.activity.slice(0, 15).map(a => html`<li>${a.text}<div class="soft small">${a.who && `${a.who}, `}${day(a.at)}</div></li>`)}</ul></section></div></div>`;
}
on("edit-company", () => dialog({ title: "Edit details", wide: true, body: html`<div class="grid2">${field("Company", "name", C.name)}${field("Website", "url", C.url, { ph: "https://" })}${field("In one line", "one_liner", C.one_liner, { full: true })}${field("Sector", "sector", C.sector, { options: S.data.lists.sectors, blank: "Choose" })}${field("Round", "round", C.round, { options: S.data.lists.stages, blank: "Not known" })}${field("Raising", "raising", C.raising)}${field("Lead investor", "lead", C.lead)}${field("Founders", "founders", C.founders)}${field("Based in", "hq", C.hq)}${field("GitHub organisation", "github_org", C.github_org)}${field("Owner", "owner", C.owner, { list: team() })}${field("Priority", "priority", C.priority, { options: ["High", "Medium", "Low"], blank: "Not set" })}</div><p><button type="button" class="link" style="color:var(--red)" data-do="delete-company">Delete this company</button></p>`,
  onSave: async f => { await post("update", f); await reload(); toast("Saved"); } }));
on("delete-company", () => dialog({ title: `Delete ${C.name}?`, danger: true, save: "Delete company", body: html`<p>This removes its notes, memo, evidence and numbers. It cannot be undone.</p>`, onSave: async () => { await post("delete"); go("pipeline"); await reload(); toast("Company deleted"); } }));
on("add-link", () => dialog({ title: "Add a link", save: "Add link", body: html`${field("Title", "title", "")}${field("Web address", "url", "", { ph: "https://" })}${field("Why it matters", "detail", "")}`, onSave: async f => { await post("link", { ...f, title: f.title || f.url, kind: "Link" }); await reload(); } }));
on("drop-link", async el => { await post("droplink", { url: el.dataset.url }); await reload(); });

// ---------- Evidence ----------
const CLS = { "third party": "third", "company claim": "claim" };
function evidence() {
  const e = C.evidence, areas = [...new Set(C.checks.map(c => c.area))];
  return html`<section class="panel pad" style="margin-bottom:34px"><div class="top" style="margin:0"><div><h2>Public evidence</h2><p>${e ? html`Collected ${day(e.at)}. ${e.pages.home.found ? "Pages read: " + Object.entries(e.pages).filter(([, p]) => p.found).map(([k]) => k).join(", ") + "." : "The website could not be read: " + e.pages.home.why + "."} ${e.problems?.length > 0 && e.problems.join(". ")}` : "Reads the company's website, news and public code, then sorts what it finds into the checklist below."}</p></div>
    <div class="actions">${!C.url && html`<button class="btn" data-do="edit-company">Add website</button>`}${researchButton()}</div></div></section>
  <div class="top" style="margin-bottom:12px"><div class="key"><span><i style="background:var(--leaf)"></i>Third party</span><span><i style="background:repeating-linear-gradient(var(--ink) 0 4px,transparent 4px 8px)"></i>Company claim, not verified</span><span><i style="background:none"></i>Nothing public, ask or judge</span></div>
    <div class="actions"><a class="btn sm" href="/print/questions/${C.id}" target="_blank" rel="noopener">Question list for founders</a>${S.data.team && html`<button class="btn sm" data-do="share" data-kind="founder">Send to founder</button>`}<button class="btn sm" data-do="add-question">Add question</button></div></div>
  <div class="stack">${areas.map(a => html`<section class="panel"><header><h2>${a}</h2></header>${C.checks.filter(c => c.area === a).map(c => html`<div class="check ${CLS[c.label] || (c.answers?.length ? "claim" : "")}"><div class="edge"></div><div class="body"><div class="q">${c.question}</div><div class="soft small">${c.label[0].toUpperCase() + c.label.slice(1)}</div>${c.evidence.length > 0 && html`<ul class="ev">${c.evidence.map(x => html`<li>${linkify(x)}</li>`)}</ul>`}
      ${c.answers?.map(a => html`<div class="answer"><span class="soft small">${a.by} answered on ${day(a.at)}. Not verified.</span>
${a.text}</div>`)}
      <textarea rows="${Math.min(6, Math.ceil((c.comment || "").length / 85) || 1)}" data-do="comment" data-id="${c.id}" placeholder="What you found out" aria-label="What you found out: ${c.question}">${c.comment}</textarea></div>
      <div class="state"><select data-do="check" data-id="${c.id}" class="${c.status}" aria-label="Status: ${c.question}">${S.data.lists.check_status.map(s => html`<option value="${s}" ${s === c.status ? raw("selected") : ""}>${s === "found" ? "Found, not checked" : s[0].toUpperCase() + s.slice(1)}</option>`)}</select></div></div>`)}</section>`)}</div>
  ${e?.news?.length > 0 && html`<section class="panel" style="margin-top:44px"><header><h2>In the news</h2></header>${e.news.map(n => html`<div class="item">${ext(n.link, n.headline)} <span class="soft small">${day(n.published)}</span></div>`)}</section>`}`;
}
const linkify = t => t.split(/(https?:\/\/[^\s)]*[^\s).,])/).map((x, i) => i % 2 ? ext(x, x.includes("news.google.com") ? "article" : x.replace(/^https?:\/\//, "")) : x);
async function follow(id) {
  working = "Starting"; if (S.data) queueMicrotask(render);
  try {
    const r = await job("evidence-" + id, m => { working = m; document.querySelectorAll('[data-do="collect"],[data-working]').forEach(b => (b.textContent = m)); });
    toast("The report is ready to read");
  } catch (e) { toast(e.message, true); } finally { working = ""; if (C?.id === id && !$("#dialog").open && !$(".editor")) await reload(); }
}
on("collect", async () => { await post("evidence"); follow(C.id); });
on("check", async el => { await post("check", { id: el.dataset.id, status: el.value, comment: el.closest(".check").querySelector("textarea").value }); await reload(); });
on("comment", async el => { await post("check", { id: el.dataset.id, comment: el.value }); C.checks.find(c => c.id === el.dataset.id).comment = el.value; toast("Saved"); });
on("add-question", () => dialog({ title: "Add a question", save: "Add question", body: html`${field("Area", "area", "Technology", { options: ["Team", "Technology", "IP", "Traction", "Unit economics", "Supply chain", "Regulatory", "Competition", "Funding", "Market", "Risk", "Other"] })}${field("Question", "question", "", { area: true })}`, onSave: async f => { await post("question", f); await reload(); } }));

// ---------- Market ----------
const PARAM = { count: "Number of buyers", acv: "Price per year", reachable: "Reachable %", share_5y: "Share in 5 years %" };
const PCT = ["reachable", "share_5y"], blankSeg = () => ({ name: "", source: "", ...Object.fromEntries(Object.keys(PARAM).map(p => [p, { low: 0, base: 0, high: 0 }])) });
const cm = v => { const c = M.currency === "INR" ? "INR" : "USD"; return money(v, c) || "0"; };
function market() {
  const facts = C.report?.facts || [];
  M ||= C.market ? structuredClone(C.market) : { currency: "USD", target_arr: 0, segments: [blankSeg()] };
  return html`<div class="stack">${C.states["market:"] && html`<p class="small">${C.states["market:"] === "draft" ? "Claude wrote these numbers. Anything marked assumption has no source. " : ""}${mark("market:")}</p>`}${facts.length > 0 && html`<section class="panel"><header><h2>Market figures in the news</h2></header>${facts.map(f => html`<div class="item">${ext(f.link, f.text)} <span class="soft small">${day(f.published)}</span></div>`)}<p class="soft small" style="margin-top:8px">Other people's numbers. Check who counted.</p></section>`}<section class="panel"><header><h2>Your assumptions</h2><div class="actions"><select data-do="m-cur" aria-label="Currency" style="width:auto">${options(["USD", "INR"], M.currency)}</select><button class="btn sm" data-do="m-add">Add segment</button><button class="btn sm main" data-do="m-save">Save model</button></div></header>
    ${M.segments.map((s, i) => html`<div class="item"><div class="grid2" style="margin-bottom:10px"><label><span>Segment</span><input data-do="m-set" data-i="${i}" data-k="name" value="${s.name}" placeholder="Drone makers"></label><label><span>Where these numbers come from</span><input data-do="m-set" data-i="${i}" data-k="source" value="${s.source || ""}" placeholder="Report, ministry list, your own count"></label></div>
      <div class="scroll"><table><tr><th></th><th class="r">Low</th><th class="r">Base</th><th class="r">High</th></tr>${Object.entries(PARAM).map(([p, l]) => html`<tr><td>${l}</td>${["low", "base", "high"].map(k => html`<td class="r"><input inputmode="decimal" data-do="m-set" data-i="${i}" data-k="${p}" data-c="${k}" aria-label="${l}, ${k}" value="${PCT.includes(p) ? Math.round(s[p][k] * 1e4) / 100 : s[p][k]}"></td>`)}</tr>`)}</table></div>
      ${M.segments.length > 1 && html`<button class="link small" data-do="m-drop" data-i="${i}">Remove segment</button>`}</div>`)}
    <div class="item"><label style="max-width:320px"><span>Yearly revenue you need them to reach</span><input data-do="m-target" value="${M.target_arr || ""}" placeholder="5M or 40 Cr"></label></div></section><div id="mresult">${marketResult()}</div></div>`;
}
function marketResult() {
  const r = result; if (!r?.cases) return html`<section class="panel"><p class="empty">Fill in the numbers and the result appears here.</p></section>`;
  const s = r.sensitivity, top = s[0]?.swing || 1, w = r.must_be_true, ms = M.segments.filter(x => !x.source).length;
  return html`<section class="panel"><header><h2>What the model says</h2></header><div class="cases">${["low", "base", "high"].map(k => html`<div><div class="soft">${k[0].toUpperCase() + k.slice(1)} case</div><strong>${cm(r.cases[k].som)}</strong><div class="small">revenue in 5 years</div><div class="small soft">${cm(r.cases[k].sam)} reachable of ${cm(r.cases[k].tam)} total</div></div>`)}</div>
    ${w && w.share_of_reachable !== null && r.inputs.target_arr > 0 && html`<div class="item" style="">Reaching ${cm(w.target_arr)} a year needs about <b>${Math.ceil(w.customers_needed).toLocaleString("en-IN")} customers</b>, which is <b>${Math.round(w.share_of_reachable * 100)}%</b> of the ${Math.round(w.reachable_customers).toLocaleString("en-IN")} reachable ones. ${w.share_of_reachable > 1 && "That is more customers than exist, so the target does not fit this market."}</div>`}
    ${s.length > 0 && html`<div class="item" style=""><h3>Verify these assumptions first</h3><p class="soft small" style="margin-bottom:12px">How far 5-year revenue moves when only this number goes from low to high.</p><div class="bars">${s.map(x => html`<span>${PARAM[x.param].replace(" %", "")}, ${x.segment}</span><i style="width:${Math.max(1, x.swing / top * 100)}%" title="${cm(x.low)} to ${cm(x.high)}"></i><b>${cm(x.low)} to ${cm(x.high)}</b>`)}</div></div>`}
    ${ms > 0 && html`<div class="item">${plural(ms, "segment")} ${ms === 1 ? "has" : "have"} no source. The report will say so.</div>`}</section>`;
}
const recalc = async () => {   // half-typed numbers are normal, so say what is missing beside the result, not as an error
  let wait = ""; result = null;
  try { result = await api("market/compute", { ...M, name: C.name }); } catch (e) { wait = e.message; }
  const r = $("#mresult"); if (r) put(r, wait ? html`<section class="panel"><p class="empty">Waiting for complete numbers. ${wait}.</p></section>` : marketResult());
};
on("m-set", async el => {
  const s = M.segments[el.dataset.i], k = el.dataset.k;
  if (!el.dataset.c) s[k] = el.value; else s[k][el.dataset.c] = PCT.includes(k) ? Number(String(el.value).replace("%", "")) / 100 : Number(readMoney(el.value) || 0);
  await recalc();
});
on("m-target", async el => { M.target_arr = readMoney(el.value) || 0; await recalc(); });
on("m-cur", async el => { M.currency = el.value; await recalc(); });
on("m-add", () => { M.segments.push(blankSeg()); render(); });
on("m-drop", async el => { M.segments.splice(el.dataset.i, 1); render(); await recalc(); });
on("m-save", async () => { await post("market", { ...M, name: C.name }); await reload(); toast("Model saved"); });

// ---------- Notes ----------
const T = {
  "General": "", "Founder call": "<h2>Who was on the call</h2><p></p><h2>What they build and for whom</h2><p></p><h2>What I learned</h2><ul><li></li></ul><h2>What worries me</h2><ul><li></li></ul><h2>Next step</h2><p></p>",
  "Customer reference": "<h2>Who I spoke to and their role</h2><p></p><h2>What they use it for</h2><p></p><h2>What they used before</h2><p></p><h2>Do they pay, and would they buy more?</h2><p></p><h2>What they would change</h2><p></p>",
  "Technical review": "<h2>What was shown</h2><p></p><h2>Test conditions</h2><p></p><h2>Results against the best alternative</h2><p></p><h2>What is hard to copy</h2><p></p><h2>What could fail at volume</h2><p></p>",
  "Expert call": "<h2>Expert and any conflict of interest</h2><p></p><h2>Is the approach sound?</h2><p></p><h2>Who else is trying this?</h2><p></p><h2>What they would check</h2><p></p>",
  "Committee discussion": "<h2>Who attended</h2><p></p><h2>Case for</h2><ul><li></li></ul><h2>Case against</h2><ul><li></li></ul><h2>Decision and reason</h2><p></p><h2>Conditions</h2><ul><li></li></ul>"
};
function notes() {
  return html`<section class="panel"><header><h2>Notes</h2><button class="btn main" data-do="edit-note">Write a note</button></header>${C.notes.length ? C.notes.map(n => html`<article class="note"><div class="top" style="margin:0"><div><h2>${n.title}</h2><div class="soft small">${n.kind}, ${day(n.created)}${n.author && `, ${n.author}`}</div></div><div class="actions"><button class="btn sm" data-do="edit-note" data-id="${n.id}">Edit</button><a class="btn sm" href="/export/note/${C.id}/${n.id}.docx">Word</a><a class="btn sm" href="/print/note/${C.id}/${n.id}" target="_blank" rel="noopener">Print or PDF</a></div></div><div class="prose">${raw(n.html)}</div></article>`) : html`<p class="empty">No notes yet. Each type of note starts with the headings that call usually needs.</p>`}</section>`;
}
on("edit-note", el => {
  const n = C.notes.find(x => x.id === Number(el.dataset.id));
  dialog({ title: n ? "Edit note" : "Write a note", wide: true, save: "Save note", body: html`<div class="grid2">${field("Title", "title", n?.title || "")}${field("Type", "kind", n?.kind || "General", { options: S.data.lists.note_kinds })}</div>${editor("html", n?.html || "", "Write here")}${n && html`<p><button type="button" class="link" style="color:var(--red)" data-do="delete-note" data-id="${n.id}">Delete this note</button></p>`}`,
    onSave: async f => { await post("note", { ...f, id: n?.id, was: n?.updated, title: f.title || `${f.kind}, ${day(S.data.today)}` }); await reload(); toast("Note saved"); } });
  const d = $("#dialog"), box = $(".rich", d), kind = $("[name=kind]", d); let given = "";
  if (!n) kind.onchange = () => { if (!box.textContent.trim() || box.innerHTML === given) { box.innerHTML = T[kind.value]; given = box.innerHTML; } };
});
on("delete-note", el => dialog({ title: "Delete this note?", danger: true, save: "Delete note", body: html`<p>It cannot be undone.</p>`, onSave: async () => { await post("deletenote", { id: el.dataset.id }); await reload(); } }));

// ---------- Report: the portal writes it, you correct it ----------
let editing = null, was = "";
const mark = path => { const st = C.states[path]; return st === "draft" ? html`<span class="tag">Draft</span> <button class="link small" data-do="approve" data-path="${path}">Looks right</button>` : st === "edited" ? html`<span class="tag">Changed by you</span>` : st === "checked" ? html`<span class="tag">Checked</span>` : ""; };
function report() {
  const L = S.data.lists.memo, R = C.report, left = L.filter(s => C.states["memo:" + s.key] === "draft").length, ask = C.checks.filter(c => ["open", "concern"].includes(c.status) && c.origin !== "evidence" && c.label !== "your judgement");
  if (!R && !L.some(s => C.memo[s.key])) return working ? "" : html`<div class="empty"><p>No report yet. The portal can research this company and write one. It takes a few minutes.</p><p style="margin-top:12px">${researchButton()}</p></div>`;
  return html`<div class="report"><div class="top" style="margin-bottom:22px"><p style="margin:0">${R ? html`Written ${ago(R.at)} ${R.by === "Claude" ? "by Claude, from web searches and public pages" : "from public pages and headlines"}. ` : ""}${left ? `${left} of ${L.length} parts are still drafts. Click any text to change it.` : "Every part has been checked."}</p>
      <div class="actions">${left > 0 && html`<button class="btn" data-do="approve">Everything looks right</button>`}<a class="btn" href="/export/memo/${C.id}.docx">Word</a>${researchButton()}</div></div>
    ${R?.problems?.length > 0 && html`<details class="small soft" style="margin-bottom:18px"><summary>${plural(R.problems.length, "source")} had a problem</summary>${R.problems.map(x => html`<p>${x}</p>`)}</details>`}
    ${L.map(s => html`<section class="memo-sec"><div class="sechead"><h2>${s.title}</h2><div class="small">${mark("memo:" + s.key)}</div></div>${editing === s.key ? html`${editor(s.key, C.memo[s.key] || "", s.hint)}<div class="actions" style="margin-top:10px"><button class="btn main sm" data-do="memo-save" data-key="${s.key}">Save</button><button class="btn sm" data-do="memo-edit" data-key="">Cancel</button></div>`
      : html`<div class="prose click" data-do="memo-edit" data-key="${s.key}" title="Click to change">${C.memo[s.key] ? raw(C.memo[s.key]) : html`<p class="soft">Nothing here yet. ${s.hint}</p>`}</div><button class="link small show" data-do="memo-edit" data-key="${s.key}">Change</button>`}</section>`)}
    ${ask.length > 0 && html`<section class="memo-sec"><div class="sechead"><h2>Ask the founders</h2><a class="small" href="#/company/${C.id}/evidence">All questions</a></div><ul class="prose">${ask.slice(0, 8).map(q => html`<li>${q.question}</li>`)}</ul></section>`}
    ${R?.missing.length > 0 && html`<section class="memo-sec"><h2>What could not be found</h2><ul class="prose">${R.missing.map(x => html`<li>${x}</li>`)}</ul></section>`}
    ${R?.sources.length > 0 && html`<section class="memo-sec"><h2>Sources</h2><ol class="prose small">${R.sources.map(x => html`<li>${ext(x.url, x.title)}</li>`)}</ol></section>`}
    ${R?.by === "rules" && !S.data.demo && !S.data.settings.ai_key && html`<p class="soft small" style="margin-top:20px">This draft only joins up what was found. With a Claude key in <a href="#/settings">Settings</a>, Claude also searches the web and writes the market, risks and both sides of the case.</p>`}</div>`;
}
on("memo-edit", (el, ev) => { if (ev.target.closest("a")) return; if (!el.classList.contains("link") && String(getSelection()).length) return;   // following a link or selecting text is not editing
  editing = el.dataset.key || null; was = C.memo[editing] || ""; render(); if (editing) $(".memo-sec .rich")?.focus(); });
on("memo-save", async el => { await post("memo", { was, key: el.dataset.key, html: el.closest(".memo-sec").querySelector(".rich").innerHTML }); editing = null; await reload(); toast("Saved. The portal will not overwrite it."); });
on("approve", async el => { await post("approve", el.dataset.path ? { path: el.dataset.path } : {}); await reload(); });

// ---------- Decision ----------
function decision() {
  const v = C.votes, me = S.data.me, can = !me || me.role === "Partner", L = S.data.lists.verdicts;
  return html`<div class="stack"><section class="panel"><header><div><h2>${v.mine ? "Your vote" : "Vote before you talk"}</h2><p class="soft">Each partner decides alone. You see the other votes only after giving your own, so nobody follows the first voice.</p></div><a class="btn" href="/print/memo/${C.id}" target="_blank" rel="noopener">Read report</a></header>
    ${can ? html`<div class="pad"><form id="vote" class="stack"><fieldset><legend>Your decision</legend><div class="checks">${L.map(x => html`<label><input type="radio" name="verdict" value="${x}" ${v.mine?.verdict === x ? raw("checked") : ""} style="width:auto">${x}</label>`)}</div></fieldset>
      <fieldset><legend>How sure are you?</legend><div class="checks">${[[1, "A guess"], [2, "Leaning"], [3, "Fairly sure"], [4, "Sure"], [5, "Would bet my own money"]].map(([n, t]) => html`<label><input type="radio" name="score" value="${n}" ${v.mine?.score === n ? raw("checked") : ""} style="width:auto">${t}</label>`)}</div></fieldset>
      ${field("The main reason", "reason", v.mine?.reason, { area: true, hint: "What would have to happen for you to be wrong?" })}<div><button type="button" class="btn main" data-do="vote">${v.mine ? "Change vote" : "Cast vote"}</button></div></form></div>` : html`<p class="empty">Only partners vote. You will see the votes once the decision is made.</p>`}</section>
    <section class="panel"><header><h2>${plural(v.count, "vote")} so far</h2>${v.waiting.length > 0 && html`<span class="soft">Waiting for ${v.waiting.join(", ")}</span>`}</header>${v.shown && v.all.length ? html`<div class="votes">${v.all.map(x => html`<div><b>${x.name}: ${x.verdict}</b><div class="soft small">Sureness ${x.score} of 5, ${day(x.at)}</div><p>${x.reason}</p></div>`)}</div>` : html`<p class="empty">${v.count ? "Hidden until you vote." : "Nobody has voted yet."}</p>`}</section></div>`;
}
on("vote", async () => { const pick = n => $(`#vote [name=${n}]:checked`)?.value; await post("vote", { verdict: pick("verdict"), score: Number(pick("score")), reason: $("#vote [name=reason]").value }); await reload(); toast("Vote saved"); });

// ---------- Links for people outside the firm ----------
const KIND = { founder: "Questions for", expert: "Review by", memo: "Report for" };
const sharePanel = () => html`<section class="panel"><header><h2>Outside help</h2></header><div class="item"><p class="soft">Private links that need no account. Each shows only what you choose, for 30 days.</p><div class="actions" style="margin-top:10px"><button class="btn sm" data-do="share" data-kind="founder">Ask the founder</button><button class="btn sm" data-do="share" data-kind="expert">Ask an expert</button><button class="btn sm" data-do="share" data-kind="memo">Share report</button></div></div>
  ${C.shares.map(s => html`<div class="item">${KIND[s.kind]} ${s.name}<div class="soft small">${s.sent ? `Answered ${day(s.sent)}` : s.opened ? `Opened ${day(s.opened)}` : "Not opened yet"}. Ends ${day(s.expires)}. <button class="link small" data-do="end-share" data-id="${s.id}">Switch off</button></div></div>`)}</section>`;
on("share", el => {
  const k = el.dataset.kind, open = C.checks.filter(c => c.status !== "verified" && c.status !== "not relevant" && c.label !== "your judgement").map(c => c.question);
  const week = new Date(Date.now() + 7 * 864e5).toISOString().slice(0, 10), who = k === "founder" ? C.founders_list?.[0]?.name || "" : "";
  dialog({ title: { founder: "Ask the founder", expert: "Ask an expert", memo: "Share the report" }[k], wide: true, save: "Make link", body: html`${field("Who is it for", "name", who)}
    ${k === "founder" && html`${checklist("Questions they will see", "questions", open, [])}${field("You will reply by", "reply_by", week, { type: "date", hint: "Shown to the founder. A task is added so you keep the promise." })}`}
    ${k === "expert" && field("Questions, one per line", "ask", "Is the technical approach sound?\nWhat is most likely to fail?\nWho else is close to solving this?", { area: true, hint: "They see these questions, the company name and its one-line description. Nothing else." })}
    ${k === "memo" ? html`<p class="banner">They will read the whole report, including drafts nobody has checked, your concerns, comments and founders' backgrounds. Read it first.</p>` : field("Short message", "message", "", { area: true })}`,
    onSave: async f => { const r = await post("share", { ...f, kind: k }); await reload(); setTimeout(() => linkDialog("Link ready", `Send this to ${f.name}. Anyone with the link can open it, and it is shown only once here.`, r.link), 50); } });
});
on("end-share", async el => { await post("endshare", { id: el.dataset.id }); await reload(); toast("Link switched off"); });

// ---------- Portfolio ----------
function portfolio() {
  const cur = C.currency || "INR", p = S.data.portfolio.find(x => x.id === C.id);
  if (C.pipeline !== "Invested") return html`<section class="panel"><p class="empty">Portfolio numbers start once you invest. Move ${C.name} to Invested to record them.</p></section>`;
  return html`<div class="stack">${p?.alerts.map(a => html`<p class="banner" style="margin:0">${a}</p>`)}<section class="panel pad"><div class="top" style="margin:0"><dl class="facts"><dt>Invested</dt><dd>${money(C.invested_amount, cur) || "Not recorded"} ${C.invested_date && `on ${new Date(C.invested_date).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}`}</dd><dt>We own</dt><dd>${C.ownership ? C.ownership + "%" : "Not recorded"}</dd>${C.post_money && html`<dt>Post-money</dt><dd>${money(C.post_money, cur)}</dd>`}<dt>Runway</dt><dd>${p?.runway != null ? `${p.runway} months` : "Needs cash and burn"}</dd></dl><div class="actions"><button class="btn" data-do="edit-invest">Edit investment</button><button class="btn main" data-do="add-metric">Add monthly numbers</button></div></div></section>
  <section class="panel">${C.metrics.length ? html`<div class="scroll"><table><tr><th>Month</th><th class="r">Revenue</th><th class="r">Net burn</th><th class="r">Cash</th><th class="r">Runway</th><th class="r">People</th><th>Note</th></tr>${[...C.metrics].reverse().map(m => html`<tr><td class="nowrap"><button class="link" data-do="add-metric" data-month="${m.month}">${monthName(m.month)}</button></td><td class="r">${money(m.revenue, cur)}</td><td class="r">${money(m.burn, cur)}</td><td class="r">${money(m.cash, cur)}</td><td class="r nowrap">${m.burn && m.cash !== null ? (m.cash / m.burn).toFixed(1) + " months" : ""}</td><td class="r">${m.headcount}</td><td>${m.note}</td></tr>`)}</table></div>` : html`<p class="empty">No numbers yet. Add the latest month to see runway and get alerts.</p>`}</section></div>`;
}
on("edit-invest", () => dialog({ title: "Investment", body: html`<div class="grid2">${field("Currency", "currency", C.currency || "INR", { options: ["INR", "USD"] })}${field("Amount invested", "invested_amount", money(C.invested_amount, C.currency || "INR"), { ph: "3 Cr" })}${field("Date", "invested_date", C.invested_date, { type: "date" })}${field("Ownership %", "ownership", C.ownership)}${field("Post-money valuation", "post_money", money(C.post_money, C.currency || "INR"), { ph: "40 Cr" })}</div>`,
  onSave: async f => { if (f.ownership && !(Number(f.ownership) > 0 && Number(f.ownership) <= 100)) throw new Error("Ownership must be between 0 and 100"); await post("update", { ...f, invested_amount: readMoney(f.invested_amount), post_money: readMoney(f.post_money) }); await reload(); } }));
on("add-metric", el => {
  const m = C.metrics.find(x => x.month === el.dataset.month) || {}, cur = C.currency || "INR";
  dialog({ title: "Monthly numbers", body: html`<div class="grid2">${field("Month", "month", m.month || S.data.today.slice(0, 7), { type: "month" })}${field("Revenue that month", "revenue", money(m.revenue, cur), { ph: "26 lakh" })}${field("Net burn that month", "burn", money(m.burn, cur), { ph: "70 lakh" })}${field("Cash in bank", "cash", money(m.cash, cur), { ph: "5.7 Cr" })}${field("People", "headcount", m.headcount, { type: "number" })}${field("Note", "note", m.note, { full: true })}</div>`,
    onSave: async f => { for (const k of ["revenue", "burn", "cash"]) f[k] = readMoney(f[k]); await post("metric", f); await reload(); toast("Numbers saved"); } });
});
