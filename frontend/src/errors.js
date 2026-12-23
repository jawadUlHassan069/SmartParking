/**
 * errors.js — one mapping from raw backend error text to friendly sentences.
 *
 * If the message is unknown, fall back to the raw text so nothing is swallowed.
 */

const FRIENDLY_ERRORS = {
  "t0 and t1 must be different times":
    "The two readings need to be at different times.",
  "t is outside [t0, t1]: that would be extrapolation":
    "The time you chose falls outside the two readings. Pick a time between them.",
  "times must be in increasing order":
    "The readings are out of order — enter them from earliest to latest.",
  "times and values must be the same length":
    "The times and the car counts don't line up. Check the rows you entered.",
  "f(a) and f(b) have the same sign: no root guaranteed":
    "With these numbers the car park does not reach its total within the window you set.",
  "Failed to fetch":
    "Can't reach the server. Check that the backend is running, then try again.",
  "NetworkError":
    "Can't reach the server. Check that the backend is running, then try again.",
  "Need at least 2 readings on the same day":
    "There are not enough readings for this car park on that day. Try another day.",
  "No readings exist for this car park":
    "There are no readings for this car park on that day. Try another day.",
};

export function friendlyError(raw) {
  if (!raw) return "Something went wrong. Please try again.";
  // Exact match first, then substring match for messages with extra detail.
  if (FRIENDLY_ERRORS[raw]) return FRIENDLY_ERRORS[raw];
  for (const key of Object.keys(FRIENDLY_ERRORS)) {
    if (raw.includes(key)) return FRIENDLY_ERRORS[key];
  }
  return raw;
}
