/**
 * SlotDetail.jsx — one car park's day, opened from the parking lot.
 *
 * Every number comes from the backend:
 *   /occupancy         the readings behind the graph
 *   /analysis          rates of change (Lab 8) and area under the curve (Lab 10)
 *   /availability      the count at the chosen time (Lab 7), passed in as `slot`
 *   /time-to-capacity  when it was expected to fill (Lab 4)
 */

import { useEffect, useState } from "react";
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip,
  ReferenceDot, ReferenceLine, ResponsiveContainer,
} from "recharts";

import { apiFetch } from "./api";
import { useAuth } from "./AuthContext";
import { friendlyError } from "./errors";
import { timeToMinutes } from "./timeUtils";
import {
  averageCars, clockOf, displayName, formatCount, formatDay, formatTime,
  inOpeningHours, levelName, wholeNumber, OPEN_TIME, CLOSE_TIME,
} from "./format";

const HOURS = [480, 540, 600, 660, 720, 780, 840, 900, 960];

async function loadDay(facility, day, at, signal) {
  const base = `/facilities/${facility.facility_id}`;
  const range = `start=${day}T00:00:00&end=${day}T23:59:59`;

  const occupancy = await apiFetch(`${base}/occupancy?${range}`, { signal });
  const records = occupancy.records.filter((r) => inOpeningHours(r.timestamp));
  if (records.length === 0) return { records };

  // The latest reading at or before the chosen time: all that was known then.
  const known = records.filter((r) => r.timestamp <= at).at(-1);

  const [analysis, fill] = await Promise.all([
    records.length > 1
      ? apiFetch(`${base}/analysis?${range}&max_gap=120`, { signal })
      : null,
    known
      ? apiFetch(`${base}/time-to-capacity?as_of=${known.timestamp}`, { signal })
      : null,
  ]);
  return { records, analysis, known, fill };
}

function summarise({ records, analysis }) {
  const points = records.map((r) => ({
    minute: timeToMinutes(clockOf(r.timestamp)),
    time: clockOf(r.timestamp),
    cars: wholeNumber(r.occupied_spaces),
  }));
  const busiest = points.reduce((best, p) => (p.cars > best.cars ? p : best));

  let average = null;
  let fastest = null;
  if (analysis) {
    average = averageCars(analysis.utilization_space_hours, points.map((p) => p.minute));
    const rates = analysis.rates_per_minute;
    const i = rates.indexOf(Math.max(...rates));
    if (rates.length === points.length - 1 && rates[i] > 0) {
      fastest = { from: points[i], to: points[i + 1], perHour: wholeNumber(rates[i] * 60) };
    }
  }
  return { points, busiest, average, fastest };
}

/** What was expected from the known reading, then what the readings show. */
function FillAnswer({ data, capacity }) {
  const { records, known, fill } = data;
  if (!known) return "There is no reading yet at this time, so there is nothing to estimate from.";

  const from = formatTime(clockOf(known.timestamp));
  const target = levelName(fill.full_level);
  const needed = fill.full_level * capacity;

  if (known.occupied_spaces >= needed) return `It was already ${target} at ${from}.`;

  const reached = records.find(
    (r) => r.timestamp > known.timestamp && r.occupied_spaces >= needed);
  const happened = reached
    ? `The readings show it did, by ${formatTime(clockOf(reached.timestamp))}.`
    : "The readings show it did not.";

  // One reading has no trend, so a straight line from it says nothing.
  if (fill.forecast_source !== "model" && known === records[0]) {
    return `The ${from} reading is the first of the day, too early to tell if it would get ${target}. ${happened}`;
  }

  const expected = fill.minutes_to_full === null
    ? `Going by the ${from} reading, it was not expected to get ${target} before closing.`
    : `Going by the ${from} reading, it was expected to get ${target} at about ${
        formatTime(timeToMinutes(clockOf(known.timestamp)) + fill.minutes_to_full)}.`;

  return `${expected} ${happened}`;
}

