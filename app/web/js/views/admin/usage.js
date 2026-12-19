import { h, clear } from "../../dom.js";
import { t } from "../../i18n.js";
import { api } from "../../api.js";
import { statTile, dataTable, emptyState } from "../../ui/components.js";
import { adminPage, loadInto, usd, pct } from "./common.js";

export async function render(container, { query }) {
  const day = h("input", { class: "input", id: "u-day", type: "date", value: query.day || "" });
  const form = h("form", { class: "row no-print", onsubmit: (e) => { e.preventDefault(); location.hash = `#/admin/usage${day.value ? "?day=" + day.value : ""}`; } },
    h("label", { class: "small", for: "u-day" }, t("admin.usage.day")), day, h("button", { class: "btn secondary sm", type: "submit" }, t("admin.trail.apply")));
  const body = adminPage(container, "admin.usage.title", "admin.usage.subtitle", form);
  await loadInto(body, async (b) => {
    const { data: u } = await api("/audit/usage", { query: { day: query.day } });
    const models = Object.entries(u.by_model).map(([k, v]) => [k, String(v.calls), String(v.tokens_in), String(v.tokens_out), usd(v.cost_usd), v.mean_latency_ms == null ? "—" : String(v.mean_latency_ms), String(v.errors), String(v.timeouts)]);
    const routes = Object.entries(u.by_route).map(([k, v]) => [k, String(v.requests), String(v.model_calls), usd(v.cost_usd)]);
    clear(b).append(h("p", { class: "xs faint" }, u.day),
      h("div", { class: "stat-grid" }, statTile(t("admin.tile.requests"), String(u.requests), `${t("admin.usage.answered")}: ${u.answered}`), statTile(t("admin.tile.refused"), String(u.refused)),
        statTile(t("admin.tile.rules_only"), pct(u.rules_only_share)), statTile(t("admin.tile.model_calls"), String(u.model_calls), `${t("admin.usage.tokens")}: ${u.tokens_in} / ${u.tokens_out}`),
        statTile(t("admin.tile.cost"), usd(u.cost_usd), t("admin.cost_of_cap", { spend: usd(u.cap.spend_usd), cap: usd(u.cap.cap_usd) })), statTile(t("admin.usage.per_answer"), usd(u.cost_per_answer_usd)),
        statTile(t("admin.usage.reported"), usd(u.cost_reported_usd)), statTile(t("admin.usage.estimated"), usd(u.cost_estimated_usd)),
        statTile(t("admin.usage.fallbacks"), String(u.fallback_count)), statTile(t("admin.usage.limit"), String(u.limit_reached_count)), statTile(t("admin.usage.cap_left"), usd(u.cap.remaining_usd))),
      h("h2", { class: "small muted" }, t("admin.by_model")),
      models.length ? dataTable([{ label: t("admin.col.model") }, { label: t("admin.col.requests"), right: true }, { label: t("admin.col.tokens_in"), right: true }, { label: t("admin.col.tokens_out"), right: true },
        { label: t("admin.col.cost"), right: true }, { label: t("admin.col.latency"), right: true }, { label: t("admin.col.errors"), right: true }, { label: t("admin.col.timeouts"), right: true }], models) : emptyState({ title: t("admin.reg.no_models") }),
      h("h2", { class: "small muted" }, t("admin.by_route")),
      routes.length ? dataTable([{ label: t("admin.col.route") }, { label: t("admin.col.requests"), right: true }, { label: t("admin.col.model_calls"), right: true }, { label: t("admin.col.cost"), right: true }], routes) : emptyState({ title: t("admin.no_data") }));
  });
}
