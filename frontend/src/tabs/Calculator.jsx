/**
 * Calculator tab
 *
 * Three independent forms, each calling one API endpoint:
 *   1. Interpolation   — /interpolate
 *   2. Series analysis — /peaks + /utilization, with a line chart
 *   3. Time-to-capacity — /time-to-capacity
 *
 * No database needed. All inputs are typed by the user.
 */

import { useState } from "react";
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer,
} from "recharts";
import { apiFetch } from "../api";

// ── 1. Interpolation ──────────────────────────────────────────────────────────

function InterpolationForm() {
  const [form, setForm] = useState({ t0: 0, y0: 100, t1: 30, y1: 160, t: 10 });
  const [result, setResult] = useState(null);
  const [error, setError]   = useState(null);
  const [loading, setLoading] = useState(false);

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  async function submit(e) {
    e.preventDefault();
    setLoading(true); setError(null); setResult(null);
    try {
      const { t0, y0, t1, y1, t } = form;
      const data = await apiFetch(
        `/interpolate?t0=${t0}&y0=${y0}&t1=${t1}&y1=${y1}&t=${t}`
      );
      setResult(data.occupancy);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="card">
      <h2>Lagrange Interpolation (Lab 7)</h2>
      <p style={{ fontSize: "0.85rem", color: "#555", marginBottom: "0.75rem" }}>
        Estimate occupancy at time <em>t</em> between two known readings.
        Time is in <strong>minutes</strong>; occupancy is in <strong>spaces</strong>.
      </p>
      <form onSubmit={submit}>
        <div className="form-row">
          {[["t0","Start time"],["y0","Start occ"],["t1","End time"],["y1","End occ"],["t","Query time"]].map(([k,label]) => (
            <label key={k}>{label}
              <input type="number" value={form[k]} onChange={set(k)} step="any" required />
            </label>
          ))}
          <button className="btn" type="submit" disabled={loading}>
            {loading ? "…" : "Calculate"}
          </button>
        </div>
      </form>
      {result !== null && (
        <div className="result">
          Estimated occupancy at t={form.t}: <strong>{result.toFixed(1)} spaces</strong>
        </div>
      )}
      {error && <div className="result error">{error}</div>}
    </div>
  );
}

// ── 2. Series analysis ────────────────────────────────────────────────────────

const SERIES_EXAMPLE = {
  times:  "0,30,60,90,120",
  values: "100,160,180,150,170",
  max_gap: "120",
};

function SeriesForm() {
  const [form, setForm] = useState(SERIES_EXAMPLE);
  const [result, setResult] = useState(null);
  const [error, setError]   = useState(null);
  const [loading, setLoading] = useState(false);

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  function parseCSV(s) {
    return s.split(",").map((x) => parseFloat(x.trim()));
  }

  async function submit(e) {
    e.preventDefault();
    setLoading(true); setError(null); setResult(null);
    try {
      const times  = parseCSV(form.times);
      const values = parseCSV(form.values);
      const max_gap = form.max_gap ? parseFloat(form.max_gap) : null;

      const [peaksData, utilData] = await Promise.all([
        apiFetch("/peaks",       { method:"POST", headers:{"Content-Type":"application/json"},
                                   body: JSON.stringify({ times, values, max_gap }) }),
        apiFetch("/utilization", { method:"POST", headers:{"Content-Type":"application/json"},
                                   body: JSON.stringify({ times, values, max_gap }) }),
      ]);

      setResult({ times, values, peaks: peaksData.peak_times,
                  space_minutes: utilData.space_minutes, space_hours: utilData.space_hours });
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  // Build chart data from parallel arrays.
  const chartData = result
    ? result.times.map((t, i) => ({ t, occ: result.values[i] }))
    : [];

  return (
    <div className="card">
      <h2>Series Analysis — Peaks &amp; Utilization (Labs 8 &amp; 10)</h2>
      <p style={{ fontSize: "0.85rem", color: "#555", marginBottom: "0.75rem" }}>
        Enter comma-separated times (minutes) and occupancy values. Max gap skips overnight gaps.
      </p>
      <form onSubmit={submit}>
        <div className="form-row">
          <label style={{ flexGrow:1 }}>Times (comma-separated minutes)
            <input type="text" value={form.times} onChange={set("times")}
                   style={{ width:"100%" }} required />
          </label>
          <label style={{ flexGrow:1 }}>Values (spaces)
            <input type="text" value={form.values} onChange={set("values")}
                   style={{ width:"100%" }} required />
          </label>
          <label>Max gap (min)
            <input type="number" value={form.max_gap} onChange={set("max_gap")} step="any" />
          </label>
          <button className="btn" type="submit" disabled={loading}>
            {loading ? "…" : "Analyse"}
          </button>
        </div>
      </form>

      {result && (
        <>
          <ResponsiveContainer width="100%" height={200}>
            <LineChart data={chartData}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="t" label={{ value:"Time (min)", position:"insideBottom", offset:-2 }} />
              <YAxis label={{ value:"Spaces", angle:-90, position:"insideLeft" }} />
              <Tooltip />
              <Legend />
              <Line type="monotone" dataKey="occ" stroke="#0f3460" name="Occupancy" dot />
            </LineChart>
          </ResponsiveContainer>
          <div className="result">
            <strong>Peaks</strong> (rate + → −):{" "}
            {result.peaks.length ? result.peaks.join(", ") + " min" : "none"}<br />
            <strong>Utilization:</strong> {result.space_minutes.toFixed(0)} space-min
            &nbsp;({result.space_hours.toFixed(1)} space-hours)
          </div>
        </>
      )}
      {error && <div className="result error">{error}</div>}
    </div>
  );
}

// ── 3. Time-to-capacity ───────────────────────────────────────────────────────

function TimeToCapacityForm() {
  const [form, setForm] = useState({ current: 100, rate_per_minute: 2, capacity: 200, t_start: 0, t_end: 600 });
  const [result, setResult] = useState(undefined);
  const [error, setError]   = useState(null);
  const [loading, setLoading] = useState(false);

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  async function submit(e) {
    e.preventDefault();
    setLoading(true); setError(null); setResult(undefined);
    try {
      const { current, rate_per_minute, capacity, t_start, t_end } = form;
      const data = await apiFetch(
        `/time-to-capacity?current=${current}&rate_per_minute=${rate_per_minute}&capacity=${capacity}&t_start=${t_start}&t_end=${t_end}`
      );
      setResult(data.minutes_to_full);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="card">
      <h2>Time to Capacity — Bisection (Lab 4)</h2>
      <p style={{ fontSize: "0.85rem", color: "#555", marginBottom: "0.75rem" }}>
        Straight-line forecast: occupancy = current + rate × t.
        Bisection finds when it hits capacity.
      </p>
      <form onSubmit={submit}>
        <div className="form-row">
          {[
            ["current","Current occ"],["rate_per_minute","Rate /min"],
            ["capacity","Capacity"],["t_start","Start min"],["t_end","End min"],
          ].map(([k,label]) => (
            <label key={k}>{label}
              <input type="number" value={form[k]} onChange={set(k)} step="any" required />
            </label>
          ))}
          <button className="btn" type="submit" disabled={loading}>
            {loading ? "…" : "Calculate"}
          </button>
        </div>
      </form>
      {result !== undefined && (
        <div className="result">
          {result !== null
            ? <>Full in <strong>{result.toFixed(1)} minutes</strong></>
            : "Does not reach capacity in the given window."}
        </div>
      )}
      {error && <div className="result error">{error}</div>}
    </div>
  );
}

// ── Combined export ───────────────────────────────────────────────────────────

export default function Calculator() {
  return (
    <>
      <InterpolationForm />
      <SeriesForm />
      <TimeToCapacityForm />
    </>
  );
}
