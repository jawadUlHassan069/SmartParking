/**
 * Car parks tab — every car park as a bay in a parking lot, at one moment
 * of one recorded day. Choosing a bay opens that car park's whole day.
 */

import { useEffect, useState } from "react";

import { apiFetch } from "../api";
import { friendlyError } from "../errors";
import {
  formatCount, formatDay, formatTime, readAvailability, DATA_START, DATA_END,
} from "../format";
import ClockField from "../ClockField";
import ParkingLot from "../ParkingLot";
import SlotDetail from "../SlotDetail";

/** One car park at one moment. "No data" is an answer, not a failure. */
async function loadSlot(facility, at, signal) {
  try {
    const data = await apiFetch(
      `/facilities/${facility.facility_id}/availability?at=${at}`, { signal });
    return readAvailability(data);
  } catch (e) {
    if (e.status !== 400) throw e;
    return {
      note: e.message.includes("before the first")
        ? "No reading yet at this time"
        : "No readings on this day",
    };
  }
}

export default function Facilities() {
  const [facilities, setFacilities] = useState(null);
  const [day, setDay] = useState(DATA_START);
  const [time, setTime] = useState("12:00");
  const [board, setBoard] = useState({ slots: {}, at: null });
  const [selectedId, setSelectedId] = useState(null);
  const [error, setError] = useState(null);

  const at = `${day}T${time}:00`;

  useEffect(() => {
    apiFetch("/facilities").then(setFacilities).catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    if (!facilities || !day) return undefined;
    const control = new AbortController();

    Promise.all(facilities.map((f) => loadSlot(f, at, control.signal)))
      .then((answers) => {
        const slots = {};
        facilities.forEach((f, i) => { slots[f.facility_id] = answers[i]; });
        setBoard({ slots, at });
        setError(null);
      })
      .catch((e) => { if (e.name !== "AbortError") setError(e.message); });

    return () => control.abort();
  }, [facilities, day, at]);

  if (error && !facilities) return <div className="result error">{friendlyError(error)}</div>;
  if (!facilities) return <p className="loading">Loading car parks</p>;
  if (facilities.length === 0) {
    return (
      <div className="notice">
        There are no car parks yet. Put <code>dataset.csv</code> in <code>backend/data/</code>,
        run <code>python load_data.py</code> in <code>backend/</code>, then refresh this page.
      </div>
    );
  }

  // Until the new answers arrive, show no numbers rather than the old ones.
  const slots = board.at === at ? board.slots : {};
  const known = Object.values(slots).filter((s) => s.free !== undefined);
  const free = known.reduce((sum, s) => sum + s.free, 0);
  const total = known.reduce((sum, s) => sum + s.capacity, 0);
  const selected = facilities.find((f) => f.facility_id === selectedId);

  let summary = "Loading";
  if (board.at === at) {
    summary = known.length > 0
      ? `${formatCount(free)} of ${formatCount(total)} spaces were free, across the ${known.length} car parks with readings.`
      : `No readings at ${formatTime(time)} on ${formatDay(day)}. Try another time or day.`;
  }

  return (
    <>
      <section className="lot-head">
        <div>
          <h1>Where was there space to park?</h1>
          <p className="help">
            Recorded in Birmingham, 4 Oct to 19 Dec 2016. This is not live availability.
          </p>
        </div>
        <div className="form-row">
          <label>
            Day
            <input type="date" min={DATA_START} max={DATA_END} value={day}
                   onChange={(e) => { if (e.target.value) setDay(e.target.value); }} />
          </label>
          <ClockField label="Time" value={time} onChange={setTime} />
        </div>
      </section>

      {error && <div className="result error">{friendlyError(error)}</div>}

      <p className="lot-summary" aria-live="polite">{summary}</p>

      <ParkingLot
        facilities={facilities} slots={slots} selectedId={selectedId}
        onSelect={(id) => setSelectedId(id === selectedId ? null : id)}
      >
        {selected && (
          <SlotDetail
            key={selected.facility_id}
            facility={selected} slot={slots[selected.facility_id]}
            day={day} time={time} onClose={() => setSelectedId(null)}
          />
        )}
      </ParkingLot>

      <ul className="legend">
        <li><span className="key available" />Has space</li>
        <li><span className="key limited" />Nearly full, 10% or less left</li>
        <li><span className="key full" />Full</li>
        <li>Each bay is one car park. Each car mark is 10% of its spaces.</li>
      </ul>
    </>
  );
}
