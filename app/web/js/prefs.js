// Language and theme preferences only. Never credentials (those live in auth.js, for the tab only).
const K = { lang: "ls.lang", theme: "ls.theme" };
const get = (k, d) => { try { return localStorage.getItem(k) || d; } catch { return d; } };
const set = (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode: keep the choice for this page only */ } };

export const getLang = () => (get(K.lang, "en") === "hi" ? "hi" : "en");
export const setLang = (l) => set(K.lang, l === "hi" ? "hi" : "en");
export const getTheme = () => { const t = get(K.theme, "system"); return t === "light" || t === "dark" ? t : "system"; };
export function setTheme(t) { set(K.theme, t); applyTheme(t); }
export function applyTheme(t = getTheme()) {
  const r = document.documentElement;
  if (t === "light" || t === "dark") r.setAttribute("data-theme", t); else r.removeAttribute("data-theme");
}
