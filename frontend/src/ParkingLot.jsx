/**
 * ParkingLot.jsx — all car parks drawn as bays in one parking lot.
 *
 * One bay is one car park. The ten car marks in a bay show how much of it is
 * taken, 10% each. The data has only a total per car park, so the marks never
 * claim that a particular space is free.
 *
 * Hovering or focusing a bay shows its numbers. Choosing it opens the details
 * in the driving lane below, so the bay you chose stays where it was.
 */

import { Fragment, useEffect, useRef, useState } from "react";

import { displayName, formatCount } from "./format";

function columnsFor(width) {
  if (width >= 1080) return 10;
  if (width >= 640) return 6;
  return 3;
}

function useColumns() {
  const [columns, setColumns] = useState(() => columnsFor(window.innerWidth));
  useEffect(() => {
    const update = () => setColumns(columnsFor(window.innerWidth));
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, []);
  return columns;
}

/** Ten cars; the last one taken may be partly filled. */
function CarMarks({ share }) {
  return (
    <span className="cars" aria-hidden="true">
      {Array.from({ length: 10 }, (_, i) => {
        const fill = Math.min(1, Math.max(0, share * 10 - i));
        return <span key={i} className="car" style={{ "--fill": `${fill * 100}%` }} />;
      })}
    </span>
  );
}

function BayCard({ facility, slot }) {
  return (
    <span className="bay-card" role="presentation">
      <strong>{displayName(facility)}</strong>
      {slot?.free === undefined ? (
        <span>{slot?.note || "Loading"}</span>
      ) : (
        <>
          <span className="bay-card-word">{slot.word}</span>
          <span className="bay-card-row"><span>Spaces free</span><b>{formatCount(slot.free)}</b></span>
          <span className="bay-card-row"><span>Cars parked</span><b>{formatCount(slot.taken)}</b></span>
          <span className="bay-card-row"><span>Total spaces</span><b>{formatCount(slot.capacity)}</b></span>
          <span className="bay-card-row"><span>In use</span><b>{slot.percent}%</b></span>
          {slot.estimate && <span>Estimate: there is no later reading that day.</span>}
        </>
      )}
      <span className="bay-card-hint">Select for the whole day</span>
    </span>
  );
}

function Bay({ facility, slot, selected, onSelect, rightHalf }) {
  const number = displayName(facility).replace("Car Park ", "");
  const known = slot?.free !== undefined;

  let text = "";
  if (known) text = slot.free === 0 ? "Full" : `${formatCount(slot.free)} free`;
  else if (slot) text = "No data";

  const label = known
    ? `${displayName(facility)}: ${slot.word}, ${slot.free} of ${slot.capacity} spaces free`
    : `${displayName(facility)}: ${slot?.note || "loading"}`;

  return (
    <button
      type="button"
      className={`bay ${known ? slot.level : "unknown"}${selected ? " selected" : ""}${rightHalf ? " right-half" : ""}`}
      aria-label={label} aria-expanded={selected} onClick={onSelect}
    >
      <span className="bay-number">{number}</span>
      <CarMarks share={known ? slot.taken / slot.capacity : 0} />
      <span className="bay-text">{text}</span>
      <span className="bay-total">{known ? `of ${formatCount(slot.capacity)}` : ""}</span>
      <BayCard facility={facility} slot={slot} />
    </button>
  );
}

/** The driving lane below a row. It widens to hold the open car park. */
function Lane({ children, notch }) {
  const ref = useRef(null);
  const open = Boolean(children);

  useEffect(() => {
    if (!open) return;
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    ref.current.scrollIntoView({ block: "nearest", behavior: calm ? "auto" : "smooth" });
  }, [open]);

  return (
    <div ref={ref} className={`lane${open ? " open" : ""}`}>
      {open && <div className="lane-panel" style={{ "--notch": `${notch}%` }}>{children}</div>}
    </div>
  );
}

export default function ParkingLot({ facilities, slots, selectedId, onSelect, children }) {
  const columns = useColumns();

  const rows = [];
  for (let i = 0; i < facilities.length; i += columns) {
    rows.push(facilities.slice(i, i + columns));
  }

  return (
    <div className="lot" style={{ "--columns": columns }}>
      {rows.map((row) => {
        const index = row.findIndex((f) => f.facility_id === selectedId);
        return (
          <Fragment key={row[0].facility_id}>
            <div className="bay-row">
              {row.map((facility, i) => (
                <Bay
                  key={facility.facility_id}
                  facility={facility}
                  slot={slots[facility.facility_id]}
                  selected={i === index}
                  rightHalf={i >= columns / 2}
                  onSelect={() => onSelect(facility.facility_id)}
                />
              ))}
            </div>
            <Lane notch={((index + 0.5) / columns) * 100}>{index >= 0 ? children : null}</Lane>
          </Fragment>
        );
      })}
    </div>
  );
}
