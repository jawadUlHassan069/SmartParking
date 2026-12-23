/** Same-day historical forecast demonstration for one car park. */

import { useState, useEffect } from "react";

import { apiFetch } from "../api";
import { useAuth } from "../AuthContext";

import {
  timeToMinutes,
  minutesToTime,
} from "../timeUtils";

import {
  wholeNumber,
  formatTime,
  formatDuration,
  DATA_START,
  DATA_END,
} from "../format";

import { friendlyError } from "../errors";


const OPEN_TIME = "08:00";
const CLOSE_TIME = "16:30";

const CLOSE_MINUTES = timeToMinutes(CLOSE_TIME);


function displayName(facility) {
  return facility?.display_name || "Selected car park";
}


function statusInfo(status) {

  const value = (status || "").toLowerCase();

  if (value.includes("full")) {
    return {
      cls: "full",
      word: "Likely full",
    };
  }

  if (value.includes("limited")) {
    return {
      cls: "limited",
      word: "Only a few spaces left",
    };
  }

  return {
    cls: "available",
    word: "A spot is likely available",
  };
}


export default function Forecast() {

  const { askAssistant, username } = useAuth();


  const [facilities, setFacilities] = useState([]);

  const [loadingFac, setLoadingFac] = useState(true);

  const [selectedId, setSelectedId] = useState("");

  const [day, setDay] = useState(DATA_START);


  const [readings, setReadings] = useState([]);

  const [anchorTimestamp, setAnchorTimestamp] = useState("");

  const [targetTime, setTargetTime] = useState("09:00");


  const [loadingReadings, setLoadingReadings] = useState(false);

  const [result, setResult] = useState(null);

  const [loading, setLoading] = useState(false);

  const [error, setError] = useState(null);


  // ---------------------------------------------------------
  // Load all car parks.
  // ---------------------------------------------------------

  useEffect(() => {

    apiFetch("/facilities")

      .then((data) => {

        setFacilities(data);

        if (data.length > 0) {

          setSelectedId(
            String(data[0].facility_id)
          );

        }

      })

      .catch((e) => setError(e.message))

      .finally(() => setLoadingFac(false));

  }, []);


  // ---------------------------------------------------------
  // Load readings for the selected car park and date.
  // ---------------------------------------------------------

  useEffect(() => {

    if (!selectedId || !day) return undefined;

    let cancelled = false;

    setLoadingReadings(true);

    setReadings([]);

    setAnchorTimestamp("");

    setResult(null);

    setError(null);


    const range =
      `start=${day}T00:00:00&end=${day}T23:59:59`;


    apiFetch(
      `/facilities/${selectedId}/occupancy?${range}`
    )

      .then((data) => {

        if (cancelled) return;


        // Use only readings within the documented hours.
        const daytimeReadings = data.records.filter((record) => {

          const clock = record.timestamp.slice(11, 16);

          return (
            clock >= OPEN_TIME &&
            clock <= CLOSE_TIME
          );

        });


        setReadings(daytimeReadings);


        // Select the first available reading by default.
        if (daytimeReadings.length > 0) {

          const firstTimestamp =
            daytimeReadings[0].timestamp;

          const firstTime =
            firstTimestamp.slice(11, 16);

          setAnchorTimestamp(firstTimestamp);


          // Suggest a target one hour after the anchor.
          const suggestedTarget = Math.min(
            timeToMinutes(firstTime) + 60,
            CLOSE_MINUTES
          );

          setTargetTime(
            minutesToTime(suggestedTarget)
          );

        }

      })

      .catch((e) => {

        if (!cancelled) {
          setError(e.message);
        }

      })

      .finally(() => {

        if (!cancelled) {
          setLoadingReadings(false);
        }

      });


    return () => {
      cancelled = true;
    };

  }, [selectedId, day]);


  // ---------------------------------------------------------
  // Selected facility and anchor.
  // ---------------------------------------------------------

  const facility = facilities.find(
    (f) => String(f.facility_id) === selectedId
  );


  const anchorRecord = readings.find(
    (record) => record.timestamp === anchorTimestamp
  );


  const anchorTime = anchorRecord
    ? anchorRecord.timestamp.slice(11, 16)
    : "";


  // ---------------------------------------------------------
  // Change the known reading.
  // ---------------------------------------------------------

  function changeAnchor(event) {

    const nextTimestamp = event.target.value;

    setAnchorTimestamp(nextTimestamp);

    setResult(null);

    setError(null);


    const nextTime = nextTimestamp.slice(11, 16);


    // Reset the target to one hour after the new anchor.
    const suggestedTarget = Math.min(
      timeToMinutes(nextTime) + 60,
      CLOSE_MINUTES
    );


    setTargetTime(
      minutesToTime(suggestedTarget)
    );

  }


  // ---------------------------------------------------------
  // Request forecast.
  // ---------------------------------------------------------

  async function check() {

    setResult(null);

    setError(null);


    if (
      !selectedId ||
      !day ||
      !anchorRecord ||
      !targetTime
    ) {

      setError(
        "Choose a car park, day, known reading and target time."
      );

      return;
    }


    if (day < DATA_START || day > DATA_END) {

      setError(
        "Choose a day between 4 Oct and 19 Dec 2016."
      );

      return;
    }


    if (targetTime <= anchorTime) {

      setError(
        "The target time must be later than the known reading time."
      );

      return;
    }


    if (
      targetTime < OPEN_TIME ||
      targetTime > CLOSE_TIME
    ) {

      setError(
        "Choose a target time between 8:00 AM and 4:30 PM."
      );

      return;
    }


    setLoading(true);


    try {

      const at = `${day}T${targetTime}:00`;

      const asOf = anchorTimestamp;


      const query =
        `at=${encodeURIComponent(at)}` +
        `&as_of=${encodeURIComponent(asOf)}`;


      const data = await apiFetch(
        `/facilities/${selectedId}/availability?${query}`
      );


      setResult(data);


    } catch (e) {

      setError(e.message);

    } finally {

      setLoading(false);

    }

  }


  if (loadingFac) {

    return (
      <p className="loading">
        Loading car parks…
      </p>
    );

  }


  // ---------------------------------------------------------
  // Prepare result display.
  // ---------------------------------------------------------

  const badge = result
    ? statusInfo(result.status)
    : null;


  const cars = result
    ? wholeNumber(result.predicted_occupancy)
    : 0;


  const free = result && facility

    ? Math.max(
        0,
        wholeNumber(
          facility.capacity - result.predicted_occupancy
        )
      )

    : 0;


  const selectedName = displayName(facility);


  // ---------------------------------------------------------
  // UI.
  // ---------------------------------------------------------

  return (

    <div className="card">

      <h2>Will I get a spot?</h2>

      <p className="help">
        Explore a same-day estimate using historical readings
        from 4 Oct to 19 Dec 2016. This is not live parking availability.
      </p>


      <div className="form-row">

        {/* Car park */}

        <label>
          Car park

          <select
            value={selectedId}
            onChange={(e) => {

              setSelectedId(e.target.value);

              setResult(null);

              setError(null);

            }}
          >

            {facilities.map((item) => (

              <option
                key={item.facility_id}
                value={item.facility_id}
              >

                {displayName(item)} ({item.capacity} spaces)

              </option>

            ))}

          </select>

        </label>


        {/* Selected date */}

        <label>
          Day

          <input
            type="date"
            min={DATA_START}
            max={DATA_END}
            value={day}
            onChange={(e) => {

              setDay(e.target.value);

              setResult(null);

              setError(null);

            }}
          />

        </label>


        {/* Actual historical reading */}

        <label>
          Known reading (as of)

          <select
            value={anchorTimestamp}
            onChange={changeAnchor}
            disabled={
              loadingReadings ||
              readings.length === 0
            }
          >

            {readings.map((record) => (

              <option
                key={record.timestamp}
                value={record.timestamp}
              >

                {formatTime(
                  record.timestamp.slice(11, 16)
                )}

                {" — "}

                {wholeNumber(record.occupied_spaces)} cars

              </option>

            ))}

          </select>

        </label>


        {/* Future target time */}

        <label>
          Predict occupancy at

          <input
            type="time"
            min={anchorTime || OPEN_TIME}
            max={CLOSE_TIME}
            value={targetTime}
            onChange={(e) => {

              setTargetTime(e.target.value);

              setResult(null);

              setError(null);

            }}
          />

        </label>


        <button
          className="btn"
          onClick={check}
          disabled={
            loading ||
            loadingReadings ||
            readings.length === 0
          }
        >

          {loading ? "Checking…" : "Check forecast"}

        </button>

      </div>


      {/* Loading state */}

      {loadingReadings && (

        <p className="hint">
          Loading readings for this day…
        </p>

      )}


      {/* No available readings */}

      {!loadingReadings &&
        readings.length === 0 &&
        !error && (

          <div className="notice">

            No readings during 8:00 AM–4:30 PM
            for this car park on that day.
            Try another day.

          </div>

        )}


      {/* Errors */}

      {error && (

        <div className="result error">
          {friendlyError(error)}
        </div>

      )}


      {/* Forecast result */}

      {result && (

        <div className="result">

          <span className={`badge ${badge.cls}`}>
            {badge.word}
          </span>


          <div className="big">
            {free} of {result.capacity} spaces free
          </div>


          <p>

            Estimated occupancy at{" "}
            {formatTime(targetTime)}:

            {" "}

            <strong>
              {cars} cars
            </strong>.

          </p>


          <p>

            {result.minutes_until_full != null

              ? <>

                  From the known reading at{" "}
                  {formatTime(anchorTime)}, the estimate
                  reaches capacity in{" "}

                  <strong>
                    {formatDuration(result.minutes_until_full)}
                  </strong>

                  , before 4:30 PM.

                </>

              : "The estimate does not reach capacity before 4:30 PM."

            }

          </p>


          <p className="hint">

            {result.source === "interpolated"

              ? "Based on recorded readings from the selected day."

              : result.source === "model"

                ? "Based on the trained forecasting model."

                : "Based on the current straight-line placeholder; the trained ML model is not connected yet."

            }

          </p>


          <button
            className="btn secondary"
            onClick={() => askAssistant(

              `Explain simply: ${selectedName} on ${day}, ` +

              `using the reading at ${formatTime(anchorTime)}, ` +

              `was estimated to have ${cars} cars at ` +

              `${formatTime(targetTime)} and ${free} spaces free.`

            )}
          >

            Ask the assistant about this

          </button>


          {!username && (

            <div className="hint">
              Log in to use the assistant.
            </div>

          )}

        </div>

      )}

    </div>

  );

}