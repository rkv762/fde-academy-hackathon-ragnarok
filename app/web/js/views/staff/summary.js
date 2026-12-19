import { h, clear } from "../../dom.js";
import { t } from "../../i18n.js";
import { api } from "../../api.js";
import { href } from "../../router.js";
import { skeleton, errorState, barList, statTile, dataTable, emptyState } from "../../ui/components.js";

const TONE = { intimated: "info", surveyed: "info", assessed: "info", referred: "warn", approved: "ok", settled: "ok", rejected: "danger" };
const AGE_TONE = { "0-2": "ok", "3-7": "warn", "8+": "danger" };

/** The manager's portfolio summary. Every count is a role-scoped database count from the server; each bar is a link into the filtered queue. */
export async function render(container) {
  const body = h("div", {}, skeleton(6));
  clear(container).append(h("div", { class: "page" }, h("div", { class: "page-head" }, h("div", {}, h("h1", { id: "page-h" }, t("summary.title")), h("p", { class: "muted" }, t("summary.subtitle")))), body,
    h("p", { class: "staff-note" }, t("staff.footer"))));
  const load = async () => {
    clear(body).append(skeleton(6));
    try {
      const { data } = await api("/view/summary");
      const total = Object.values(data.by_status).reduce((a, b) => a + b, 0);
      const waiting = data.by_status.referred || 0;
      const statuses = Object.entries(data.by_status).map(([k, n]) => ({ key: k, label: t(`status.staff.${k}`), count: n, tone: TONE[k] }));
      const cities = Object.entries(data.by_city).map(([k, n]) => ({ key: k, label: k, count: n }));
      const ages = Object.entries(data.referred_by_age).map(([k, n]) => ({ key: k, label: t(`summary.age.${k}`), count: n, tone: AGE_TONE[k] }));
      if (!total) return clear(body).append(emptyState({ title: t("summary.none") }));
      const chart = (title, items, hrefFor, tone) => h("section", { class: "card", "aria-label": title }, h("h2", {}, title), barList(items, { tone, hrefFor }),
        h("details", { class: "how" }, h("summary", {}, t("summary.table")), dataTable([{ label: title }, { label: t("summary.count"), right: true }], items.map((i) => [i.label, String(i.count)]))));
      clear(body).append(
        h("div", { class: "stat-grid" }, statTile(t("summary.total"), String(total)), statTile(t("summary.waiting"), String(waiting), null, waiting ? "warn" : ""),
          h("a", { class: "stat", href: href("/waiting") }, h("div", { class: "label" }, t("summary.open_waiting")), h("div", { class: "value" }, "→"))),
        h("div", { class: "cols-2" }, chart(t("summary.by_status"), statuses, (i) => href("/queue", { status: i.key })),
          chart(t("summary.by_city"), cities, (i) => href("/queue", { city: i.key }))),
        h("section", { class: "card" }, h("h2", {}, t("summary.referred_age")), barList(ages, { hrefFor: () => href("/waiting", { sort: "oldest" }) }), h("p", { class: "xs faint" }, t("summary.basis"))));
    } catch (e) { clear(body).append(errorState(e, load)); }
  };
  await load();
}
