/**
 * api.js — single place where the API base URL lives.
 *
 * The built website is served by the backend itself, so it calls the address
 * it came from. Only `npm run dev` runs on its own port and needs the full one.
 */

export const API_BASE = import.meta.env.DEV ? "http://127.0.0.1:8000" : "";

/** Generic helper: fetch JSON, throw on HTTP errors. */
export async function apiFetch(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    // The backend returns {"error": "..."} for 400s, {"detail": "..."} for 404s.
    const msg = data.error || data.detail || `HTTP ${res.status}`;
    throw Object.assign(new Error(msg), { status: res.status });
  }
  return data;
}
