// Sign in, or create an account from an invite link
import { html, put, $, api, field, formData } from "./lib.js";
const token = location.pathname.startsWith("/join/") ? location.pathname.slice(6) : "";
const show = (title, intro, body, button) => put($("#main"), html`<form class="stack gate"><div><h1>${title}</h1><p class="soft">${intro}</p></div>${body}<p class="err" role="alert"></p>${button && html`<button class="btn main">${button}</button>`}</form>`);
const send = path => {
  $("form").onsubmit = async ev => {
    ev.preventDefault(); const b = $("form button"), f = formData($("form")); b.disabled = true;
    try { if ("again" in f && f.password !== f.again) throw new Error("The two passwords are different"); await api(path, f); location.href = "/"; }
    catch (e) { $(".err").textContent = e.message; b.disabled = false; }
  };
  $("input").focus();
};
const pass = html`${field("Password", "password", "", { type: "password", hint: "At least 10 characters. A short sentence works well." })}${field("Password again", "again", "", { type: "password" })}`;
if (!token) { show("Sign in", "Your firm's deal and research portal.", html`${field("Email", "email", "", { type: "email" })}${field("Password", "password", "", { type: "password" })}<p class="soft small">Forgot it? Ask a partner for a reset link.</p>`, "Sign in"); send("login"); }
else try {
  const i = await api("join/" + token);
  if (i.name) show(`New password for ${i.name}`, i.email, pass, "Save password");
  else show("Create your account", `You are joining as ${/^[AEIOU]/.test(i.role) ? "an" : "a"} ${i.role.toLowerCase()}.`, html`${field("Your name", "name", "")}${field("Email", "email", "", { type: "email" })}${pass}`, "Create account");
  send("join/" + token);
} catch (e) { show("This link does not work", e.message, "", ""); }
