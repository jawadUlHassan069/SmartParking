/**
 * ClockField.jsx — a time field you set on a clock face.
 *
 * Pick the hour, then the minute, by clicking or dragging round the dial.
 * With a keyboard, use the arrow keys on the hour and minute.
 *
 * SmartPark only covers 8:00 AM to 4:30 PM, so each hour on the dial can mean
 * just one time of day. AM or PM is worked out, never asked.
 *
 * value, min and max are 24-hour "HH:MM" strings, like <input type="time">.
 */

import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";

import { timeToMinutes, minutesToTime } from "./timeUtils";
import { formatTime, OPEN_TIME, CLOSE_TIME } from "./format";

const CENTRE = 110;
const DIAL_HOURS = [12, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11];

function clamp(value, low, high) {
  return Math.min(high, Math.max(low, value));
}

/** 1..7 on the dial are afternoon hours here; 8..12 are as they look. */
function dialToHour(n) {
  return n < 8 ? n + 12 : n;
}

function point(turn, radius) {
  const angle = turn * 2 * Math.PI;
  return [CENTRE + radius * Math.sin(angle), CENTRE - radius * Math.cos(angle)];
}

function Hand({ turn, length, className }) {
  const [x, y] = point(turn, length);
  return <line x1={CENTRE} y1={CENTRE} x2={x} y2={y} className={className} />;
}

