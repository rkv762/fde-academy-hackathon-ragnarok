import { h, clear } from "../../dom.js";
import { t } from "../../i18n.js";
import { api } from "../../api.js";
import { dataTable, emptyState, kv } from "../../ui/components.js";
import { go, href } from "../../router.js";
import { adminPage, loadInto } from "./common.js";
import { eventRows, EVENT_COLS } from "./trail.js";

/** One request's ordered trail, and the lookup of a known person's requests by their pseudonymous hash (the id never reaches the audit trail). */
export async function render(container, { query }) {
  const rid = h("input", { class: "input", id: "tr-id", value: query.id || "", maxlength: 64, placeholder: "e.g. 3f2a…" });
  const uid = h("input", { class: "input", id: "tr-uid", value: "", maxlength: 64, autocomplete: "off" });
  const forms = h("div", { class: "cols-2" },
    h("form", { class: "card", onsubmit: (e) => { e.preventDefault(); go("/admin/trace", { id: rid.value.trim() || null }); } }, h("div", { class: "field" }, h("label", { for: "tr-id" }, t("admin.trace.request_id")), rid), h("button", { class: "btn", type: "submit" }, t("admin.trace.show"))),
    h("form", { class: "card", onsubmit: async (e) => { e.preventDefault(); const out = document.getElementById("tr-callers"); clear(out).append(h("span", { class: "muted" }, t("common.loading")));
      try { const { data } = await api("/audit/caller", { query: { user_id: uid.value.trim() } });
        clear(out).append(kv([[t("admin.trace.caller_hash"), h("span", { class: "mono" }, data.caller_hash)]]), data.requests.length ? h("ul", {}, data.requests.map((r) => h("li", {}, h("a", { class: "mono", href: href("/admin/trace", { id: r }) }, r)))) : h("p", { class: "muted" }, t("admin.trace.no_requests")));
      } catch { clear(out).append(h("span", { class: "alert err" }, t("common.error"))); } uid.value = ""; } },
      h("div", { class: "field" }, h("label", { for: "tr-uid" }, t("admin.trace.user_id")), uid), h("p", { class: "hint" }, t("admin.trace.hash_note")), h("button", { class: "btn secondary", type: "submit" }, t("admin.trace.lookup")), h("div", { id: "tr-callers", "aria-live": "polite" })));
  const body = adminPage(container, "admin.trace.title", "admin.trace.subtitle");
  body.before(forms);
  if (!query.id) return clear(body);
  await loadInto(body, async (b) => {
    const { data } = await api(`/audit/requests/${encodeURIComponent(query.id)}`);
    clear(b).append(data.events.length ? dataTable(EVENT_COLS(), eventRows(data.events)) : emptyState({ title: t("admin.trace.none") }));
  });
}
