import { h, clear } from "../dom.js";
import { t } from "../i18n.js";
import { href } from "../router.js";
import { homeFor, current } from "../auth.js";
import { assistantPanel } from "../ui/assistant.js";

export function help(container) {
  clear(container).append(h("div", { class: "page" }, h("div", { class: "page-head" }, h("h1", { id: "page-h" }, t("help.title"))),
    h("div", { class: "card stack" }, h("p", {}, t("help.body1")), h("p", {}, t("help.body2")), h("p", {}, t("help.body3")))));
}
export function ask(container) {
  clear(container).append(h("div", { class: "page" }, h("div", { class: "page-head" }, h("h1", { id: "page-h" }, t("assist.title_general"))),
    h("div", {}, assistantPanel({ suggestions: [] })), current().role !== "customer" ? h("p", { class: "staff-note" }, t("staff.footer")) : null));
}
export function denied(container) {
  clear(container).append(h("div", { class: "page" }, h("div", { class: "empty" }, h("h1", { id: "page-h" }, t("denied.title")), h("p", {}, t("denied.body")),
    h("a", { class: "btn", href: href(homeFor(current().role)) }, t("denied.home")))));
}
export function adminSoon(container) {
  clear(container).append(h("div", { class: "page" }, h("div", { class: "page-head" }, h("h1", { id: "page-h" }, t("admin.soon.title"))),
    h("div", { class: "card stack" }, h("p", {}, t("admin.soon.body")), h("a", { class: "btn", href: "/admin/audit" }, t("admin.open_audit")))));
}
export function summarySoon(container) {
  clear(container).append(h("div", { class: "page" }, h("div", { class: "page-head" }, h("h1", { id: "page-h" }, t("summary.title"))),
    h("div", { class: "card" }, h("p", { class: "muted" }, t("summary.soon")))));
}
