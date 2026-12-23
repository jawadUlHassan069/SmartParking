/**
 * Calculator tab: three numerical-analysis demonstrations.
 *
 * The dataset's documented user-facing hours are 08:00-16:30.
 * All manual calculations therefore use same-day daytime readings.
 */

import { useState } from "react";

import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  ReferenceDot,
} from "recharts";

import { apiFetch } from "../api";
import { useAuth } from "../AuthContext";
import { timeToMinutes, addMinutes } from "../timeUtils";

import {
  wholeNumber,
  formatTime,
  formatDuration,
  averageCars,
  OPEN_TIME,
  CLOSE_TIME,
} from "../format";

import { friendlyError } from "../errors";
import ClockField from "../ClockField";


const CLOSE_MINUTES = timeToMinutes(CLOSE_TIME);


function isWithinOperatingHours(value) {
  return Boolean(value) && value >= OPEN_TIME && value <= CLOSE_TIME;
}


function validNonNegativeNumber(value) {
  return (
    value !== "" &&
    Number.isFinite(Number(value)) &&
    Number(value) >= 0
  );
}


function validFiniteNumber(value) {
  return value !== "" && Number.isFinite(Number(value));
}


// ── Shared pieces ──────────────────────────────────────────────────────────

function Step({ number, title, children }) {
  return (
    <div className="step">
      <div className="step-title">
        <span>{number}</span>
        {title}
      </div>

      <div className="form-row">
        {children}
      </div>
    </div>
  );
}


function BigResult({ label, value }) {
  return (
    <div>
      <div className="hint">{label}</div>
      <div className="big">{value}</div>
    </div>
  );
}


function HowIsThis({ text }) {
  return (
    <details className="how">
      <summary>How is this calculated?</summary>
      <p>{text}</p>
    </details>
  );
}


function ErrorBox({ error }) {
  return error ? (
    <div className="result error">
      {friendlyError(error)}
    </div>
  ) : null;
}


const postJson = (path, body) =>
  apiFetch(path, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });


// ═══════════════════════════════════════════════════════════════════════════
// CARD 1: Estimate cars parked between two readings
// ═══════════════════════════════════════════════════════════════════════════

