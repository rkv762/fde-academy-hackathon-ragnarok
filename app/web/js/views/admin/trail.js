import { h, clear } from "../../dom.js";
import { t } from "../../i18n.js";
import { api } from "../../api.js";
import { dataTable, emptyState } from "../../ui/components.js";
import { go, href } from "../../router.js";
import { adminPage, loadInto, when } from "./common.js";

export const EVENT_TYPES = ["request.received", "request.rejected", "guard.flag", "auth.decision", "action.refused", "route.chosen", "tool.call", "retrieval.run", "calc.run", "cache.lookup",
  "model.call", "budget.event", "validation.result", "response.sent", "view.read", "claim.decision", "admin.access", "system.config", "ingest.run", "security.alert", "chain.anchor", "credential.check", "account.action"];

export function eventRows(events) {
  return events.map((e) => {
    const info = { ...(e.detail || {}) };
    if (e.resource_ref && info.ref === undefined) info.ref = e.resource_ref;
    return [String(e.seq), when(e.ts), e.type, e.outcome || "", e.reason_code || "", h("span", { class: "evt-detail" }, JSON.stringify(info).slice(0, 160)),
      e.request_id ? h("a", { href: href("/admin/trace", { id: e.request_id }) }, e.request_id.slice(0, 8)) : ""];
  });
}
export const EVENT_COLS = () => [{ label: t("admin.col.seq"), right: true }, { label: t("admin.col.time") }, { label: t("admin.col.type") }, { label: t("admin.col.outcome") }, { label: t("admin.col.reason") }, { label: t("admin.col.detail") }, { label: t("admin.trail.request") }];

export async function render(container, { query }) {
  const type = h("select", { class: "input", id: "t-type" }, h("option", { value: "" }, t("queue.all")), EVENT_TYPES.map((x) => h("option", { value: x, selected: x === query.type }, x)));
  const caller = h("input", { class: "input", id: "t-caller", value: query.caller_hash || "", placeholder: "…", maxlength: 64 });
  const form = h("form", { class: "card filters", onsubmit: (e) => { e.preventDefault(); go("/admin/trail", { type: type.value || null, caller_hash: caller.value.trim() || null }); } },
    h("div", { class: "field" }, h("label", { for: "t-type" }, t("admin.trail.type")), type), h("div", { class: "field" }, h("label", { for: "t-caller" }, t("admin.trail.caller")), caller),
    h("button", { class: "btn", type: "submit" }, t("admin.trail.apply")));
  const body = adminPage(container, "admin.trail.title", "admin.trail.subtitle");
  body.before(form);
  await loadInto(body, async (b) => {
    const { data } = await api("/audit/events", { query: { type: query.type, caller_hash: query.caller_hash, limit: 200 } });
    clear(b).append(data.events.length ? [h("p", { class: "small muted", role: "status" }, t("admin.trail.limit", { n: data.events.length })), dataTable(EVENT_COLS(), eventRows(data.events))]
      : emptyState({ title: t("admin.trail.empty") }));
  });
}
