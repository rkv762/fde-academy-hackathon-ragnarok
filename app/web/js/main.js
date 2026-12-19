// Bootstrap: preferences, language, session, route table. The role check here only chooses what to draw; every data request is re-checked by the server.
import { h, clear } from "./dom.js";
import { roleChip } from "./ui/components.js";
import * as i18n from "./i18n.js";
import { applyTheme, getLang, setLang } from "./prefs.js";
import * as auth from "./auth.js";
import { parse, go } from "./router.js";
import { buildShell, markNav, tickSession, showBanner } from "./ui/shell.js";
import { renderSignin } from "./views/signin.js";

const ALL = ["customer", "claims_executive", "claims_manager"], STAFF = ["claims_executive", "claims_manager"];
const lazy = (path, name = "render") => async () => (await import(path))[name];
const ROUTES = [
  { re: /^\/claims$/, roles: ["customer"], load: lazy("./views/customer/my-claims.js") },
  { re: /^\/claims\/(CL-\d{2}-\d{7})$/i, roles: ALL, load: lazy("./views/claim-detail.js"), key: "no" },
  { re: /^\/queue$/, roles: STAFF, load: lazy("./views/staff/queue.js") },
  { re: /^\/waiting$/, roles: ["claims_manager"], load: async () => (await import("./views/staff/queue.js")).makeQueue(true) },
  { re: /^\/summary$/, roles: ["claims_manager"], load: lazy("./views/staff/summary.js") },
  { re: /^\/garages$/, roles: STAFF, load: lazy("./views/staff/garages.js") },
  { re: /^\/ask$/, roles: ALL, load: lazy("./views/pages.js", "ask") },
  { re: /^\/help$/, roles: ["customer"], load: lazy("./views/pages.js", "help") },
  { re: /^\/admin$/, roles: ["administrator"], load: lazy("./views/admin/overview.js") },
  { re: /^\/admin\/usage$/, roles: ["administrator"], load: lazy("./views/admin/usage.js") },
  { re: /^\/admin\/trail$/, roles: ["administrator"], load: lazy("./views/admin/trail.js") },
  { re: /^\/admin\/alerts$/, roles: ["administrator"], load: lazy("./views/admin/alerts.js") },
  { re: /^\/admin\/register$/, roles: ["administrator"], load: lazy("./views/admin/register.js") },
  { re: /^\/admin\/trace$/, roles: ["administrator"], load: lazy("./views/admin/trace.js") },
];

let shell = null, shellFor = null, signoutReason = null, rendering = 0;

async function changeLanguage(l) { setLang(l); await i18n.load(l); shell = null; render(); }

async function render() {
  const token = ++rendering;
  const root = document.getElementById("root");
  const s = auth.current();
  if (!s) {
    shell = null; shellFor = null;
    renderSignin(root, { reason: signoutReason, lang: i18n.language(), onLanguage: changeLanguage, onSuccess: () => { signoutReason = null; const keep = parse(); go(keep.path === "/signin" || keep.path === "/" ? auth.homeFor(auth.current().role) : keep.path, keep.query); } });
    document.title = `${i18n.t("signin.submit")} · ${i18n.t("app.title")}`;
    return;
  }
  if (!shell || shellFor !== s.id + s.role) {
    shell = buildShell(changeLanguage); shellFor = s.id + s.role;
    clear(root).append(shell.root);
  }
  const { path, query } = parse();
  if (path === "/" || path === "/signin") return go(auth.homeFor(s.role));
  let match = null, params = {};
  for (const r of ROUTES) { const m = path.match(r.re); if (m) { match = r; if (r.key) params[r.key] = m[1]; break; } }
  const mod = !match ? null : match.roles.includes(s.role) ? await match.load() : (await import("./views/pages.js")).denied;
  if (token !== rendering) return;
  const view = mod || (await import("./views/pages.js")).denied;
  markNav(path); tickSession();
  await view(shell.main, { params, query });
  const head = shell.main.querySelector(".page-head");
  if (head && !head.querySelector(".role")) head.append(roleChip(s.role));
  const hd = document.getElementById("page-h");
  document.title = `${hd ? hd.textContent : i18n.t("app.title")} · ${i18n.t("app.title")}`;
  if (hd) { hd.setAttribute("tabindex", "-1"); hd.focus({ preventScroll: true }); }
}

auth.onEvent((type, detail) => {
  if (type === "signout") { signoutReason = detail; render(); }
  if (type === "change") render();
  if (type === "warn") showBanner(i18n.t("session.ending", { min: auth.minutesLeft() }), i18n.t("session.signin_again"), () => auth.signOut("expired"));
});
addEventListener("hashchange", () => render());
setInterval(tickSession, 30000);

applyTheme();
i18n.load(getLang()).then(render);