function Dial({ minutes, part, low, high, onPick, onRelease }) {
  const ref = useRef(null);
  const dragging = useRef(false);

  const hour = Math.floor(minutes / 60);
  const minute = minutes % 60;

  const hourOpen = (h) => h * 60 + 59 >= low && h * 60 <= high;
  const minuteOpen = (m) => hour * 60 + m >= low && hour * 60 + m <= high;

  function pick(event) {
    const box = ref.current.getBoundingClientRect();
    const x = event.clientX - box.left - box.width / 2;
    const y = event.clientY - box.top - box.height / 2;
    const turn = (Math.atan2(x, -y) / (2 * Math.PI) + 1) % 1;

    if (part === "hour") {
      const h = dialToHour(Math.round(turn * 12) % 12 || 12);
      if (!hourOpen(h)) return false;
      onPick(clamp(h * 60 + minute, low, high));
    } else {
      const m = Math.round(turn * 60) % 60;
      if (!minuteOpen(m)) return false;
      onPick(hour * 60 + m);
    }
    return true;
  }

  return (
    <svg
      ref={ref}
      className="dial"
      viewBox="0 0 220 220"
      aria-hidden="true"
      onPointerDown={(e) => {
        e.currentTarget.setPointerCapture(e.pointerId);
        dragging.current = pick(e);
      }}
      onPointerMove={(e) => { if (dragging.current) pick(e); }}
      onPointerUp={() => {
        if (dragging.current) onRelease();
        dragging.current = false;
      }}
      onPointerCancel={() => { dragging.current = false; }}
    >
      <circle cx={CENTRE} cy={CENTRE} r="106" className="dial-face" />

      {Array.from({ length: 60 }, (_, i) => {
        const [x1, y1] = point(i / 60, 104);
        const [x2, y2] = point(i / 60, i % 5 === 0 ? 96 : 100);
        return <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} className="dial-tick" />;
      })}

      <Hand turn={(minutes / 720) % 1} length={part === "hour" ? 62 : 48}
            className={part === "hour" ? "hand hand-hour on" : "hand hand-hour"} />
      <Hand turn={minute / 60} length={part === "minute" ? 70 : 74}
            className={part === "minute" ? "hand hand-minute on" : "hand hand-minute"} />
      <circle cx={CENTRE} cy={CENTRE} r="5" className="dial-pin" />

      {DIAL_HOURS.map((n, i) => {
        const [x, y] = point(i / 12, 81);
        const isHour = part === "hour";
        const open = isHour ? hourOpen(dialToHour(n)) : minuteOpen(i * 5);
        const on = isHour ? hour === dialToHour(n) : minute === i * 5;
        return (
          <g key={n} className={`dial-num${open ? "" : " off"}${on ? " on" : ""}`}>
            <circle cx={x} cy={y} r="15" />
            <text x={x} y={y} dy="0.36em">
              {isHour ? n : String(i * 5).padStart(2, "0")}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

function ClockPopover({ start, low, high, onSet, onClose }) {
  const [minutes, setMinutes] = useState(start);
  const [part, setPart] = useState("hour");
  const [place, setPlace] = useState("");
  const box = useRef(null);
  const hourRef = useRef(null);
  const minuteRef = useRef(null);

  const [clockText, half] = formatTime(minutes).split(" ");
  const [hourText, minuteText] = clockText.split(":");

  // Keep the popover on screen, and start on the hour.
  useLayoutEffect(() => {
    const rect = box.current.getBoundingClientRect();
    const right = rect.right > document.documentElement.clientWidth - 8;
    const above = rect.bottom > window.innerHeight - 8 && rect.top - rect.height > 60;
    setPlace(`${right ? " from-right" : ""}${above ? " above" : ""}`);
    hourRef.current.focus({ preventScroll: true });
  }, []);

  useEffect(() => {
    function outside(event) {
      if (!box.current.parentElement.contains(event.target)) onClose(false);
    }
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [onClose]);

  function onKeyDown(event) {
    if (event.key === "Escape") {
      event.stopPropagation();
      onClose(true);
    }
  }

  function spin(step) {
    return (event) => {
      const by = { ArrowUp: step, ArrowDown: -step }[event.key];
      if (by) {
        event.preventDefault();
        setMinutes((m) => clamp(m + by, low, high));
      } else if (event.key === "Enter") {
        event.preventDefault();
        onSet(minutes);
      }
    };
  }

  function released() {
    if (part === "hour") {
      setPart("minute");
      minuteRef.current.focus({ preventScroll: true });
    }
  }

  return (
    <div className={`clock-pop${place}`} ref={box} role="dialog"
         aria-label="Choose a time" onKeyDown={onKeyDown}>
      <div className="clock-read">
        <span
          ref={hourRef} role="spinbutton" tabIndex={0} aria-label="Hour"
          aria-valuenow={Math.floor(minutes / 60)} aria-valuetext={`${hourText} ${half}`}
          aria-valuemin={Math.floor(low / 60)} aria-valuemax={Math.floor(high / 60)}
          className={part === "hour" ? "on" : ""}
          onFocus={() => setPart("hour")} onKeyDown={spin(60)}
        >{hourText}</span>
        <span aria-hidden="true">:</span>
        <span
          ref={minuteRef} role="spinbutton" tabIndex={0} aria-label="Minute"
          aria-valuenow={minutes % 60} aria-valuemin={0} aria-valuemax={59}
          className={part === "minute" ? "on" : ""}
          onFocus={() => setPart("minute")} onKeyDown={spin(1)}
        >{minuteText}</span>
        <span className="clock-half">{half}</span>
      </div>

      <Dial minutes={minutes} part={part} low={low} high={high}
            onPick={setMinutes} onRelease={released} />

      <div className="clock-actions">
        <button type="button" className="btn secondary" onClick={() => onClose(true)}>
          Cancel
        </button>
        <button type="button" className="btn" onClick={() => onSet(minutes)}>
          Set {formatTime(minutes)}
        </button>
      </div>
    </div>
  );
}

export default function ClockField({
  label, value, onChange, min = OPEN_TIME, max = CLOSE_TIME,
  disabled = false, hideLabel = false,
}) {
  const id = useId();
  const trigger = useRef(null);
  const [open, setOpen] = useState(false);

  const high = timeToMinutes(max);
  const low = Math.min(timeToMinutes(min), high);
  const start = clamp(value ? timeToMinutes(value) : 12 * 60, low, high);

  function close(refocus) {
    setOpen(false);
    if (refocus) trigger.current.focus();
  }

  return (
    <div className="field clock-field">
      <span id={`${id}-label`} className={hideLabel ? "sr-only" : ""}>{label}</span>
      <button
        type="button" ref={trigger} id={`${id}-value`} className="clock-trigger"
        aria-haspopup="dialog" aria-expanded={open}
        aria-labelledby={`${id}-label ${id}-value`}
        disabled={disabled} onClick={() => setOpen(!open)}
      >
        <span className={value ? "" : "empty"}>{value ? formatTime(value) : "Set time"}</span>
        <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true">
          <circle cx="10" cy="10" r="8" /><path d="M10 5.5V10l3 2" />
        </svg>
      </button>
      {open && (
        <ClockPopover
          start={start} low={low} high={high} onClose={close}
          onSet={(m) => { onChange(minutesToTime(m)); close(true); }}
        />
      )}
    </div>
  );
}
