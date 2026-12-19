import { h, clear } from "../../dom.js";
import { t } from "../../i18n.js";
import { api } from "../../api.js";
import { dataTable, emptyState } from "../../ui/components.js";
import { adminPage, loadInto, when } from "./common.js";

export async function render(container) {
  const body = adminPage(container, "admin.alerts.title", "admin.alerts.subtitle");
  await loadInto(body, async (b) => {
    const { data } = await api("/audit/events", { query: { type: "security.alert", limit: 100 } });
    const rows = data.events.slice().reverse().map((e) => [when(e.ts), e.detail.alert_type || e.detail.kind || "", String(e.detail.count ?? ""), e.reason_code || ""]);
    clear(b).append(rows.length ? dataTable([{ label: t("admin.col.time") }, { label: t("admin.col.alert") }, { label: t("admin.col.count"), right: true }, { label: t("admin.col.reason") }], rows) : emptyState({ title: t("admin.no_alerts") }));
  });
}
