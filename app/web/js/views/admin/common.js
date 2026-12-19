import { h, clear } from "../../dom.js";
import { t } from "../../i18n.js";
import { skeleton, errorState } from "../../ui/components.js";

/** The page frame every administrator screen shares: title, subtitle, a body that loads, and the "service data only" footer. */
export function adminPage(container, titleKey, subtitleKey, extraHead) {
  const body = h("div", {}, skeleton(5));
  clear(container).append(h("div", { class: "page" }, h("div", { class: "page-head" }, h("div", {}, h("h1", { id: "page-h" }, t(titleKey)), h("p", { class: "muted" }, t(subtitleKey))), h("span", { class: "spacer" }), extraHead || null),
    body, h("p", { class: "staff-note" }, t("admin.footer"))));
  return body;
}
export async function loadInto(body, fn) {
  const run = async () => { clear(body).append(skeleton(5)); try { await fn(body); } catch (e) { clear(body).append(errorState(e, run)); } };
  await run();
}
export const when = (ts) => (ts ? `${ts.slice(0, 10)} ${ts.slice(11, 19)}` : "");
export const usd = (n) => (n == null ? t("admin.not_measured") : `$${Number(n).toFixed(n < 0.01 && n > 0 ? 6 : 4)}`);
export const pct = (n) => (n == null ? "—" : `${Math.round(n * 100)}%`);
