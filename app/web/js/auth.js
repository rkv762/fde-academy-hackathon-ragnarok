// The session. The signed token lives in sessionStorage for THIS TAB only (never localStorage or a cookie) and is dropped on sign-out or expiry.
// The role shown here comes from the token the server issued; the server re-checks it on every request, so this is for display and routing only.
const KEY = "ls.session";
const listeners = new Set();
let session = restore(), warnTimer = null, endTimer = null;

function restore() {
  try {
    const s = JSON.parse(sessionStorage.getItem(KEY) || "null");
    return s && s.exp * 1000 > Date.now() ? s : null;
  } catch { return null; }
}
function emit(type, detail) { for (const fn of listeners) fn(type, detail); }
function schedule() {
  clearTimeout(warnTimer); clearTimeout(endTimer);
  if (!session) return;
  const left = session.exp * 1000 - Date.now();
  endTimer = setTimeout(() => signOut("expired"), Math.max(left, 0));
  if (left > 5 * 60000) warnTimer = setTimeout(() => emit("warn"), left - 5 * 60000);
  else if (left > 0) setTimeout(() => emit("warn"), 0);
}
function save(s) {
  session = s;
  try { s ? sessionStorage.setItem(KEY, JSON.stringify(s)) : sessionStorage.removeItem(KEY); } catch { /* storage blocked: the session lasts until reload */ }
  schedule();
  emit("change");
}

export const current = () => session;
export const token = () => (session ? session.token : null);
export const onEvent = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };
export const minutesLeft = () => (session ? Math.max(0, Math.round((session.exp * 1000 - Date.now()) / 60000)) : 0);
export function homeFor(role) { return role === "customer" ? "/claims" : role === "administrator" ? "/admin" : "/queue"; }

export function signOut(reason) {
  save(null);
  emit("signout", reason || "signed_out");
}

export async function login(userId, password) {
  let res;
  try {
    res = await fetch("/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, cache: "no-store",
                                       body: JSON.stringify({ user_id: userId, password }) });
  } catch { return { ok: false, kind: "server" }; }
  if (res.status === 422) return { ok: false, kind: "missing" };
  if (res.status === 401) return { ok: false, kind: "invalid" };
  if (res.status === 429) return { ok: false, kind: "rate" };
  if (res.status === 503 || res.status === 404) return { ok: false, kind: "disabled" };
  if (!res.ok) return { ok: false, kind: "server" };
  const b = await res.json();
  const role = b.user.type === "administrator" ? "administrator" : b.user.role;
  save({ token: b.token, id: b.user.id, role, type: b.user.type, exp: Math.floor(Date.now() / 1000) + (b.expires_in || 3600) });
  return { ok: true };
}

export function loginWithToken(tok) {
  try {
    const part = tok.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
    const c = JSON.parse(atob(part + "=".repeat((4 - (part.length % 4)) % 4)));
    if (!c.sub || !c.exp || c.exp * 1000 <= Date.now() || !["user", "administrator"].includes(c.typ)) return { ok: false, kind: "token" };
    save({ token: tok, id: c.sub, role: c.typ === "administrator" ? "administrator" : c.role, type: c.typ, exp: c.exp });
    return { ok: true };
  } catch { return { ok: false, kind: "token" }; }
}
