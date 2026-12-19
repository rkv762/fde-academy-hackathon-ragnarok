import { h, icon, clear } from "../dom.js";
import { t, language } from "../i18n.js";
import { current, signOut, minutesLeft, homeFor } from "../auth.js";
import { getTheme, setTheme, setLang } from "../prefs.js";
import { href, go } from "../router.js";
import { roleChip } from "./components.js";
import { api } from "../api.js";

const NAV = {
  customer: [["/claims", "i-claims", "nav.claims"], ["/ask", "i-ask", "nav.ask"], ["/help", "i-help", "nav.help"]],
  claims_executive: [["/queue", "i-claims", "nav.queue"], ["/garages", "i-garage", "nav.garages"], ["/ask", "i-ask", "nav.ask"]],
  claims_manager: [["/waiting", "i-waiting", "nav.waiting"], ["/queue", "i-claims", "nav.queue"], ["/summary", "i-summary", "nav.summary"], ["/garages", "i-garage", "nav.garages"], ["/ask", "i-ask", "nav.ask"]],
  administrator: [["/admin", "i-summary", "nav.overview"], ["/admin/usage", "i-claims", "nav.admin_usage"], ["/admin/trail", "i-help", "nav.admin_trail"], ["/admin/alerts", "i-warn", "nav.admin_alerts"],
    ["/admin/register", "i-lock", "nav.admin_register"], ["/admin/trace", "i-search", "nav.admin_trace"]],
};
const THEME_NEXT = { system: "light", light: "dark", dark: "system" };

export function buildShell(onLanguage) {
  const s = current();
  const nav = h("nav", { class: "nav", id: "nav", "aria-label": t("nav.label") });
  const main = h("main", { class: "main", id: "main", tabindex: "-1" });
  const banner = h("div", { id: "banner", class: "banner hidden", role: "status" });
  const themeBtn = h("button", { class: "iconbtn", type: "button" });
  const paintTheme = () => {
    const th = getTheme();
    clear(themeBtn).append(icon(th === "dark" ? "i-moon" : "i-sun"));
    const label = `${t("top.theme")}: ${t("top.theme_" + th)}`;
    themeBtn.setAttribute("aria-label", label); themeBtn.title = label;
  };
  themeBtn.addEventListener("click", () => { setTheme(THEME_NEXT[getTheme()]); paintTheme(); });
  paintTheme();

  const lang = h("div", { class: "lang-switch", role: "group", "aria-label": t("top.language") },
    ["en", "hi"].map((l) => h("button", { type: "button", "aria-pressed": String(language() === l), onclick: () => onLanguage(l) }, l.toUpperCase())));

  const menuPop = h("div", { class: "menu-pop hidden", id: "acct-pop" },
    h("div", { class: "who" }, h("div", { class: "small muted" }, t("top.signed_in_as")), h("b", { class: "mono" }, s.id), h("div", {}, roleChip(s.role))),
    h("button", { class: "item", type: "button", onclick: () => signOut("signed_out") }, t("top.signout")));
  const acct = h("button", { class: "btn ghost", id: "acct-btn", type: "button", "aria-haspopup": "true", "aria-expanded": "false", "aria-label": t("top.account"),
    onclick: (e) => { const open = menuPop.classList.toggle("hidden") === false; e.currentTarget.setAttribute("aria-expanded", String(open)); } },
    icon("i-user"), h("span", { class: "mono small" }, s.id));
  document.addEventListener("click", (e) => { if (!e.target.closest(".menu")) menuPop.classList.add("hidden"); });

  const staff = s.role === "claims_executive" || s.role === "claims_manager";
  const search = staff ? h("form", { class: "top-search", role: "search", onsubmit: (e) => { e.preventDefault(); const q = e.target.q.value.trim(); if (q) go("/queue", { q }); } },
    h("label", { class: "sr-only", for: "gsearch" }, t("top.search")),
    h("input", { class: "input", id: "gsearch", name: "q", type: "search", placeholder: t("top.search"), autocomplete: "off", maxlength: 24 })) : null;

  const top = h("header", { class: "topbar" },
    h("a", { class: "brand", href: href(homeFor(s.role)) }, h("span", { class: "logo", "aria-hidden": "true" }, "LS"), h("span", {}, t("app.title"), h("small", {}, t("app.tagline")))),
    search, h("span", { class: "spacer" }), lang, themeBtn, h("div", { class: "menu" }, acct, menuPop));

  for (const [path, ic, key] of NAV[s.role] || []) {
    nav.append(h("a", { href: href(path), "data-path": path }, icon(ic), h("span", {}, t(key)), path === "/waiting" ? h("span", { class: "count hidden", id: "waiting-count" }) : null));
  }
  nav.append(h("div", { class: "nav-foot", id: "sess" }));

  const root = h("div", {}, h("a", { class: "skip", href: "#main", onclick: (e) => { e.preventDefault(); main.focus(); } }, t("a11y.skip")), banner,
    h("div", { class: "app" }, top, nav, main), h("div", { class: "toasts", id: "toasts", "aria-live": "polite" }));
  if (s.role === "claims_manager") api("/view/waiting", { query: { page_size: 1 } }).then(({ data }) => {
    const c = document.getElementById("waiting-count"); if (c && data.total) { c.textContent = data.total; c.classList.remove("hidden"); }
  }).catch(() => {});
  return { root, main, nav, banner };
}

export function markNav(path) {
  for (const a of document.querySelectorAll("#nav a")) {
    const on = path === a.dataset.path || (a.dataset.path === "/queue" && path.startsWith("/claims/"));
    on ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current");
  }
}
export function tickSession() {
  const el = document.getElementById("sess"); if (el) el.textContent = t("session.left", { min: minutesLeft() });
}
export function showBanner(text, actionLabel, onAction) {
  const b = document.getElementById("banner"); if (!b) return;
  clear(b).append(h("span", {}, text), actionLabel ? h("button", { class: "btn sm secondary", type: "button", onclick: onAction }, actionLabel) : null);
  b.classList.remove("hidden");
}
