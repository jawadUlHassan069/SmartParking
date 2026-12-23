/** Forecast tab — from one recorded reading to a later time the same day. */

import { useEffect, useState } from "react";

import { apiFetch } from "../api";
import { useAuth } from "../AuthContext";
import { friendlyError } from "../errors";
import { timeToMinutes, minutesToTime } from "../timeUtils";
import {
  clockOf, displayName, formatCount, formatDuration, formatTime, inOpeningHours,
  levelName, readAvailability, wholeNumber, DATA_START, DATA_END, CLOSE_TIME,
} from "../format";
import ClockField from "../ClockField";

const CLOSE_MINUTES = timeToMinutes(CLOSE_TIME);

/** One hour after the reading, but never past closing. */
function suggestTarget(timestamp) {
  return minutesToTime(Math.min(timeToMinutes(clockOf(timestamp)) + 60, CLOSE_MINUTES));
}

function FillText({ result, anchorTime }) {
  const target = levelName(result.full_level);
  if (result.minutes_until_full === null) {
    return (
      <p>
        From the {formatTime(anchorTime)} reading, it is not expected to
        get {target} before 4:30 PM. A busy day can still fill it.
      </p>
    );
  }
  if (result.minutes_until_full === 0) {
    return <p>It was already {target} at {formatTime(anchorTime)}.</p>;
  }
  return (
    <p>
      It is expected to get {target} about{" "}
      <strong>{formatDuration(result.minutes_until_full)}</strong> after
      the {formatTime(anchorTime)} reading, at{" "}
      {formatTime(timeToMinutes(anchorTime) + result.minutes_until_full)}.
    </p>
  );
}

