import { h, clear, icon } from "../../dom.js";
import { t } from "../../i18n.js";
import { api } from "../../api.js";
import { current } from "../../auth.js";
import { inr, date } from "../../format.js";
import { href, go } from "../../router.js";
import { statusChip, skeleton, emptyState, errorState, pager, filterChip, approverName } from "../../ui/components.js";

const STATUSES = ["intimated", "surveyed", "assessed", "referred", "approved", "settled", "rejected"];
const CITIES = ["Ahmedabad", "Bengaluru", "Chennai", "Coimbatore", "Delhi", "Goa", "Gurugram", "Hyderabad", "Jaipur", "Kolhapur", "Kolkata", "Lucknow", "Mumbai", "Mysuru", "Nagpur", "Nashik", "Noida", "Pune", "Sangli", "Satara", "Thane"];
const SORTS = ["updated", "loss_date", "amount", "status"];

/** The claims queue for executives and managers; `waiting` is the manager's "waiting for a manager" view. All filtering, sorting and paging happens on the server. */
export function makeQueue(waiting) {
  return async function render(container, { query }) {
    const manager = current().role === "claims_manager";
    const q = { page: 1, sort: waiting ? "oldest" : "updated", ...query };
    const results = h("div", {}, skeleton(5));
    const field = (label, control) => h("div", { class: "field" }, h("label", { for: control.id }, label), control);
    const sel = (id, opts, val, labelFn) => h("select", { class: "input", id }, h("option", { value: "" }, t("queue.all")), opts.map((o) => h("option", { value: o, selected: o === val }, labelFn ? labelFn(o) : o)));
    const f = {
      q: h("input", { class: "input", id: "f-q", type: "search", value: q.q || "", maxlength: 24, placeholder: "CL-26-…" }),
      status: sel("f-status", STATUSES, q.status, (s) => t(`status.staff.${s}`)), city: sel("f-city", CITIES, q.city),
      garage: h("input", { class: "input", id: "f-garage", value: q.garage || "", maxlength: 8, placeholder: "G-114" }),
      from: h("input", { class: "input", id: "f-from", type: "date", value: q.from || "" }), to: h("input", { class: "input", id: "f-to", type: "date", value: q.to || "" }),
      sort: h("select", { class: "input", id: "f-sort" }, (waiting ? ["oldest", "amount", "loss_date"] : SORTS).map((s) => h("option", { value: s, selected: s === q.sort }, t(`queue.sort.${s}`)))),
    };
    const apply = (e) => { e && e.preventDefault(); go(waiting ? "/waiting" : "/queue", { q: f.q.value.trim() || null, status: waiting ? null : f.status.value || null, city: f.city.value || null,
      garage: f.garage.value.trim().toUpperCase() || null, from: f.from.value || null, to: f.to.value || null, sort: f.sort.value }); };
    const chips = h("div", { class: "active-filters", "aria-label": t("queue.filtered_by") });
    for (const [k, label] of [["q", q.q], ["status", q.status && t(`status.staff.${q.status}`)], ["city", q.city], ["garage", q.garage], ["from", q.from && `≥ ${q.from}`], ["to", q.to && `≤ ${q.to}`]]) {
      if (label && !(waiting && k === "status")) chips.append(filterChip(label, () => go(waiting ? "/waiting" : "/queue", { ...query, [k]: null, page: null })));
    }
    if (chips.children.length) chips.append(h("button", { class: "btn ghost sm", type: "button", onclick: () => go(waiting ? "/waiting" : "/queue", {}) }, t("queue.clear")));
    const filters = h("form", { class: "card", onsubmit: apply }, h("div", { class: "filters" },
      field(t("queue.search"), f.q), waiting ? null : field(t("queue.status"), f.status), field(t("queue.city"), f.city), field(t("queue.garage"), f.garage),
      field(t("queue.from"), f.from), field(t("queue.to"), f.to), field(t("queue.sort"), f.sort), h("button", { class: "btn", type: "submit" }, t("queue.apply"))));
    clear(container).append(h("div", { class: "page" }, h("div", { class: "page-head" }, h("div", {}, h("h1", { id: "page-h" }, waiting ? t("queue.waiting_title") : t("queue.title")), h("p", { class: "muted" }, t("queue.subtitle")))),
      filters, chips, results, h("p", { class: "staff-note" }, t("staff.footer"))));

    const load = async () => {
      clear(results).append(skeleton(5));
      try {
        const { data } = await api(waiting ? "/view/waiting" : "/view/claims", { query: { q: q.q, status: q.status, city: q.city, garage: q.garage, from: q.from, to: q.to, sort: q.sort, page: q.page, page_size: 25 } });
        if (!data.items.length) return clear(results).append(emptyState({ title: t("queue.empty.title"), body: t("queue.empty.body") }));
        const from = (data.page - 1) * data.page_size + 1, to = from + data.items.length - 1;
        const cols = ["claims.col.claim", "claims.col.status", "claims.col.city", "claims.col.loss", "claims.col.amount", "claims.col.approver", "claims.col.updated"];
        clear(results).append(h("p", { class: "small muted", role: "status" }, t("queue.count", { from, to, total: data.total })),
          h("div", { class: "card table-wrap" }, h("table", { class: "table" }, h("caption", { class: "sr-only" }, t("queue.title")),
            h("thead", {}, h("tr", {}, cols.map((c, i) => h("th", { scope: "col", class: i === 4 ? "r" : "" }, t(c))))),
            h("tbody", {}, data.items.map((c) => h("tr", {}, h("td", { "data-label": t("claims.col.claim") }, h("a", { class: "claimlink", href: href("/claims/" + c.claim_no) }, c.claim_no), manager && c.flagged ? h("span", { class: "chip restricted", title: t("queue.flagged") }, icon("i-flag"), t("queue.flagged")) : null),
              h("td", { "data-label": t("claims.col.status") }, statusChip(c.status, "staff"), c.decision_status ? [" ", h("span", { class: "chip " + (c.decision_status === "approved" ? "ok" : c.decision_status === "rejected" ? "danger" : "warn") }, t(`decision.status.${c.decision_status}`))] : null), h("td", { "data-label": t("claims.col.city") }, c.loss_city), h("td", { class: "num", "data-label": t("claims.col.loss") }, date(c.loss_date)),
              h("td", { class: "r num", "data-label": t("claims.col.amount") }, c.amount != null ? inr(c.amount) : h("span", { class: "muted" }, "—")),
              h("td", { "data-label": t("claims.col.approver") }, c.approver ? approverName(c.approver) : h("span", { class: "muted" }, "—")), h("td", { class: "num", "data-label": t("claims.col.updated") }, date(c.last_updated))))))),
          pager({ page: data.page, pageSize: data.page_size, total: data.total, onPage: (p) => go(waiting ? "/waiting" : "/queue", { ...query, page: p }) }));
      } catch (e) { clear(results).append(errorState(e, load)); }
    };
    await load();
  };
}
export const render = makeQueue(false);
