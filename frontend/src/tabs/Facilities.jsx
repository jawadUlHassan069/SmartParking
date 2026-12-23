/** Past activity at one car park. Shows same-day history only. */

import { useState, useEffect } from "react";

import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ReferenceDot,
  ResponsiveContainer,
} from "recharts";

import { apiFetch } from "../api";
import { useAuth } from "../AuthContext";
import { timeToMinutes } from "../timeUtils";

import {
  wholeNumber,
  formatTime,
  averageCars,
  DATA_START,
  DATA_END,
} from "../format";

import { friendlyError } from "../errors";


const OPEN_TIME = "08:00";
const CLOSE_TIME = "16:30";


function displayName(facility) {
  return facility?.display_name || "Selected car park";
}


export default function Facilities() {

  const { askAssistant } = useAuth();

  const [facilities, setFacilities] = useState([]);
  const [loadingFac, setLoadingFac] = useState(true);
  const [facError, setFacError] = useState(null);

  const [selectedId, setSelectedId] = useState("");
  const [dateStr, setDateStr] = useState(DATA_START);

  const [day, setDay] = useState(null);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);


  // Load facilities.
  useEffect(() => {

    apiFetch("/facilities")
      .then((data) => {

        setFacilities(data);

        if (data.length > 0) {
          setSelectedId(String(data[0].facility_id));
        }

      })
      .catch((e) => setFacError(e.message))
      .finally(() => setLoadingFac(false));

  }, []);


  const facility = facilities.find(
    (f) => String(f.facility_id) === selectedId
  );


  async function loadDay() {

    if (!selectedId || !dateStr || !facility) return;

    setLoading(true);
    setError(null);
    setDay(null);

    const range =
      `start=${dateStr}T00:00:00&end=${dateStr}T23:59:59`;

    try {

      const [occ, ana] = await Promise.all([

        apiFetch(
          `/facilities/${selectedId}/occupancy?${range}`
        ),

        apiFetch(
          `/facilities/${selectedId}/analysis?${range}&max_gap=120`
        ),

      ]);

      // Retain the original observations in the database,
      // but show only the documented operating window.
      const records = occ.records.filter((record) => {

        const clock = record.timestamp.slice(11, 16);

        return clock >= OPEN_TIME && clock <= CLOSE_TIME;

      });


      setDay({

        records,
        analysis: ana,

        name: displayName(facility),

        capacity: facility.capacity,

        date: dateStr,

      });

    } catch (e) {

      setError(e.message);

    } finally {

      setLoading(false);

    }
  }


  if (loadingFac) {
    return <p className="loading">Loading car parks…</p>;
  }


  if (facError) {
    return (
      <div className="result error">
        {friendlyError(facError)}
      </div>
    );
  }


  if (facilities.length === 0) {

    return (
      <div className="card">

        <div className="notice">
          No data yet. Run{" "}
          <code>python load_data.py</code> in{" "}
          <code>backend/</code>, then refresh.
        </div>

      </div>
    );
  }


  // Prepare daily summary.
  let summary = null;


  if (day && day.records.length > 0) {

    const chart = day.records.map((record) => ({

      time: record.timestamp.substring(11, 16),

      cars: wholeNumber(record.occupied_spaces),

    }));


    const busiest = chart.reduce(
      (best, item) => (
        item.cars > best.cars ? item : best
      )
    );


    const times = chart.map(
      (item) => timeToMinutes(item.time)
    );


    const average = averageCars(
      day.analysis.utilization_space_hours ?? 0,
      times
    );


    const rates = day.analysis.rates_per_minute || [];

    let fastest = null;


    if (
      rates.length > 0 &&
      rates.length === chart.length - 1
    ) {

      const i = rates.indexOf(Math.max(...rates));

      if (rates[i] > 0) {

        fastest = {

          from: chart[i].time,

          to: chart[i + 1].time,

          perHour: wholeNumber(rates[i] * 60),

        };

      }

    }


    summary = {
      chart,
      busiest,
      average,
      fastest,
    };

  }


  return (

    <>

      <div className="card">

        <h2>How busy was a car park?</h2>

        <p className="help">
          Explore historical records from 4 Oct to 19 Dec 2016,
          between 8:00 AM and 4:30 PM.
        </p>


        <div className="form-row">

          <label>
            Car park

            <select
              value={selectedId}
              onChange={(e) => {
                setSelectedId(e.target.value);
                setDay(null);
              }}
            >

              {facilities.map((f) => (

                <option
                  key={f.facility_id}
                  value={f.facility_id}
                >
                  {displayName(f)} ({f.capacity} spaces)
                </option>

              ))}

            </select>

          </label>


          <label>
            Day

            <input
              type="date"
              min={DATA_START}
              max={DATA_END}
              value={dateStr}
              onChange={(e) => {
                setDateStr(e.target.value);
                setDay(null);
              }}
            />

          </label>


          <button
            className="btn"
            onClick={loadDay}
            disabled={loading || !selectedId}
          >
            {loading ? "Loading…" : "Show this day"}
          </button>

        </div>

      </div>


      {error && (

        <div className="result error">
          {friendlyError(error)}
        </div>

      )}


      {day && !summary && (

        <div className="notice">
          No readings during the documented hours for that day.
          Try another day.
        </div>

      )}


      {summary && (

        <div className="card">

          <h2>Summary of the day</h2>


          <div className="result">

            <div className="big">
              Busiest at{" "}
              {formatTime(summary.busiest.time)}, with{" "}
              {summary.busiest.cars} cars
            </div>


            <p>
              On average, about{" "}
              <strong>
                {summary.average} of {day.capacity} spaces
              </strong>{" "}
              were in use.
            </p>


            {summary.fastest && (

              <p>

                It filled fastest between{" "}

                {formatTime(summary.fastest.from)} and{" "}

                {formatTime(summary.fastest.to)}, at about{" "}

                {summary.fastest.perHour} cars per hour.

              </p>

            )}

          </div>


          <ResponsiveContainer width="100%" height={260}>

            <LineChart data={summary.chart}>

              <CartesianGrid strokeDasharray="3 3" />

              <XAxis
                dataKey="time"
                tickFormatter={formatTime}
              />

              <YAxis
                domain={[0, day.capacity]}
                allowDecimals={false}
              />

              <Tooltip labelFormatter={formatTime} />

              <Line
                type="linear"
                dataKey="cars"
                stroke="#0f3460"
                dot={false}
                name="Cars parked"
              />

              <ReferenceDot
                x={summary.busiest.time}
                y={summary.busiest.cars}
                r={6}
                fill="#e74c3c"
              />

            </LineChart>

          </ResponsiveContainer>


          <button
            className="btn secondary"
            onClick={() => askAssistant(

              `Explain simply: ${day.name} on ${day.date} ` +
              `was busiest at ${formatTime(summary.busiest.time)} ` +
              `with ${summary.busiest.cars} cars.`

            )}
          >
            Ask the assistant about this
          </button>

        </div>

      )}

    </>

  );
}