/**
 * api.js — single place where the API base URL lives.
 * Change this one constant to point at a different server.
 */

export const API_BASE = "http://127.0.0.1:8000";

/** Generic helper: fetch JSON, throw on HTTP errors. */
export async function apiFetch(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    // The backend returns {"error": "..."} for 400s, {"detail": "..."} for 404s.
    const msg = data.error || data.detail || `HTTP ${res.status}`;
    throw new Error(msg);
  }
  return data;
}
