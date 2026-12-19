import { h, clear } from "../../dom.js";
import { t } from "../../i18n.js";
import { api } from "../../api.js";
import { inr, date } from "../../format.js";
import { href } from "../../router.js";
import { statusChip, skeleton, emptyState, errorState } from "../../ui/components.js";

export async function render(container) {
  const body = h("div", {}, skeleton(4));
  clear(container).append(h("div", { class: "page" }, h("div", { class: "page-head" }, h("div", {}, h("h1", { id: "page-h" }, t("claims.mine.title")), h("p", { class: "muted" }, t("claims.mine.subtitle")))), body));
  const load = async () => {
    clear(body).append(skeleton(4));
    try {
      const { data } = await api("/view/claims", { query: { page_size: 50, sort: "updated" } });
      if (!data.items.length) return clear(body).append(emptyState({ title: t("claims.empty.title"), body: t("claims.empty.body"), action: h("a", { class: "btn", href: href("/ask") }, t("nav.ask")) }));
      clear(body).append(...data.items.map((c) => h("a", { class: "claim-card", href: href("/claims/" + c.claim_no) },
        h("div", { class: "grow" }, h("div", { class: "row" }, h("b", { class: "num" }, c.claim_no), statusChip(c.status, "customer")),
          h("div", { class: "meta" }, t("claims.loss", { date: date(c.loss_date) }), c.loss_city ? ` · ${c.loss_city}` : "")),
        h("div", { class: "num" }, c.amount != null ? h("b", {}, inr(c.amount)) : h("span", { class: "muted small" }, t("claims.amount_none"))))));
    } catch (e) { clear(body).append(errorState(e, load)); }
  };
  await load();
}
