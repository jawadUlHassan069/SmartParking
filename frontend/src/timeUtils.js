/**
 * timeUtils.js — clock-time <-> minutes-since-midnight conversions.
 *
 * The backend API works in "minutes" and "spaces". The UI works in clock
 * times ("09:30") and "cars". These two helpers are the ONLY place in the
 * frontend that converts between them.
 *
 *   timeToMinutes("09:30") -> 570
 *   minutesToTime(570)     -> "09:30"   (24-hour, zero-padded)
 */

export function timeToMinutes(hhmm) {
  const [h, m] = hhmm.split(":").map(Number);
  return h * 60 + m;
}

export function minutesToTime(totalMinutes) {
  const t = ((Math.round(totalMinutes) % 1440) + 1440) % 1440;
  const h = Math.floor(t / 60);
  const m = t % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

/**
 * Add N minutes to a clock time.
 * Returns { time, nextDay } where nextDay is true when the result passes
 * midnight, so the UI can say "tomorrow morning" in words.
 */
export function addMinutes(hhmm, minutes) {
  const total = timeToMinutes(hhmm) + minutes;
  return { time: minutesToTime(total), nextDay: total >= 1440 };
}
