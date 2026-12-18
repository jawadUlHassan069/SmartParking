/**
 * Facilities tab — history viewer
 *
 * Lets the user pick a car park and shows its occupancy chart,
 * peaks, utilization, and current rate.
 *
 * If no data has been loaded yet (empty facilities list or empty records),
 * a clear message is shown instead of an error.
 *
 * NOTE: This tab requires data to be loaded with:
 *   python load_data.py    (run from backend/)
 */

import { useState, useEffect } from "react";
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip,
  ReferenceLine, ResponsiveContainer,
} from "recharts";
import { apiFetch } from "../api";

export default function Facilities() {
  const [facilities, setFacilities] = useState([]);
  const [loadingFac, setLoadingFac] = useState(true);
  const [facError, setFacError]     = useState(null);

  const [selectedId, setSelectedId] = useState("");
  const [dateStr, setDateStr]       = useState("2016-10-04");

  const [records, setRecords]   = useState([]);
  const [analysis, setAnalysis] = useState(null);
  const [loadingData, setLoadingData] = useState(false);
  const [dataError, setDataError]     = useState(null);

  // Load facility list on mount.
  useEffect(() => {
    apiFetch("/facilities")
      .then((data) => {
        setFacilities(data);
        if (data.length > 0) setSelectedId(String(data[0].facility_id));
      })
      .catch((e) => setFacError(e.message))
      .finally(() => setLoadingFac(false));
  }, []);

  async function loadData() {
    if (!selectedId) return;
    setLoadingData(true); setDataError(null); setRecords([]); setAnalysis(null);
    const start = `${dateStr}T00:00:00`;
    const end   = `${dateStr}T23:59:59`;
    try {
      const [occ, ana] = await Promise.all([
        apiFetch(`/facilities/${selectedId}/occupancy?start=${start}&end=${end}`),
        apiFetch(`/facilities/${selectedId}/analysis?start=${start}&end=${end}&max_gap=120`),
      ]);
      setRecords(occ.records);
      setAnalysis(ana);
    } catch (e) {
      setDataError(e.message);
    } finally {
      setLoadingData(false);
    }
  }

  // ── Render: loading / error / no data ─────────────────────────────────────

  if (loadingFac) return <p className="loading">Loading facilities…</p>;

  if (facError) return <div className="result error">{facError}</div>;

  if (facilities.length === 0) {
    return (
      <div className="card">
        <div className="notice">
          <strong>No data loaded yet.</strong><br /><br />
          To use this tab, load the UCI Parking Birmingham dataset:<br />
          <code>python load_data.py</code> &nbsp;(run from the <code>backend/</code> folder)<br /><br />
          Then refresh this page.
        </div>
      </div>
    );
  }

  // ── Render: facility picker + chart ───────────────────────────────────────

  const facility = facilities.find((f) => String(f.facility_id) === selectedId);

  // Convert ISO timestamp strings to short "HH:MM" labels for the chart.
  const chartData = records.map((r) => ({
    time: r.timestamp.substring(11, 16),
    occ:  r.occupied_spaces,
  }));

  // Peak times come back as full ISO strings from the analysis endpoint.
  const peakTimes = (analysis?.peak_timestamps || []).map((ts) =>
    ts ? ts.substring(11, 16) : null
  ).filter(Boolean);

  return (
    <>
      <div className="card">
        <h2>Select Car Park</h2>
        <div className="form-row">
          <label>Car park
            <select value={selectedId} onChange={(e) => setSelectedId(e.target.value)}>
              {facilities.map((f) => (
                <option key={f.facility_id} value={f.facility_id}>
                  {f.name} (cap {f.capacity})
                </option>
              ))}
            </select>
          </label>
          <label>Date
            <input type="date" value={dateStr} onChange={(e) => setDateStr(e.target.value)} />
          </label>
          <button className="btn" onClick={loadData} disabled={loadingData}>
            {loadingData ? "Loading…" : "Load"}
          </button>
        </div>
      </div>

      {dataError && <div className="result error">{dataError}</div>}

      {records.length > 0 && (
        <>
          <div className="card">
            <h2>Occupancy — {facility?.name} — {dateStr}</h2>
            <ResponsiveContainer width="100%" height={260}>
              <LineChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="time" />
                <YAxis domain={[0, facility?.capacity || "auto"]}
                       label={{ value: "Spaces", angle: -90, position: "insideLeft" }} />
                <Tooltip />
                {/* Draw a vertical reference line at each peak time */}
                {peakTimes.map((pt) => (
                  <ReferenceLine key={pt} x={pt} stroke="#e74c3c" strokeDasharray="4 4"
                                 label={{ value:"peak", position:"top", fill:"#e74c3c", fontSize:11 }} />
                ))}
                <Line type="monotone" dataKey="occ" stroke="#0f3460" dot={false} name="Occupancy" />
              </LineChart>
            </ResponsiveContainer>
          </div>

          {analysis && (
            <div className="card">
              <h2>Analysis Summary</h2>
              <div className="result">
                <strong>Records:</strong> {analysis.num_records}<br />
                <strong>Peaks</strong> (rate + → −):{" "}
                {peakTimes.length ? peakTimes.join(", ") : "none"}<br />
                <strong>Utilization:</strong>{" "}
                {analysis.utilization_space_minutes?.toFixed(0) ??
                 (analysis.utilization_space_hours * 60).toFixed(0)} space-min
                &nbsp;({analysis.utilization_space_hours?.toFixed(1)} space-hours)<br />
                <strong>Rates (spaces/min):</strong>{" "}
                {analysis.rates_per_minute?.map((r) => r.toFixed(2)).join(", ")}
              </div>
            </div>
          )}
        </>
      )}

      {!loadingData && records.length === 0 && selectedId && (
        <div className="card">
          <div className="notice">No records found for this car park on {dateStr}.</div>
        </div>
      )}
    </>
  );
}