function FullnessCard() {
  const { askAssistant } = useAuth();

  const empty = {
    t0: "",
    y0: "",
    t1: "",
    y1: "",
    t: "",
    spaces: "",
  };

  const example = {
    t0: "09:00",
    y0: "100",
    t1: "09:30",
    y1: "160",
    t: "09:10",
    spaces: "200",
  };

  const [form, setForm] = useState(empty);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);


  // Changing any input clears the previous answer.
  function change(key) {
    return (event) => {
      setForm((previous) => ({
        ...previous,
        [key]: event.target.value,
      }));

      setResult(null);
      setError(null);
    };
  }


  // The clock hands back a value, not an input event.
  function setTime(key) {
    return (value) => change(key)({ target: { value } });
  }


  function loadExample() {
    setForm(example);
    setResult(null);
    setError(null);
  }


  async function submit(event) {
    event.preventDefault();

    setError(null);
    setResult(null);


    // Check the supported time window.
    if (
      ![form.t0, form.t1, form.t].every(
        isWithinOperatingHours
      )
    ) {
      setError(
        "All times must be between 8:00 AM and 4:30 PM."
      );
      return;
    }


    // Validate the occupancy values.
    if (
      !validNonNegativeNumber(form.y0) ||
      !validNonNegativeNumber(form.y1)
    ) {
      setError(
        "Enter valid non-negative car counts for both readings."
      );
      return;
    }


    // Validate optional capacity.
    if (
      form.spaces !== "" &&
      (
        !validNonNegativeNumber(form.spaces) ||
        Number(form.spaces) <= 0
      )
    ) {
      setError(
        "Total spaces must be a number greater than zero."
      );
      return;
    }


    const t0 = timeToMinutes(form.t0);
    const t1 = timeToMinutes(form.t1);
    const t = timeToMinutes(form.t);

    const y0 = Number(form.y0);
    const y1 = Number(form.y1);


    // Both readings must be in chronological order.
    if (t0 >= t1) {
      setError(
        "The second time must be later than the first, on the same day."
      );
      return;
    }


    // Interpolation is only allowed inside the reading interval.
    if (t < t0 || t > t1) {
      setError(
        "Pick a time between your two readings."
      );
      return;
    }


    // Do not allow more cars than the stated capacity.
    if (
      form.spaces !== "" &&
      (
        y0 > Number(form.spaces) ||
        y1 > Number(form.spaces)
      )
    ) {
      setError(
        "A car count cannot be greater than the total number of spaces."
      );
      return;
    }


    const readings =
      `t0=${t0}&y0=${y0}&t1=${t1}&y1=${y1}`;


    try {

      // Lab 7: interpolation.
      const occupancy = await apiFetch(
        `/interpolate?${readings}&t=${t}`
      );


      // Lab 8: first finite difference.
      const rate = await apiFetch(
        `/rate?${readings}`
      );


      setResult({
        cars: wholeNumber(occupancy.occupancy),
        perHour: wholeNumber(
          rate.rate_per_minute * 60
        ),
      });

    } catch (err) {
      setError(err.message);
    }
  }


  return (
    <div className="card">

      <h2>How many cars were parked at a certain time?</h2>

      <p className="help">
        Enter two car counts. We estimate the count at a time
        between them. Use readings from 8:00 AM to 4:30 PM
        on the same day.
      </p>


      <button
        type="button"
        className="btn secondary small"
        onClick={loadExample}
      >
        Try an example
      </button>


      <form onSubmit={submit}>

        <Step number="1" title="First count">

          <ClockField
            label="Time"
            value={form.t0}
            onChange={setTime("t0")}
          />


          <label>
            Cars parked

            <input
              type="number"
              min="0"
              step="any"
              value={form.y0}
              onChange={change("y0")}
              required
            />
          </label>

        </Step>


        <Step number="2" title="Second count (later)">

          <ClockField
            label="Time"
            value={form.t1}
            onChange={setTime("t1")}
          />


          <label>
            Cars parked

            <input
              type="number"
              min="0"
              step="any"
              value={form.y1}
              onChange={change("y1")}
              required
            />
          </label>

        </Step>


        <Step number="3" title="What do you want to know?">

          <ClockField
            label="Time to check"
            value={form.t}
            onChange={setTime("t")}
          />


          <label>
            Total spaces (optional)

            <input
              type="number"
              min="1"
              step="1"
              value={form.spaces}
              onChange={change("spaces")}
            />
          </label>


          <button className="btn" type="submit">
            Show answer
          </button>

        </Step>

      </form>


      {result && (

        <div className="result">

          <BigResult
            label={`At ${formatTime(form.t)}`}
            value={`About ${result.cars} cars parked`}
          />


          {form.spaces !== "" && (

            <p>
              <strong>
                {
                  Math.max(
                    0,
                    wholeNumber(Number(form.spaces)) - result.cars
                  )
                } spaces
              </strong>{" "}
              were free.
            </p>

          )}


          <p>

            {result.perHour > 0 &&
              `The car park was filling up by about ${result.perHour} cars per hour.`}

            {result.perHour < 0 &&
              `The car park was emptying by about ${-result.perHour} cars per hour.`}

            {result.perHour === 0 &&
              "The number of cars was staying about the same."}

          </p>


          <button
            className="btn secondary"
            type="button"
            onClick={() =>
              askAssistant(
                `Explain this simply: about ${result.cars} cars were parked at ${formatTime(form.t)}.`
              )
            }
          >
            Ask the assistant about this
          </button>


          <HowIsThis text="We draw a straight line between your two counts and read the value at your chosen time (first-order Lagrange interpolation)." />

        </div>

      )}


      <ErrorBox error={error} />

    </div>
  );
}


