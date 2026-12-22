// Shared pieces: safe HTML templates, API calls, dialogs, the text editor and formatting.
export const S = { data: null };           // everything from /api/bootstrap
class Raw { constructor(s) { this.s = s; } }
export const raw = s => new Raw(s || "");
const esc = v => String(v).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const part = v => v instanceof Raw ? v.s : Array.isArray(v) ? v.map(part).join("") : v === null || v === undefined || v === false ? "" : esc(v);
// Every ${value} is escaped unless it is itself html`...`, so headlines and notes cannot inject code.
export const html = (t, ...v) => new Raw(t.map((s, i) => s + (i < v.length ? part(v[i]) : "")).join(""));
export const put = (el, h) => { el.innerHTML = part(h); };
export const $ = (q, el = document) => el.querySelector(q);

export async function api(path, body) {
  let r;
  try {
    r = await fetch("/api/" + path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", "X-Vcbench": "1" }, body: JSON.stringify(body) });
  } catch { throw new Error("The portal has stopped. Open it again from the vcbench folder, then reload this page."); }
  const j = await r.json();
  if (j.signin && !["/s/", "/join/"].some(x => location.pathname.startsWith(x))) { location.href = "/"; return new Promise(() => {}); }
  if (!r.ok) throw new Error(j.error || "Something went wrong");
  return j;
}
export async function job(name, onMessage) {
  for (;;) {
    const j = await api("job/" + name);
    if (j.state === "done") return j.result;
    if (j.state === "failed") throw new Error(j.message);
    if (j.state === "none") throw new Error("That work was interrupted. Try again.");
    onMessage(j.message);
    await new Promise(r => setTimeout(r, 500));
  }
}
let timer;
export function toast(msg, bad) {
  const t = $("#toast"); t.textContent = msg; t.className = "on" + (bad ? " bad" : "");
  clearTimeout(timer); timer = setTimeout(() => (t.className = ""), bad ? 7000 : 2600);
}

// Buttons carry data-do="name"; handlers register here.
const acts = {};
export const on = (name, fn) => { acts[name] = fn; };
const fire = async (el, ev) => {
  const fn = acts[el.dataset.do]; if (!fn) return;
  try { await fn(el, ev); } catch (e) { toast(e.message, true); }
};
document.addEventListener("click", ev => { const el = ev.target.closest("[data-do]"); if (el && !["SELECT", "INPUT", "TEXTAREA"].includes(el.tagName)) fire(el, ev); });
document.addEventListener("change", ev => { const el = ev.target.closest("[data-do]"); if (el && ["SELECT", "INPUT", "TEXTAREA"].includes(el.tagName)) fire(el, ev); });

export function dialog({ title, body, save = "Save", wide, onSave, danger }) {
  const d = $("#dialog"); d.className = wide ? "wide" : "";
  put(d, html`<form method="dialog" novalidate><h2>${title}</h2>${body}<p class="err" role="alert"></p>
    <div class="actions"><button type="button" class="btn" data-close>Cancel</button><button class="btn ${danger ? "danger" : "main"}">${save}</button></div></form>`);
  $("[data-close]", d).onclick = () => d.close();
  $("form", d).onsubmit = async ev => {
    ev.preventDefault();
    const b = $("form .actions button:last-child", d); b.disabled = true;
    try { await onSave(formData($("form", d))); d.close(); } catch (e) { $(".err", d).textContent = e.message; } finally { b.disabled = false; }
  };
  d.showModal(); d.querySelector("input,select,textarea,.rich")?.focus();
}
export const formData = f => {
  const o = {};
  for (const el of f.querySelectorAll("[name]")) {
    if (el.type === "checkbox" && el.dataset.list !== undefined) { (o[el.name] ||= []); if (el.checked) o[el.name].push(el.value); }
    else if (el.type === "checkbox") o[el.name] = el.checked;
    else if (el.classList.contains("rich")) o[el.getAttribute("name")] = el.innerHTML;
    else o[el.name] = el.value;
  }
  return o;
};
export const field = (label, name, value, o = {}) => html`<label class="${o.full ? "full" : ""}"><span>${label}</span>${o.options
  ? html`<select name="${name}">${options(o.options, value, o.blank)}</select>` : o.area ? html`<textarea name="${name}">${value ?? ""}</textarea>`
  : html`<input name="${name}" type="${o.type || "text"}" value="${value ?? ""}" placeholder="${o.ph || ""}" ${o.list ? raw(`list="dl-${name}"`) : ""}>${o.list && html`<datalist id="dl-${name}">${o.list.map(x => html`<option value="${x}"></option>`)}</datalist>`}`}${o.hint && html`<div class="hint">${o.hint}</div>`}</label>`;
export const options = (list, now, blank) => html`${blank !== undefined && html`<option value="">${blank}</option>`}${list.map(x => html`<option ${x === now ? raw("selected") : ""}>${x}</option>`)}`;
export const checklist = (legend, name, all, chosen) => html`<fieldset class="full"><legend>${legend}</legend><div class="checks">${all.map(x =>
  html`<label><input type="checkbox" name="${name}" data-list value="${x}" ${chosen.includes(x) ? raw("checked") : ""}>${x}</label>`)}</div></fieldset>`;

document.addEventListener("submit", ev => ev.preventDefault());   // pages save through buttons, never by reloading

// Text editor
const TOOLS = [["bold", "B", "Bold"], ["italic", "I", "Italic"], ["h2", "Heading", "Heading"], ["p", "Text", "Normal text"], ["insertUnorderedList", "Bullets", "Bulleted list"], ["insertOrderedList", "Numbers", "Numbered list"], ["createLink", "Link", "Link"]];
export const editor = (name, value, hint) => html`<div class="editor"><div class="bar">${TOOLS.map(([c, l, t]) =>
  html`<button type="button" data-do="fmt" data-cmd="${c}" title="${t}" aria-label="${t}">${c === "bold" ? raw("<b>B</b>") : c === "italic" ? raw("<i>I</i>") : l}</button>`)}</div>
  <div class="rich" contenteditable="true" role="textbox" aria-multiline="true" aria-label="${hint}" name="${name}" data-hint="${hint}">${raw(value)}</div></div>`;
document.addEventListener("mousedown", ev => { if (ev.target.closest(".bar button")) ev.preventDefault(); });   // keep the selection
document.addEventListener("paste", ev => {          // paste as plain text, so formatting stays consistent
  if (!ev.target.closest?.(".rich")) return;
  ev.preventDefault(); document.execCommand("insertText", false, ev.clipboardData.getData("text/plain"));
});
on("fmt", el => {
  const box = el.closest(".editor").querySelector(".rich"), c = el.dataset.cmd;
  if (!box.contains(document.getSelection().anchorNode)) box.focus();
  document.execCommand("defaultParagraphSeparator", false, "p");
  if (c === "h2" || c === "p") document.execCommand("formatBlock", false, c);
  else if (c === "createLink") { const u = prompt("Web address"); if (u) document.execCommand(c, false, /^https?:/i.test(u) ? u : "https://" + u); }
  else document.execCommand(c);
});

// Formatting
export const day = s => { if (!s) return ""; const d = new Date(s.length > 10 ? s : s + "T00:00"); return d.toLocaleDateString("en-IN", { day: "numeric", month: "short" }); };
export function ago(s) {
  if (!s) return "never"; const m = Math.round((Date.now() - new Date(s)) / 6e4);
  return m < 2 ? "just now" : m < 90 ? `${m} minutes ago` : m < 2160 ? `${Math.round(m / 60)} hours ago` : `${Math.round(m / 1440)} days ago`;
}
export const monthName = m => new Date(m + "-01T00:00").toLocaleDateString("en-IN", { month: "short", year: "numeric" });
export function money(v, cur) {
  if (v === null || v === undefined || v === "") return "";
  v = Number(v); const f = x => String(Math.round(x * 100) / 100);
  if (cur === "INR") return v >= 1e7 ? `₹${f(v / 1e7)} Cr` : v >= 1e5 ? `₹${f(v / 1e5)} lakh` : `₹${v.toLocaleString("en-IN")}`;
  return v >= 1e9 ? `$${f(v / 1e9)}B` : v >= 1e6 ? `$${f(v / 1e6)}M` : v >= 1e3 ? `$${f(v / 1e3)}K` : `$${f(v)}`;
}
export function readMoney(t) {                       // "1.2 Cr", "45 lakh", "2.5M", "₹80,000"
  t = String(t).trim(); if (!t) return "";
  const m = t.replace(/[,₹$\s]|rs\.?|inr|usd/gi, "").match(/^(\d*\.?\d+)(crores?|cr|lakhs?|l|bn|b|mn|m|k)?$/i);
  if (!m) throw new Error(`Could not read "${t}". Write it like 1.2 Cr, 45 lakh or 2.5M`);
  const u = (m[2] || "").toLowerCase();
  return Number(m[1]) * (u.startsWith("cr") ? 1e7 : u.startsWith("l") ? 1e5 : u.startsWith("b") ? 1e9 : u.startsWith("m") ? 1e6 : u === "k" ? 1e3 : 1);
}
// Shows a link once, ready to copy
export function linkDialog(title, text, link) {
  dialog({ title, save: "Copy link", body: html`<p>${text}</p><div class="copy"><input readonly value="${link}" aria-label="Link"></div>`, onSave: async () => { const i = $("#dialog .copy input"); i.select(); try { await navigator.clipboard.writeText(link); } catch { document.execCommand("copy"); } toast("Link copied"); } });
}
export const team = () => S.data.people.map(p => p.name);
export const plural = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;
export const out = url => /^https?:/i.test(url || "") ? url : "#";
export const ext = (url, text) => html`<a href="${out(url)}" target="_blank" rel="noopener noreferrer">${text}</a>`;
