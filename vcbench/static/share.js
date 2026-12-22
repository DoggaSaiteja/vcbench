// What a founder or an outside expert sees. It holds only what was chosen for them.
import { html, put, $, api, formData, toast } from "./lib.js";
const token = location.pathname.split("/")[2], date = s => new Date(s.length > 10 ? s : s + "T00:00").toLocaleDateString("en-IN", { day: "numeric", month: "long" });
let D, dirty = false;
function draw() {
  const F = D.kind === "founder", n = D.questions.length;
  put($("#main"), html`<div class="wide"><header class="sharehead"><p class="soft">${D.firm}</p><h1>${F ? `Questions for ${D.company}` : `Your view on ${D.company}`}</h1>${D.one_liner && html`<p>${D.one_liner}</p>`}
    <p>${D.name}, ${F ? `these are the ${n} questions left before the next step. Short answers are fine, and "we don't know yet" is a good answer. You can stop and come back.` : "thank you for your time. Please be blunt: a clear no helps as much as a yes."}</p>${D.message && html`<blockquote>${D.message}</blockquote>`}
    ${F && D.reply_by && html`<p class="banner" style="margin:12px 0 0"><b>${D.firm} will reply by ${date(D.reply_by)}</b>, whatever the answer is.</p>`}</header>
    <form class="stack">${!F && html`<label class="panel pad"><span>Do you have any link to this company or its competitors?</span><div class="hint" style="margin-bottom:8px">Shares, a job, family, advice given. Write "none" if there is none.</div><textarea name="conflict">${D.conflict}</textarea></label>`}
    ${D.questions.map((q, i) => html`<label class="panel pad"><span>${i + 1}. ${q}</span><textarea name="q${i}" rows="4">${D.answers[q] || ""}</textarea></label>`)}
    <p class="err" role="alert"></p><div class="actions"><button type="button" class="btn main" data-send="1">${D.sent ? "Send changes" : "Send answers"}</button><button type="button" class="btn" data-send="">Save and finish later</button>${D.sent && html`<span class="soft">Sent ${date(D.sent)}. You can still change your answers.</span>`}</div>
    <p class="soft small">Only ${D.firm[0].toLowerCase() === "t" && D.firm.startsWith("The ") ? "the" + D.firm.slice(3) : D.firm} can read your answers. This link stops working on ${date(D.expires)}. Please do not share passwords or bank details here.</p></form></div>`);
}
const save = async send => {
  const f = formData($("form")), answers = Object.fromEntries(D.questions.map((q, i) => [q, f["q" + i]]));
  const r = await api("s/" + token, { answers, conflict: f.conflict || "", send }); D = { ...D, answers, conflict: f.conflict || "", sent: r.sent }; dirty = false;
};
document.addEventListener("input", () => { dirty = true; });
document.addEventListener("click", async ev => {
  const b = ev.target.closest("[data-send]"); if (!b) return; b.disabled = true;
  try { await save(!!b.dataset.send); draw(); toast(b.dataset.send ? "Sent. Thank you." : "Saved. Open the same link to continue."); window.scrollTo(0, 0); } catch (e) { $(".err").textContent = e.message; b.disabled = false; }
});
setInterval(() => { if (dirty && !D.sent) save(false).catch(() => {}); }, 20000);
try { D = await api("s/" + token); document.title = `${D.company} | ${D.firm}`; draw(); }
catch (e) { put($("#main"), html`<div class="panel pad gate"><h1>This link does not work</h1><p>${e.message}</p></div>`); }
