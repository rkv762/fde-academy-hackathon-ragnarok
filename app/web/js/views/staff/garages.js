import { h, clear } from "../../dom.js";
import { t } from "../../i18n.js";
import { api, ApiError } from "../../api.js";
import { date } from "../../format.js";
import { skeleton, errorState, citeButton } from "../../ui/components.js";

export async function render(container) {
  const id = h("input", { class: "input", id: "g-id", placeholder: "G-114", maxlength: 8, required: true });
  const on = h("input", { class: "input", id: "g-on", type: "date" });
  const out = h("div", { "aria-live": "polite" });
  const check = async (e) => {
    e.preventDefault();
    if (!id.value.trim()) return;
    clear(out).append(skeleton(2));
    try {
      const { data } = await api(`/view/garages/${encodeURIComponent(id.value.trim().toUpperCase())}`, { query: { on: on.value || undefined } });
      clear(out).append(h("div", { class: "card" }, h("div", { class: "row" }, h("b", {}, `${data.garage_id} · ${data.name}`),
        h("span", { class: "chip " + (data.cashless ? "ok" : "warn") }, data.cashless ? t("detail.cashless") : t("detail.not_cashless"))),
        h("p", { class: "small muted" }, t("garages.result", { name: data.name, state: data.cashless ? t("garages.state_cashless") : t("garages.state_not"), date: date(data.on) })),
        data.basis ? h("p", { class: "small" }, `${t("detail.basis")}: ${data.basis}`, data.source ? [" · ", citeButton(data.source)] : null) : null));
    } catch (err) { clear(out).append(err instanceof ApiError && err.kind === "not_available" ? h("div", { class: "alert info" }, t("garages.none")) : errorState(err)); }
  };
  clear(container).append(h("div", { class: "page" }, h("div", { class: "page-head" }, h("div", {}, h("h1", { id: "page-h" }, t("garages.title")), h("p", { class: "muted" }, t("garages.subtitle")))),
    h("form", { class: "card", onsubmit: check }, h("div", { class: "filters" }, h("div", { class: "field" }, h("label", { for: "g-id" }, t("garages.id")), id),
      h("div", { class: "field" }, h("label", { for: "g-on" }, t("garages.date")), on), h("button", { class: "btn", type: "submit" }, t("garages.check")))), out,
    h("p", { class: "staff-note" }, t("staff.footer"))));
}
