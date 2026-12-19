// Hash routes: the claim number lives after the # so it is never sent to the server, logs or proxies.
export function parse(hash = location.hash) {
  const raw = (hash || "#/").replace(/^#/, "") || "/";
  const [path, qs] = raw.split("?");
  return { path: path || "/", query: Object.fromEntries(new URLSearchParams(qs || "")) };
}
export function href(path, query) {
  const q = new URLSearchParams(Object.entries(query || {}).filter(([, v]) => v != null && v !== "")).toString();
  return "#" + path + (q ? "?" + q : "");
}
export function go(path, query) { location.hash = href(path, query); }
export function replace(path, query) { history.replaceState(null, "", href(path, query)); }
