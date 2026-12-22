// Navigation and page loading
import { S, html, put, api, $, raw, toast, on } from "./lib.js";
import { today, sourcing, pipeline } from "./sourcing.js";
import { company, load } from "./company.js";
import { research, playbook, loadGuide, portfolioPage, settings } from "./research.js";

const PAGES = { today: ["Today", today], sourcing: ["Startups", sourcing], pipeline: ["Pipeline", pipeline], research: ["Research", research], portfolio: ["Portfolio", portfolioPage], playbook: ["Playbook", playbook], settings: ["Settings", settings] };
const where = () => location.hash.replace(/^#\//, "").split("/");
export const go = to => { location.hash = "#/" + to; };

export function render() {
  const [page, id, tab] = where(), D = S.data, now = page === "company" ? "pipeline" : page || "today";
  const count = { sourcing: D.deals.filter(d => d.new && !d.hidden).length, pipeline: D.companies.filter(c => !["Passed", "Invested"].includes(c.pipeline)).length, portfolio: D.portfolio.length };
  put($("#rail"), html`<a class="brand" href="#/today">vcbench</a><nav aria-label="Main">${Object.entries(PAGES).map(([k, [t]]) => html`<a href="#/${k}" ${k === now ? raw('aria-current="page"') : ""}>${t}${count[k] > 0 && html`<span class="count" title="${k === "sourcing" ? "New since your last visit" : "Companies"}">${count[k]}</span>`}</a>`)}</nav>
    <div class="foot">${D.me ? html`${D.me.name}<button class="link" data-do="sign-out">Sign out</button>` : D.settings.firm}${!D.team && html`<button class="link" data-do="quit">Close portal</button>`}</div>`);
  const view = page === "company" ? company(tab) : (PAGES[page] || PAGES.today)[1]();
  put($("#main"), html`${D.demo && html`<p class="sample">Sample data. Every company, person and number here is invented.</p>`}${view}`);
  document.title = `${page === "company" ? $("#main h1").textContent : (PAGES[page] || PAGES.today)[0]} | vcbench`;
}
export async function reload() {
  S.data = await api("bootstrap");
  const [page, id] = where();
  if (page === "company") await load(Number(id));
  if (page === "playbook") await loadGuide();
  render();
}
on("quit", async () => { await api("quit", {}); clearInterval(pulsing); document.body.innerHTML = `<main><h1>The portal is closed</h1><p>Your work is saved. Open it again from the vcbench folder. You can close this tab.</p></main>`; });
on("sign-out", async () => { await api("logout", {}); location.href = "/"; });
let last = "";
async function navigate() {
  const h = location.hash;
  try { await reload(); if (h !== last) { window.scrollTo(0, 0); if (last) $("#main").focus({ preventScroll: true }); } last = h; }
  catch (e) { if (S.data && where()[0] === "company") { go("pipeline"); toast(e.message, true); } else put($("#main"), html`<p class="banner bad">${e.message}</p>`); }
}
// The server fetches news by itself. When something new has arrived, show it, unless someone is typing.
async function pulse() {
  try {
    const p = await api("pulse"), typing = $("#dialog").open || document.activeElement?.matches("input,textarea,select,.rich") || $(".editor");
    if (S.data && p.at && p.at !== S.data.last_refresh?.at && !p.running && !typing && !["company", "settings"].includes(where()[0])) await reload();
    const b = $("#main [data-do=refresh]"); if (b && p.running) b.textContent = p.message;
  } catch { /* the next action will say if the portal has stopped */ }
}
const pulsing = setInterval(pulse, 15000); setTimeout(pulse, 2500);
window.addEventListener("hashchange", navigate);
navigate();
