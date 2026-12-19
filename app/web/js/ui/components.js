import { h, icon, clear } from "../dom.js";
import { t } from "../i18n.js";
import { api, ApiError } from "../api.js";
import { inr, date } from "../format.js";

const TONE = { intimated: "info", surveyed: "info", assessed: "info", referred: "warn", approved: "ok", settled: "ok", rejected: "danger" };
const SHAPE = { intimated: "s-received", surveyed: "s-inspected", assessed: "s-assessed", referred: "s-review", approved: "s-approved", settled: "s-paid", rejected: "s-rejected" };

/** Status = shape + word + colour, never colour alone. Customers see plain words; staff see the system word. */
export function statusChip(status, audience = "customer") {
  return h("span", { class: "chip " + (TONE[status] || "neutral") }, icon(SHAPE[status] || "s-received"), t(`status.${audience}.${status}`));
}
const APPROVERS = { "claims executive": "role.claims_executive", "claims manager": "role.claims_manager" };
/** The approver's name as shown on screen (the server sends a plain phrase such as "claims manager"). */
export const approverName = (who) => (APPROVERS[who] ? t(APPROVERS[who]) : who);
export const roleChip = (role) => h("span", { class: "role" }, t(`role.${role}`));

export function skeleton(lines = 3) {
  const box = h("div", { role: "status", "aria-live": "polite" }, h("span", { class: "sr-only" }, t("common.loading")));
  for (let i = 0; i < lines; i++) box.append(h("span", { class: "skeleton" }));
  return box;
}
export function emptyState({ title, body, action }) {
  return h("div", { class: "empty" }, h("h2", {}, title), body ? h("p", {}, body) : null, action || null);
}
export function errorState(err, retry) {
  const msg = err instanceof ApiError && err.kind === "not_available" ? t("common.not_available") : t("common.error");
  return h("div", { class: "empty", role: "alert" }, h("h2", {}, msg),
    err && err.requestId ? h("p", { class: "small faint" }, `${t("common.request_id")}: `, h("span", { class: "mono" }, err.requestId)) : null,
    retry ? h("button", { class: "btn secondary", type: "button", onclick: retry }, t("common.retry")) : null);
}

export function kv(pairs) {
  const dl = h("dl", { class: "kv" });
  for (const [k, v] of pairs) if (v != null && v !== "") dl.append(h("dt", {}, k), h("dd", {}, v));
  return dl;
}

export function pager({ page, pageSize, total, onPage }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  return h("nav", { class: "pager", "aria-label": "Pages" },
    h("span", { class: "small muted" }, `${page} / ${pages}`),
    h("button", { class: "btn secondary sm", type: "button", disabled: page <= 1, onclick: () => onPage(page - 1) }, t("queue.prev")),
    h("button", { class: "btn secondary sm", type: "button", disabled: page >= pages, onclick: () => onPage(page + 1) }, t("queue.next")));
}

export function filterChip(label, onRemove) {
  return h("span", { class: "filter-chip" }, label, h("button", { type: "button", "aria-label": `${t("common.close")}: ${label}`, onclick: onRemove }, icon("i-close")));
}

const ORDER = ["intimated", "surveyed", "assessed", "approved", "settled"];
/** The recorded events, then the steps still to come (derived from the status, never invented dates). */
export function timeline(events, status) {
  const ol = h("ol", { class: "timeline" });
  for (const e of events) {
    ol.append(h("li", {}, h("span", { class: "dot" }), t(`timeline.${e.kind}`), e.amount != null ? ` ${inr(e.amount)}` : "",
      h("span", { class: "when" }, date(e.date))));
  }
  const done = new Set(events.map((e) => e.kind));
  if (status !== "rejected" && status !== "settled") {
    const next = ORDER.find((k) => !done.has(k) && !(k === "approved" && done.has("referred")));
    if (next) ol.append(h("li", { class: "pending" }, h("span", { class: "dot" }), t(`timeline.${next}`), h("span", { class: "when" }, t("timeline.next"))));
  }
  return ol;
}

let dlg;
/** Opens the clause or table-row text behind a citation, through the same access rules as the assistant. */
export async function clauseDialog(label) {
  if (!dlg) { dlg = h("dialog", { "aria-labelledby": "dlg-title" }); document.body.append(dlg); }
  const body = h("div", { class: "dlg-body" }, t("common.loading"));
  clear(dlg).append(h("div", { class: "dlg-head" }, h("h2", { id: "dlg-title", class: "grow" }, label),
    h("button", { class: "iconbtn", type: "button", "aria-label": t("common.close"), onclick: () => dlg.close() }, icon("i-close"))), body);
  dlg.showModal();
  try { const { data } = await api("/source", { query: { source: label } }); body.textContent = data.text; }
  catch (e) { body.textContent = t("common.not_available"); }
}
export function citeButton(label, text) {
  return h("button", { class: "link cite", type: "button", onclick: () => clauseDialog(label) }, text || label);
}

export function toast(msg) {
  const box = document.getElementById("toasts");
  if (!box) return;
  const el = h("div", { class: "toast", role: "status" }, msg);
  box.append(el);
  setTimeout(() => el.remove(), 4000);
}

/** The payout block: the amount, each line with the clause behind it, and "how this was worked out". Every figure arrives from the server. */
export function payoutBlock(p, authority) {
  const lineLabel = (l) => (l.key === "depreciation" ? t("payout.line.depreciation", { part: l.part, material: l.material, base: inr(l.base), rate: l.rate_pct }) : t(`payout.line.${l.key}`));
  const main = p.lines.filter((l) => l.key !== "depreciation");
  const rows = main.map((l) => h("tr", {}, h("td", {}, lineLabel(l), l.note ? h("div", { class: "xs muted" }, l.note) : null),
    h("td", { class: "r num" }, `${l.sign < 0 && l.amount ? "−" : ""}${inr(l.amount)}`),
    h("td", { class: "r cite" }, l.source ? citeButton(l.source, l.clause) : h("span", { class: "faint" }, l.clause))));
  const dep = p.lines.filter((l) => l.key === "depreciation");
  return h("div", { class: "payout" },
    h("div", { class: "total" }, h("div", {}, h("div", { class: "muted small" }, t("payout.payable")), h("div", { class: "amount-big num" }, inr(p.amount))),
      h("div", { class: "small muted" }, t("payout.version", { v: p.version.replace("v", "") }), p.ctl ? h("div", {}, h("span", { class: "chip warn" }, t("payout.ctl"))) : null)),
    h("div", { class: "table-wrap" }, h("table", {}, h("tbody", {}, rows, h("tr", { class: "sum" }, h("td", {}, t("payout.payable")), h("td", { class: "r num" }, inr(p.amount)),
      h("td", { class: "r cite" }, p.order_source ? citeButton(p.order_source, "clause C8") : null))))),
    p.notes.length || dep.length ? h("details", { class: "how" }, h("summary", {}, t("detail.how")),
      h("ul", { class: "small" }, dep.map((l) => h("li", {}, lineLabel(l), " = ", inr(l.amount), l.source ? [" · ", citeButton(l.source, l.clause)] : null)),
        p.notes.map((n) => h("li", {}, n)))) : null,
    authority ? h("div", { class: "authority" }, icon("i-lock"), h("div", {}, h("b", {}, t("detail.approver_by", { who: approverName(authority.who) })), h("div", { class: "muted" }, authority.basis),
      authority.sources.map((s) => h("span", {}, " ", citeButton(s))))) : null);
}