export default function Forecast() {
  const { askAssistant, username, forecastFor, setForecastFor } = useAuth();

  // Opened from the slot view? Start from that car park, day and reading.
  const [start] = useState(forecastFor);
  useEffect(() => { setForecastFor(null); }, [setForecastFor]);

  const [facilities, setFacilities] = useState([]);
  const [loadingFac, setLoadingFac] = useState(true);
  const [selectedId, setSelectedId] = useState(start ? String(start.facilityId) : "");
  const [day, setDay] = useState(start ? start.day : DATA_START);

  const [readings, setReadings] = useState([]);
  const [readingsFor, setReadingsFor] = useState("");
  const [anchorTimestamp, setAnchorTimestamp] = useState("");
  const [targetTime, setTargetTime] = useState("");

  const [answer, setAnswer] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const wanted = `${selectedId}/${day}`;
  const loadingReadings = readingsFor !== wanted && !error;

  function clearAnswer() {
    setAnswer(null);
    setError(null);
  }

  useEffect(() => {
    apiFetch("/facilities")
      .then((data) => {
        setFacilities(data);
        if (data.length > 0) setSelectedId((id) => id || String(data[0].facility_id));
      })
      .catch((e) => setError(e.message))
      .finally(() => setLoadingFac(false));
  }, []);

  // Readings for this car park and day.
  useEffect(() => {
    if (!selectedId || !day) return undefined;
    const control = new AbortController();

    apiFetch(
      `/facilities/${selectedId}/occupancy?start=${day}T00:00:00&end=${day}T23:59:59`,
      { signal: control.signal },
    )
      .then((data) => {
        // The last reading of the day has nothing after it to forecast.
        const usable = data.records.filter(
          (r) => inOpeningHours(r.timestamp) && clockOf(r.timestamp) < CLOSE_TIME);
        setReadings(usable);
        setReadingsFor(`${selectedId}/${day}`);
        setAnswer(null);
        setError(null);

        // Start from the second reading: the first one has no trend behind it.
        const asked = usable.find((r) => r.timestamp === start?.asOf);
        const first = asked || usable[1] || usable[0];
        setAnchorTimestamp(first ? first.timestamp : "");
        setTargetTime(first ? suggestTarget(first.timestamp) : "");
      })
      .catch((e) => { if (e.name !== "AbortError") setError(e.message); });

    return () => control.abort();
  }, [selectedId, day, start]);

  const facility = facilities.find((f) => String(f.facility_id) === selectedId);
  const anchorTime = anchorTimestamp ? clockOf(anchorTimestamp) : "";

  async function check() {
    clearAnswer();
    if (!anchorTimestamp || !targetTime) {
      setError("Choose a car park, day, known reading and time.");
      return;
    }
    if (targetTime <= anchorTime) {
      setError("Choose a time after the known reading.");
      return;
    }

    setLoading(true);
    const base = `/facilities/${selectedId}/availability?at=${day}T${targetTime}:00`;
    try {
      // The forecast uses only what was known at the reading. The second call
      // uses the whole day's readings, so the two can be compared.
      const [forecast, recorded] = await Promise.all([
        apiFetch(`${base}&as_of=${encodeURIComponent(anchorTimestamp)}`),
        apiFetch(base).catch(() => null),
      ]);
      setAnswer({
        ...forecast,
        ...readAvailability(forecast),
        recorded: recorded?.source === "interpolated" ? readAvailability(recorded) : null,
      });
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  if (loadingFac) return <p className="loading">Loading car parks</p>;

  // A straight line from the day's first reading is flat. That is missing
  // information, not a prediction that spaces will stay free.
  const noTrend = answer && answer.source !== "model"
    && readings[0]?.timestamp === anchorTimestamp;

  return (
    <>
      <h1>Will there be space later?</h1>
      <div className="card">
        <p className="help">
          Pick a recorded reading from 4 Oct to 19 Dec 2016, then a later time that day.
          This is not live availability.
        </p>

        <div className="form-row">
          <label>
            Car park
            <select value={selectedId}
                    onChange={(e) => { setSelectedId(e.target.value); clearAnswer(); }}>
              {facilities.map((f) => (
                <option key={f.facility_id} value={f.facility_id}>
                  {displayName(f)} ({formatCount(f.capacity)} spaces)
                </option>
              ))}
            </select>
          </label>

          <label>
            Day
            <input type="date" min={DATA_START} max={DATA_END} value={day}
                   onChange={(e) => {
                     if (e.target.value) { setDay(e.target.value); clearAnswer(); }
                   }} />
          </label>

          <label>
            Known reading
            <select value={anchorTimestamp} disabled={loadingReadings || readings.length === 0}
                    onChange={(e) => {
                      setAnchorTimestamp(e.target.value);
                      setTargetTime(suggestTarget(e.target.value));
                      clearAnswer();
                    }}>
              {readings.map((r) => (
                <option key={r.timestamp} value={r.timestamp}>
                  {formatTime(clockOf(r.timestamp))}, {formatCount(wholeNumber(r.occupied_spaces))} cars
                </option>
              ))}
            </select>
          </label>

          <ClockField
            label="Forecast for" value={targetTime}
            min={anchorTime ? minutesToTime(timeToMinutes(anchorTime) + 1) : undefined}
            disabled={loadingReadings || readings.length === 0}
            onChange={(value) => { setTargetTime(value); clearAnswer(); }}
          />

          <button type="button" className="btn" onClick={check}
                  disabled={loading || loadingReadings || readings.length === 0}>
            {loading ? "Checking" : "Check forecast"}
          </button>
        </div>

        {loadingReadings && <p className="hint">Loading readings for this day</p>}

        {!loadingReadings && readings.length === 0 && !error && (
          <div className="notice">
            No readings for {displayName(facility)} on this day between 8:00 AM and 4:30 PM.
            Try another day.
          </div>
        )}

        {error && <div className="result error">{friendlyError(error)}</div>}

        {noTrend && (
          <div className="result">
            <span className="badge unknown">Too early to tell</span>
            <p>
              {formatTime(anchorTime)} is the first reading of the day, so there is no trend
              to follow yet. Choose a later known reading.
            </p>
          </div>
        )}

        {answer && !noTrend && (
          <div className="result">
            <span className={`badge ${answer.level}`}>{answer.word}</span>

            <div className="big">
              About {formatCount(answer.free)} of {formatCount(answer.capacity)} spaces free
              at {formatTime(targetTime)}
            </div>

            <p>That is {formatCount(answer.taken)} cars parked.</p>
            <FillText result={answer} anchorTime={anchorTime} />

            {answer.recorded && (
              <p>
                The readings from that day show{" "}
                <strong>{formatCount(answer.recorded.taken)} cars</strong> at this time,
                so the forecast was {Math.abs(answer.recorded.taken - answer.taken) === 0
                  ? "exact"
                  : `off by ${formatCount(Math.abs(answer.recorded.taken - answer.taken))}`}.
              </p>
            )}

            <p className="hint">
              {answer.source === "model"
                ? `From the trained model. On days it had never seen, it missed by about ${
                    formatCount(Math.round(answer.typical_error))} cars at this distance.`
                : "A straight line through the last two readings. The trained model does not cover this car park."}
            </p>

            <button type="button" className="btn secondary" onClick={() => askAssistant(
              `Explain simply: ${displayName(facility)} on ${day}, using the reading at ` +
              `${formatTime(anchorTime)}, was estimated to have ${answer.taken} cars at ` +
              `${formatTime(targetTime)} and ${answer.free} spaces free.`)}>
              Ask the assistant about this
            </button>
            {!username && <p className="hint">You need to sign in to use the assistant.</p>}
          </div>
        )}
      </div>
    </>
  );
}