export default function SlotDetail({ facility, slot, day, time, onClose }) {
  const { askAssistant, openForecast } = useAuth();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  const at = `${day}T${time}:00`;

  useEffect(() => {
    const control = new AbortController();
    loadDay(facility, day, at, control.signal)
      .then((next) => { setData(next); setError(null); })
      .catch((e) => { if (e.name !== "AbortError") setError(e.message); });
    return () => control.abort();
  }, [facility, day, at]);

  const name = displayName(facility);
  const heading = (
    <header className="detail-head">
      <h2>{name}</h2>
      <p>{formatDay(day)}, {formatCount(facility.capacity)} spaces</p>
      <button type="button" className="btn secondary small" onClick={onClose}>Close</button>
    </header>
  );

  if (error) return <>{heading}<div className="result error">{friendlyError(error)}</div></>;
  if (!data) return <>{heading}<p className="loading">Loading the day</p></>;
  if (data.records.length === 0) {
    return (
      <>{heading}
        <div className="notice">
          No readings for {name} on this day between 8:00 AM and 4:30 PM. Try another day.
        </div>
      </>
    );
  }

  const { points, busiest, average, fastest } = summarise(data);
  const chosen = timeToMinutes(time);

  return (
    <>
      {heading}
      <div className="detail-body">
        <div>
          {slot?.free !== undefined ? (
            <p className="detail-lead">
              <strong>{formatCount(slot.free)} {slot.free === 1 ? "space" : "spaces"} free</strong>{" "}
              at {formatTime(time)}, with {formatCount(slot.taken)} cars parked
              {slot.estimate ? " (estimate, there is no later reading that day)" : ""}.
            </p>
          ) : (
            <p className="detail-lead">{slot?.note}</p>
          )}

          <dl className="facts">
            <dt>Busiest</dt>
            <dd>{formatTime(busiest.time)}, {formatCount(busiest.cars)} cars</dd>

            {average !== null && <>
              <dt>Average</dt>
              <dd>{formatCount(average)} cars, {Math.round((average / facility.capacity) * 100)}% of spaces</dd>
            </>}

            {fastest && <>
              <dt>Filled fastest</dt>
              <dd>
                {formatTime(fastest.from.time)} to {formatTime(fastest.to.time)},
                about {formatCount(fastest.perHour)} cars an hour
              </dd>
            </>}

            <dt>Did it fill up?</dt>
            <dd><FillAnswer data={data} capacity={facility.capacity} /></dd>
          </dl>
        </div>

        <figure className="detail-chart">
          <figcaption>Cars parked through the day</figcaption>
          <ResponsiveContainer width="100%" height={240}>
            <LineChart data={points} margin={{ top: 12, right: 12, bottom: 0, left: 0 }}>
              <CartesianGrid stroke="#d3d3cb" vertical={false} />
              <XAxis dataKey="minute" type="number" ticks={HOURS}
                     domain={[timeToMinutes(OPEN_TIME), timeToMinutes(CLOSE_TIME)]}
                     tickFormatter={(m) => formatTime(m).replace(":00", "")}
                     stroke="#5c5d57" fontSize={13} />
              <YAxis domain={[0, facility.capacity]} allowDecimals={false}
                     stroke="#5c5d57" fontSize={13} width={44} />
              <Tooltip labelFormatter={formatTime} isAnimationActive={false} />
              <ReferenceLine x={chosen} stroke="#8a6500" strokeWidth={2} strokeDasharray="5 4" />
              <Line type="linear" dataKey="cars" name="Cars parked" stroke="#33342f"
                    strokeWidth={2.5} dot={false} isAnimationActive={false} />
              <ReferenceDot x={busiest.minute} y={busiest.cars} r={6}
                            fill="#f5b800" stroke="#33342f" strokeWidth={2} />
            </LineChart>
          </ResponsiveContainer>
          <p className="hint">Dashed line: {formatTime(time)}. Yellow dot: busiest reading.</p>
        </figure>
      </div>

      <div className="actions">
        {data.known && clockOf(data.known.timestamp) < CLOSE_TIME && (
          <button type="button" className="btn" onClick={() => openForecast({
            facilityId: facility.facility_id, day, asOf: data.known.timestamp,
          })}>
            Forecast a later time
          </button>
        )}
        <button type="button" className="btn secondary" onClick={() => askAssistant(
          `Explain simply: ${name} on ${day} was busiest at ${formatTime(busiest.time)} ` +
          `with ${busiest.cars} cars out of ${facility.capacity} spaces.`)}>
          Ask the assistant about this
        </button>
      </div>

      <details className="how">
        <summary>How is this calculated?</summary>
        <p>
          The count at your chosen time is read off a straight line between the readings on
          either side of it (Lagrange interpolation). The fastest filling is the largest change
          between two readings divided by the time between them (finite difference). The average is
          the area under the graph divided by the hours covered (trapezoidal rule). The expected
          filling time is found by halving the search window until it closes on the answer (bisection).
        </p>
      </details>
    </>
  );
}
