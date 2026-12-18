/**
 * Forecast tab — "Will I get a spot?"
 *
 * Calls GET /facilities/{id}/availability with an arrival datetime.
 * Shows:
 *  - Spaces left and estimated occupancy
 *  - Status badge (likely available / limited / likely full)
 *  - Minutes until full (or "does not fill")
 *  - Source label: "interpolated" or "placeholder forecast: ML model under development"
 *
 * If no data is loaded, shows the same notice as the Facilities tab.
 */

import { useState, useEffect } from "react";
import { apiFetch } from "../api";

// Map the API status string to a CSS class and label.
function statusClass(status) {
  if (!status) return "available";
  const s = status.toLowerCase();
  if (s.includes("full"))      return "full";
  if (s.includes("limited"))   return "limited";
  return "available";
}

function sourceLabel(source) {
  if (source === "interpolated") return "interpolated from stored readings";
  return "placeholder forecast — ML model under development";
}

export default function Forecast() {
  const [facilities, setFacilities]   = useState([]);
  const [loadingFac, setLoadingFac]   = useState(true);
  const [facError, setFacError]       = useState(null);

  const [selectedId, setSelectedId]   = useState("");
  // Default arrival = now rounded to next hour, as a local datetime string
  const [arrival, setArrival]         = useState(() => {
    const d = new Date();
    d.setMinutes(0, 0, 0);
    d.setHours(d.getHours() + 1);
    return d.toISOString().slice(0, 16);  // "YYYY-MM-DDTHH:MM"
  });

  const [result, setResult]   = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError]     = useState(null);

  useEffect(() => {
    apiFetch("/facilities")
      .then((data) => {
        setFacilities(data);
        if (data.length > 0) setSelectedId(String(data[0].facility_id));
      })
      .catch((e) => setFacError(e.message))
      .finally(() => setLoadingFac(false));
  }, []);

  async function check() {
    if (!selectedId || !arrival) return;
    setLoading(true); setError(null); setResult(null);
    // Convert "YYYY-MM-DDTHH:MM" to a full ISO string.
    const at = new Date(arrival).toISOString().replace("Z", "");
    try {
      const data = await apiFetch(
        `/facilities/${selectedId}/availability?at=${encodeURIComponent(at)}`
      );
      setResult(data);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  // ── Render ─────────────────────────────────────────────────────────────────

  if (loadingFac) return <p className="loading">Loading…</p>;
  if (facError)   return <div className="result error">{facError}</div>;

  if (facilities.length === 0) {
    return (
      <div className="card">
        <div className="notice">
          <strong>No data loaded yet.</strong><br /><br />
          Run <code>python load_data.py</code> from <code>backend/</code>, then refresh.
        </div>
      </div>
    );
  }

  return (
    <div className="card">
      <h2>Will I Get a Spot?</h2>
      <div className="form-row">
        <label>Car park
          <select value={selectedId} onChange={(e) => setSelectedId(e.target.value)}
                  style={{ width: "220px" }}>
            {facilities.map((f) => (
              <option key={f.facility_id} value={f.facility_id}>
                {f.name} (cap {f.capacity})
              </option>
            ))}
          </select>
        </label>
        <label>Arrival time
          <input type="datetime-local" value={arrival}
                 onChange={(e) => setArrival(e.target.value)} />
        </label>
        <button className="btn" onClick={check} disabled={loading}>
          {loading ? "Checking…" : "Check"}
        </button>
      </div>

      {error && <div className="result error">{error}</div>}

      {result && (
        <div className="result">
          <div style={{ marginBottom: "0.5rem" }}>
            <span className={`badge ${statusClass(result.status)}`}>
              {result.status}
            </span>
          </div>
          <strong>Spaces left:</strong> {result.spaces_left} / {result.capacity}<br />
          <strong>Estimated occupancy:</strong> {result.predicted_occupancy} spaces<br />
          <strong>Time until full:</strong>{" "}
          {result.minutes_until_full !== null
            ? `${result.minutes_until_full} minutes`
            : result.fills_note || "does not fill"}<br />
          <strong>Source:</strong>{" "}
          <em>{sourceLabel(result.source)}</em>
        </div>
      )}
    </div>
  );
}
