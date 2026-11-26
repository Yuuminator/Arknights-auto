// Small fetch helper for the Python server (server/app.py).
export class LoginRequired extends Error {}

export async function api(path, body, method) {
  const opts = body === undefined && !method ? {} : {
    method: method || "POST",
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  };
  const r = await fetch(path, opts);
  if (r.status === 401 && path !== "/api/login") throw new LoginRequired("login required");
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || data.error || `HTTP ${r.status}`);
  return data;
}

export const img = (kind, id) => `/api/planner/image/${kind}/${encodeURIComponent(id)}`;
export const avatar = (id) => img("avatar", id);

export const hhmm = (t) => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
export const hhmmss = (t) => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
export const dayTime = (d) => d.toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" });
export const fmt = (n) => Number(n).toLocaleString();
export function ago(t) {
  if (!t) return "never";
  const m = Math.round((Date.now() / 1000 - t) / 60);
  return m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} d ago`;
}
