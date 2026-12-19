import { h, clear } from "../../dom.js";
import { t } from "../../i18n.js";
import { api } from "../../api.js";
import { statTile, dataTable, emptyState } from "../../ui/components.js";
import { href } from "../../router.js";
import { adminPage, loadInto, when, usd, pct } from "./common.js";

/** The administrator home: service health, cost against the cap, request counts, alerts and the audit chain, all from the audit trail. */
export async function render(container) {
  const refresh = h("button", { class: "btn secondary", type: "button" }, t("admin.refresh"));
  const body = adminPage(container, "admin.overview.title", "admin.overview.subtitle", refresh);
  const draw = (b) => api("/admin/overview").then(({ data }) => {
    const u = data.usage, healthy = data.health.status === "ok", chain = data.chain;
    const verifyOut = h("div", { class: "small", role: "status" }, chain.ok ? t("admin.verified", { events: chain.events, files: chain.files }) : t("admin.break", { file: chain.first_break.file, seq: chain.first_break.seq, reason: chain.first_break.reason }));
    const verify = h("button", { class: "btn secondary sm", type: "button", onclick: async () => {
      verify.disabled = true; verifyOut.textContent = t("admin.verifying");
      try { const { data: v } = await api("/audit/verify"); verifyOut.textContent = v.ok ? t("admin.verified", { events: v.events, files: v.files }) : t("admin.break", { file: v.first_break.file, seq: v.first_break.seq, reason: v.first_break.reason }); }
      finally { verify.disabled = false; }
    } }, t("admin.verify_now"));
    const routes = Object.entries(u.by_route).sort((a, c) => c[1].requests - a[1].requests).map(([k, v]) => [k, String(v.requests), String(v.model_calls), usd(v.cost_usd)]);
    const roles = Object.entries(u.by_role).map(([k, v]) => [k === "unknown" ? "—" : t(`role.${k}`) || k, String(v.requests), String(v.refused), usd(v.cost_usd)]);
    clear(b).append(
      h("p", { class: "xs faint" }, t("admin.generated", { time: when(data.generated_at) })),
      h("div", { class: "stat-grid" },
        statTile(t("admin.tile.service"), healthy ? t("admin.healthy") : t("admin.degraded"), `${data.register.commit_id} · ${data.register.fingerprint}`, healthy ? "ok" : "warn"),
        statTile(t("admin.tile.cost"), usd(u.cost_usd), t("admin.cost_of_cap", { spend: usd(u.cap.spend_usd), cap: usd(u.cap.cap_usd) })),
        statTile(t("admin.tile.requests"), String(u.requests), t("admin.answered_n", { n: u.answered })),
        statTile(t("admin.tile.refused"), String(u.refused), u.requests ? pct(u.refused / u.requests) : ""),
        statTile(t("admin.tile.rules_only"), pct(u.rules_only_share), null),
        statTile(t("admin.tile.model_calls"), String(u.model_calls), `${u.tokens_in} / ${u.tokens_out}`),
        statTile(t("admin.tile.alerts"), String(data.alerts.count), null, data.alerts.count ? "warn" : "")),
      h("section", { class: "card" }, h("div", { class: "card-head" }, h("h2", {}, t("admin.tile.chain")), h("span", { class: "spacer" }), verify), verifyOut),
      h("section", { class: "card" }, h("h2", {}, t("admin.recent_alerts")), data.alerts.recent.length
        ? dataTable([{ label: t("admin.col.time") }, { label: t("admin.col.alert") }, { label: t("admin.col.count"), right: true }], data.alerts.recent.map((a) => [when(a.ts), a.alert_type, String(a.count ?? "")]))
        : h("p", { class: "muted" }, t("admin.no_alerts"))),
      h("div", { class: "cols-2" },
        h("section", {}, h("h2", { class: "small muted" }, t("admin.by_route")), routes.length ? dataTable([{ label: t("admin.col.route") }, { label: t("admin.col.requests"), right: true }, { label: t("admin.col.model_calls"), right: true }, { label: t("admin.col.cost"), right: true }], routes) : emptyState({ title: t("admin.no_data") })),
        h("section", {}, h("h2", { class: "small muted" }, t("admin.by_role")), roles.length ? dataTable([{ label: t("admin.col.role") }, { label: t("admin.col.requests"), right: true }, { label: t("admin.col.refused"), right: true }, { label: t("admin.col.cost"), right: true }], roles) : emptyState({ title: t("admin.no_data") }))),
      h("p", {}, h("a", { href: "/admin/audit" }, t("admin.open_classic"))));
  });
  refresh.addEventListener("click", () => loadInto(body, draw));
  await loadInto(body, draw);
}
