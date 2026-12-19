"use strict";
// Administrator audit view. The token is sent as a Bearer header. It comes from the box below if one is pasted, otherwise from the
// signed-in session of this tab (read only: this page never writes or stores a token).
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function sessionToken() {
  try { return sessionStorage.getItem("lanesure.session") || ""; } catch (e) { return ""; }
}
async function api(path) {
  const token = $("token").value.trim() || sessionToken();
  if (!token) { $("msg").textContent = "Sign in as an administrator on the main page first, or paste an administrator token."; throw new Error("no token"); }
  const r = await fetch(path, { headers: { Authorization: "Bearer " + token }, cache: "no-store" });
  if (r.status === 401) { $("msg").innerHTML = '<span class="bad">Not authorised. Sign in again as an administrator, or paste a valid administrator token.</span>'; throw new Error("401"); }
  if (!r.ok) { $("msg").innerHTML = '<span class="bad">The server returned ' + esc(r.status) + ".</span>"; throw new Error(String(r.status)); }
  $("msg").textContent = "";
  return r.json();
}
function table(rows, cols) {
  if (!rows.length) return '<p class="muted">Nothing to show.</p>';
  return "<table><tr>" + cols.map((c) => "<th>" + esc(c) + "</th>").join("") + "</tr>" +
    rows.map((r) => "<tr>" + cols.map((c) => "<td>" + esc(typeof r[c] === "object" ? JSON.stringify(r[c]) : r[c]) + "</td>").join("") + "</tr>").join("") + "</table>";
}
const on = (id, fn) => $(id).addEventListener("click", () => fn().catch(() => {}));

on("verify", async () => {
  const v = await api("/audit/verify");
  $("verifyOut").innerHTML = v.ok ? '<span class="ok">Chain verified</span> ' + esc(v.events) + " events in " + esc(v.files) + " file(s)"
    : '<span class="bad">Break found</span> ' + esc(JSON.stringify(v.first_break));
});
on("trace", async () => {
  const id = $("rid").value.trim();
  const t = await api("/audit/requests/" + encodeURIComponent(id));
  const rows = t.events.map((e) => ({ seq: e.seq, time: e.ts.slice(11, 23), type: e.type, outcome: e.outcome, reason: e.reason_code, detail: e.detail }));
  $("traceTable").innerHTML = table(rows, ["seq", "time", "type", "outcome", "reason", "detail"]).replace(/^<table>|<\/table>$/g, "");
});
on("usage", async () => {
  const u = await api("/audit/usage");
  const head = [["Requests", u.requests], ["Answered", u.answered], ["Refused", u.refused], ["Rules-only share", u.rules_only_share],
    ["Model calls", u.model_calls], ["Tokens in / out", u.tokens_in + " / " + u.tokens_out], ["Cost (USD)", u.cost_usd],
    ["Reported / estimated (USD)", u.cost_reported_usd + " / " + u.cost_estimated_usd], ["Cost per answer (USD)", u.cost_per_answer_usd],
    ["Spend of cap (USD)", u.cap.spend_usd + " of " + u.cap.cap_usd], ["Fallbacks", u.fallback_count], ["Limit reached", u.limit_reached_count]]
    .map(([k, v]) => ({ figure: k, value: v ?? "not measured yet" }));
  const m = Object.entries(u.by_model).map(([k, v]) => ({ model: k, ...v }));
  const r = Object.entries(u.by_route).map(([k, v]) => ({ route: k, ...v }));
  const q = Object.entries(u.by_role).map(([k, v]) => ({ role: k, ...v }));
  $("usageOut").innerHTML = table(head, ["figure", "value"]) + "<h2>By model</h2>" + table(m, ["model", "calls", "tokens_in", "tokens_out", "cost_usd", "mean_latency_ms", "errors", "timeouts"]) +
    "<h2>By route</h2>" + table(r, ["route", "requests", "model_calls", "cost_usd"]) + "<h2>By role</h2>" + table(q, ["role", "requests", "refused", "cost_usd"]);
});
on("register", async () => {
  const g = await api("/audit/register");
  $("registerOut").innerHTML = "<p>Fingerprint <code>" + esc(g.config_fingerprint) + "</code>, as-of " + esc(g.as_of_date) + ", data <code>" + esc(g.data_version) +
    "</code>, commit <code>" + esc(g.commit_id) + "</code></p><h2>Models</h2>" + table(g.models, ["id", "provider", "role_in_chain"]) +
    "<h2>Prompts</h2>" + table(g.prompts, ["id", "version", "hash", "purpose"]);
});
on("alerts", async () => {
  const a = await api("/audit/events?type=security.alert&limit=100");
  $("registerOut").innerHTML = "<h2>Alerts</h2>" + table(a.events.map((e) => ({ time: e.ts, ...e.detail, reason: e.reason_code })), ["time", "alert_type", "count", "window", "reason"]);
});
on("caller", async () => {
  const c = await api("/audit/caller?user_id=" + encodeURIComponent($("uid").value.trim()));
  $("callerOut").innerHTML = "<p>Caller hash <code>" + esc(c.caller_hash) + "</code>: " + c.requests.length + " request(s). Open one in the trace box above.</p>" +
    c.requests.map((r) => "<div><code>" + esc(r) + "</code></div>").join("");
});
on("logs", async () => { $("logsOut").textContent = (await api("/logs?limit=200")).lines.join("\n"); });
