// Display-only formatting. Calculations keep their decimals.
import { timeToMinutes, minutesToTime } from "./timeUtils";

// The dataset only covers these dates and hours
export const DATA_START = "2016-10-04";
export const DATA_END = "2016-12-19";

// Same window as the backend
export const OPEN_TIME = "08:00";
export const CLOSE_TIME = "16:30";

// Seconds matter: the backend rejects a reading taken at 16:30:35.
export function inOpeningHours(timestamp) {
  const clock = timestamp.slice(11, 19);
  return clock >= `${OPEN_TIME}:00` && clock <= `${CLOSE_TIME}:00`;
}

export function clockOf(timestamp) {
  return timestamp.slice(11, 16);
}

export function displayName(facility) {
  return facility?.display_name || "Selected car park";
}

export function formatCount(value) {
  return value.toLocaleString("en-GB");
}

export function formatDay(day) {
  return new Date(`${day}T00:00:00`).toLocaleDateString("en-GB", {
    weekday: "short", day: "numeric", month: "short", year: "numeric",
  });
}

/**
 * Turn an /availability answer into whole spaces and one matching status.
 *
 * Free spaces are rounded down and the rest counts as taken, so the two
 * always add up and a third of a space is never shown as a free one.
 * `estimate` is true when the number is a forecast, not based on readings
 * from both sides of the chosen time.
 */
export function readAvailability(data) {
  const free = Math.max(0, wholeNumber(data.spaces_left));
  const taken = data.capacity - free;
  const estimate = data.source !== "interpolated";
  const status = data.status || "";

  let level = "available";
  if (free === 0 || status.includes("full")) level = "full";
  else if (status.includes("limited")) level = "limited";

  const words = estimate
    ? { available: "Likely has space", limited: "Likely only a few left", full: "Likely full or nearly full" }
    : { available: "Has space", limited: "Nearly full", full: "Full" };

  return {
    free, taken, estimate, level,
    word: words[level],
    capacity: data.capacity,
    percent: Math.floor((taken / data.capacity) * 100),
  };
}

// 0.95 -> "95% full", 1 -> "full"
export function levelName(level) {
  return level < 1 ? `${Math.round(level * 100)}% full` : "full";
}

// 1499.6 -> 1499 (the tiny 1e-9 stops 119.9999999 showing as 119)
export function wholeNumber(value) {
  return Math.sign(value) * Math.floor(Math.abs(value) + 1e-9);
}

// "13:05" or 785 -> "1:05 PM"
export function formatTime(time) {
  const minutes = typeof time === "number" ? wholeNumber(time) : timeToMinutes(time);
  const [h, m] = minutesToTime(minutes).split(":").map(Number);
  return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`;
}

// 80.7 -> "1 h 20 min"
export function formatDuration(minutes) {
  const total = wholeNumber(minutes);
  const h = Math.floor(total / 60);
  const m = total % 60;
  if (h === 0) return `${m} min`;
  return m === 0 ? `${h} h` : `${h} h ${m} min`;
}

// Average cars = car-hours / hours covered (breaks over 2 hours don't count)
export function averageCars(carHours, times) {
  let covered = 0;
  for (let i = 1; i < times.length; i++) {
    const gap = times[i] - times[i - 1];
    if (gap <= 120) covered += gap;
  }
  return covered ? wholeNumber(carHours / (covered / 60)) : 0;
}
