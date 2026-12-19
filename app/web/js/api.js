import { token, signOut } from "./auth.js";

export class ApiError extends Error {
  constructor(kind, status, requestId, detail) { super(kind); this.kind = kind; this.status = status; this.requestId = requestId; this.detail = detail; }
}

export async function api(path, { method = "GET", body, query } = {}) {
  const url = new URL(path, location.origin);
  for (const [k, v] of Object.entries(query || {})) if (v != null && v !== "") url.searchParams.set(k, v);
  const headers = {};
  const t = token();
  if (t) headers.Authorization = "Bearer " + t;
  if (body) headers["Content-Type"] = "application/json";
  let res;
  try { res = await fetch(url, { method, headers, body: body ? JSON.stringify(body) : undefined, cache: "no-store" }); }
  catch { throw new ApiError("network", 0, null); }
  const rid = res.headers.get("X-Request-Id");
  if (res.status === 401) { signOut("expired"); throw new ApiError("unauthorized", 401, rid); }
  if (res.status === 404) throw new ApiError("not_available", 404, rid);
  if (res.status === 422) { let d = ""; try { d = (await res.json()).detail || ""; } catch { /* no body */ } throw new ApiError("invalid", 422, rid, d); }
  if (res.status === 429) throw new ApiError("rate", 429, rid);
  if (!res.ok) throw new ApiError("server", res.status, rid);
  return { data: await res.json(), requestId: rid };
}
