// Display-only formatting. Calculations keep their decimals.
import { timeToMinutes, minutesToTime } from "./timeUtils";

// The dataset only covers these dates and hours
export const DATA_START = "2016-10-04";
export const DATA_END = "2016-12-19";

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