// ═══════════════════════════════════════════════════════════════════════════
// CARD 2: Summarise one day
// ═══════════════════════════════════════════════════════════════════════════

const DAY_EXAMPLE = [
  { time: "09:00", cars: 100 },
  { time: "09:30", cars: 160 },
  { time: "10:00", cars: 180 },
  { time: "10:30", cars: 150 },
  { time: "11:00", cars: 170 },
];


function DayReviewCard() {
  const { askAssistant } = useAuth();

  const [rows, setRows] = useState(DAY_EXAMPLE);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);


  // Any table change clears the previous answer.
  function update(nextRows) {
    setRows(nextRows);
    setResult(null);
    setError(null);
  }


  function setCell(index, key, value) {
    update(
      rows.map((row, rowIndex) =>
        rowIndex === index
          ? { ...row, [key]: value }
          : row
      )
    );
  }


  async function submit(event) {
    event.preventDefault();

    setError(null);
    setResult(null);


    // A peak needs a reading before it and one after it.
    if (rows.length < 3) {
      setError("Enter at least three readings.");
      return;
    }


    // All manually entered readings must be in the dataset's
    // documented operating window.
    if (
      rows.some(
        (row) => !isWithinOperatingHours(row.time)
      )
    ) {
      setError(
        "Every reading must be between 8:00 AM and 4:30 PM."
      );
      return;
    }


    if (
      rows.some(
        (row) => !validNonNegativeNumber(row.cars)
      )
    ) {
      setError(
        "Enter a valid non-negative car count for every reading."
      );
      return;
    }


    const times = rows.map(
      (row) => timeToMinutes(row.time)
    );


    // Readings must be strictly chronological.
    if (
      times.some(
        (minute, index) =>
          index > 0 && minute <= times[index - 1]
      )
    ) {
      setError(
        "Each time must be later than the one above it."
      );
      return;
    }


    const values = rows.map(
      (row) => Number(row.cars)
    );


    const body = {
      times,
      values,
      max_gap: 120,
    };


    try {

      // Lab 8: peak detection.
      // Lab 10: trapezoidal rule.
      const [peakResponse, utilizationResponse] =
        await Promise.all([
          postJson("/peaks", body),
          postJson("/utilization", body),
        ]);


      // If there are several peaks, show the one with
      // the largest recorded occupancy.
      let peak = null;

      for (const minute of peakResponse.peak_times) {

        const cars = values[times.indexOf(minute)];

        if (
          cars !== undefined &&
          (!peak || cars > peak.cars)
        ) {
          peak = { minute, cars };
        }
      }


      setResult({
        peak,
        average: averageCars(
          utilizationResponse.space_hours,
          times
        ),
      });

    } catch (err) {
      setError(err.message);
    }
  }


  const chartData = rows.map((row) => ({
    time: row.time,
    cars:
      row.cars === ""
        ? 0
        : wholeNumber(Number(row.cars)),
  }));


  const peakPoint =
    result?.peak &&
    chartData.find(
      (item) =>
        timeToMinutes(item.time) === result.peak.minute
    );


  const peakText = result?.peak
    ? `Busiest at ${formatTime(result.peak.minute)}, with ${wholeNumber(result.peak.cars)} cars`
    : "No clear busiest time";


  return (
    <div className="card">

      <h2>Summarise a day</h2>

      <p className="help">
        Enter at least three readings, from earliest to latest. Keep all
        readings on the same day and between 8:00 AM and
        4:30 PM, or use the example.
      </p>


      <form onSubmit={submit}>

        <table className="rows-table">

          <thead>
            <tr>
              <th>Time</th>
              <th>Cars parked</th>
              <th><span className="sr-only">Remove</span></th>
            </tr>
          </thead>


          <tbody>

            {rows.map((row, index) => (

              <tr key={index}>

                <td>
                  <ClockField
                    label={`Time of reading ${index + 1}`}
                    hideLabel
                    value={row.time}
                    onChange={(value) =>
                      setCell(index, "time", value)
                    }
                  />
                </td>


                <td>
                  <input
                    type="number"
                    aria-label={`Cars parked at reading ${index + 1}`}
                    min="0"
                    step="any"
                    value={row.cars}
                    onChange={(event) =>
                      setCell(index, "cars", event.target.value)
                    }
                    required
                  />
                </td>


                <td>
                  <button
                    type="button"
                    className="btn secondary small"
                    disabled={rows.length <= 3}
                    onClick={() =>
                      update(
                        rows.filter(
                          (_, rowIndex) => rowIndex !== index
                        )
                      )
                    }
                  >
                    Remove
                  </button>
                </td>

              </tr>

            ))}

          </tbody>

        </table>


        <div className="form-row">

          <button
            type="button"
            className="btn secondary"
            onClick={() =>
              update([
                ...rows,
                { time: "", cars: "" },
              ])
            }
          >
            Add a count
          </button>


          <button
            type="button"
            className="btn secondary"
            onClick={() => update(DAY_EXAMPLE)}
          >
            Use example
          </button>


          <button className="btn" type="submit">
            Summarise
          </button>

        </div>

      </form>


      {result && (

        <div className="result">

          <div className="big">
            {peakText}
          </div>


          <p>
            On average, about{" "}
            <strong>{result.average} cars</strong>{" "}
            were parked.
          </p>


          <ResponsiveContainer width="100%" height={220}>

            <LineChart data={chartData} margin={{ top: 12, right: 12 }}>

              <CartesianGrid stroke="#d3d3cb" vertical={false} />

              <XAxis
                dataKey="time"
                tickFormatter={formatTime}
              />

              <YAxis allowDecimals={false} />

              <Tooltip labelFormatter={formatTime} />

              <Line
                type="linear"
                dataKey="cars"
                stroke="#33342f"
                strokeWidth={2.5}
                name="Cars parked"
                dot
              />


              {peakPoint && (
                <ReferenceDot
                  x={peakPoint.time}
                  y={peakPoint.cars}
                  r={6}
                  fill="#f5b800"
                  stroke="#33342f"
                  strokeWidth={2}
                />
              )}

            </LineChart>

          </ResponsiveContainer>


          <button
            className="btn secondary"
            type="button"
            onClick={() =>
              askAssistant(
                `Explain this day simply: ${peakText}. On average about ${result.average} cars were parked.`
              )
            }
          >
            Ask the assistant about this
          </button>


          <HowIsThis text="The busiest time is where the count stops rising and starts falling. The average is the area under the graph in car-hours (trapezoidal rule) divided by the hours covered. Gaps longer than two hours are not included in the utilization calculation." />

        </div>

      )}


      <ErrorBox error={error} />

    </div>
  );
}


