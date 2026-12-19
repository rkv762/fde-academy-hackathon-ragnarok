// One dictionary per language; keys are the only source of interface text. Claim numbers, amounts, dates and insurance terms are not translated.
let dict = {}, base = {}, lang = "en";

async function fetchDict(l) {
  const r = await fetch(`/static/locales/${l}.json`, { cache: "no-store" });
  if (!r.ok) throw new Error("locale");
  return r.json();
}

export async function load(l) {
  if (!Object.keys(base).length) base = await fetchDict("en");
  dict = l === "en" ? base : await fetchDict(l);
  lang = l;
  document.documentElement.lang = l === "hi" ? "hi-Latn" : "en";
}

export const language = () => lang;
export function t(key, vars) {
  let s = dict[key] ?? base[key] ?? key;
  if (vars) s = s.replace(/\{(\w+)\}/g, (m, k) => (vars[k] !== undefined ? String(vars[k]) : m));
  return s;
}