// ═══════════════════════════════════════════════════════════════════════════
// CARD 3: When will the car park be full?
// ═══════════════════════════════════════════════════════════════════════════

function FullWhenCard() {
  const { askAssistant } = useAuth();

  const [form, setForm] = useState({
    now: "10:00",
    cars: "100",
    spaces: "200",
    perHour: "120",
  });

  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);


  function change(key) {
    return (event) => {
      setForm((previous) => ({
        ...previous,
        [key]: event.target.value,
      }));

      setResult(null);
      setError(null);
    };
  }


  // The clock hands back a value, not an input event.
  function setTime(key) {
    return (value) => change(key)({ target: { value } });
  }


  async function submit(event) {
    event.preventDefault();

    setError(null);
    setResult(null);


    if (!isWithinOperatingHours(form.now)) {
      setError(
        "The starting time must be between 8:00 AM and 4:30 PM."
      );
      return;
    }


    if (
      !validNonNegativeNumber(form.cars) ||
      !validNonNegativeNumber(form.spaces) ||
      !validFiniteNumber(form.perHour)
    ) {
      setError(
        "Enter valid numbers for the car count, capacity and hourly rate."
      );
      return;
    }


    const currentCars = Number(form.cars);
    const capacity = Number(form.spaces);
    const changePerHour = Number(form.perHour);


    if (capacity <= 0) {
      setError("Total spaces must be greater than zero.");
      return;
    }


    if (currentCars > capacity) {
      setError(
        "The number of parked cars cannot exceed the total spaces."
      );
      return;
    }


    // The car park is already full.
    if (currentCars === capacity) {
      setResult({
        minutes: 0,
        alreadyFull: true,
      });
      return;
    }


    const startMinute = timeToMinutes(form.now);

    // Only search from the selected time until 16:30.
    const remainingMinutes =
      CLOSE_MINUTES - startMinute;


    if (remainingMinutes <= 0) {
      setResult({
        minutes: null,
        alreadyFull: false,
      });
      return;
    }


    try {

      const data = await apiFetch(
        `/time-to-capacity?current=${encodeURIComponent(currentCars)}` +
        `&rate_per_minute=${encodeURIComponent(changePerHour / 60)}` +
        `&capacity=${encodeURIComponent(capacity)}` +
        `&t_start=0&t_end=${encodeURIComponent(remainingMinutes)}`
      );


      setResult({
        minutes: data.minutes_to_full,
        alreadyFull: false,
      });

    } catch (err) {
      setError(err.message);
    }
  }


  let answer = null;

  if (
    result &&
    result.minutes !== null &&
    result.minutes !== undefined
  ) {
    const { time } = addMinutes(
      form.now,
      wholeNumber(result.minutes)
    );

    answer = formatTime(time);
  }


  return (
    <div className="card">

      <h2>When will the car park be full?</h2>

      <p className="help">
        Estimate when capacity will be reached before 4:30 PM,
        assuming the number of parked cars changes at a constant rate.
      </p>


      <form onSubmit={submit}>

        <Step number="1" title="Starting point">

          <ClockField
            label="Time"
            value={form.now}
            onChange={setTime("now")}
          />


          <label>
            Cars parked

            <input
              type="number"
              min="0"
              step="any"
              value={form.cars}
              onChange={change("cars")}
              required
            />
          </label>


          <label>
            Total spaces

            <input
              type="number"
              min="1"
              step="1"
              value={form.spaces}
              onChange={change("spaces")}
              required
            />
          </label>

        </Step>


        <Step number="2" title="Rate of change">

          <label>
            Net change in parked cars per hour

            <input
              type="number"
              step="any"
              value={form.perHour}
              onChange={change("perHour")}
              required
            />
          </label>


          <button className="btn" type="submit">
            Show answer
          </button>

        </Step>

      </form>


      {result && (

        <div className="result">

          {result.alreadyFull ? (

            <div className="big">
              The car park is already full.
            </div>

          ) : answer ? (

            <>
              <BigResult
                label="Full at about"
                value={answer}
              />

              <p>
                That is{" "}
                <strong>{formatDuration(result.minutes)}</strong>{" "}
                from the starting time.
              </p>
            </>

          ) : (

            <div className="big">
              It will not reach capacity before 4:30 PM.
            </div>

          )}


          <button
            className="btn secondary"
            type="button"
            onClick={() =>
              askAssistant(
                result.alreadyFull
                  ? "Explain simply: the car park is already full."
                  : answer
                    ? `Explain this simply: the car park will be full at about ${answer}.`
                    : "Explain this simply: the car park will not fill before 4:30 PM."
              )
            }
          >
            Ask the assistant about this
          </button>


          <HowIsThis text="We apply bisection to the straight-line occupancy estimate, searching only between the starting time and 4:30 PM. If the estimated count does not reach capacity in that window, no filling time is returned." />

        </div>

      )}


      <ErrorBox error={error} />

    </div>
  );
}


// ═══════════════════════════════════════════════════════════════════════════
// Main Calculator tab
// ═══════════════════════════════════════════════════════════════════════════

export default function Calculator() {
  return (
    <>
      <h1>Work it out from your own counts</h1>
      <FullnessCard />
      <DayReviewCard />
      <FullWhenCard />
    </>
  );
}
