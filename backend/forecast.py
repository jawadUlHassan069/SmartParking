"""
SmartPark - Forecast stub (Phase 1 placeholder)

This file defines ONE public function: get_forecast_function().
It returns a callable f(t_minutes) that predicts occupancy t minutes
after a given anchor time for a given facility.

RIGHT NOW this is a PLACEHOLDER. It uses a straight line:
  f(t) = last_occupancy + rate * t
where rate comes from the last two readings via na_engine.rate_of_change().
The result is clipped to [0, capacity].

WHERE THE REAL MODEL WILL GO:
  Replace the body of get_forecast_function() with a call to your trained
  scikit-learn (or other) model. The function signature must stay the same:
    get_forecast_function(facility_id, anchor_time) -> Callable[[float], float]
  Everything else in main.py and agent.py that calls this function will keep
  working without any other changes.
"""

from datetime import datetime

import na_engine as na


# ── Availability status thresholds ────────────────────────────────────────────
# Kept here as named constants so they appear in one place only.
# Used by main.py when computing the availability status label.
STATUS_LIMITED_THRESHOLD = 0.10   # spaces_left / capacity <= 10% -> "limited"
STATUS_FULL_THRESHOLD    = 0.0    # spaces_left <= 0              -> "likely full"


def get_forecast_function(facility_id: int, anchor_time: datetime, session):
    """
    Return a function f(t_minutes) -> predicted occupancy for a facility.

    Parameters
    ----------
    facility_id : int
        The database ID of the facility.
    anchor_time : datetime
        The 'current' time from which t_minutes is measured.
        f(0) should return approximately the occupancy at anchor_time.
    session :
        An open SQLAlchemy session (passed in so this function can read the DB).

    Returns
    -------
    f : Callable[[float], float]
        f(t) gives predicted occupancy t minutes after anchor_time.
    source : str
        "placeholder" always until the ML model is built.

    Notes
    -----
    PLACEHOLDER LOGIC:
    1. Find the last two readings at or before anchor_time.
    2. Compute the rate from those two readings (spaces per minute).
    3. Return current_occupancy + rate * t, clipped to [0, capacity].

    When you build the ML model, replace steps 1-3 with a model.predict() call.
    """
    from models import OccupancyRecord, ParkingFacility

    # Get capacity so we can clip the forecast output.
    facility = session.get(ParkingFacility, facility_id)
    if facility is None:
        raise ValueError(f"Facility {facility_id} not found")
    capacity = facility.capacity

    # Get the last two readings at or before anchor_time, newest first.
    last_two = (
        session.query(OccupancyRecord)
        .filter(
            OccupancyRecord.facility_id == facility_id,
            OccupancyRecord.timestamp <= anchor_time,
        )
        .order_by(OccupancyRecord.timestamp.desc())
        .limit(2)
        .all()
    )

    if len(last_two) == 0:
        # No readings at all before anchor_time.
        raise ValueError(
            f"No readings at or before {anchor_time} for facility {facility_id}"
        )

    if len(last_two) == 1:
        # Only one reading: rate is unknown, treat it as zero (flat line).
        current_occ = last_two[0].occupied_spaces
        rate = 0.0
    else:
        # Two readings available. Compute rate from the two most recent.
        # last_two[0] is newer, last_two[1] is older.
        r0 = last_two[0]
        r1 = last_two[1]
        t0_min = _to_minutes(r1.timestamp)
        t1_min = _to_minutes(r0.timestamp)
        rate = na.rate_of_change(t0_min, r1.occupied_spaces,
                                 t1_min, r0.occupied_spaces)
        current_occ = r0.occupied_spaces

    # ── PLACEHOLDER straight-line forecast ────────────────────────────────────
    # Replace this lambda with your model's predict call when it is ready.
    # Keep the same function signature: takes a float (minutes), returns float.
    def f(t_minutes: float) -> float:
        predicted = current_occ + rate * t_minutes
        return max(0.0, min(float(capacity), predicted))   # clip to [0, capacity]

    source = "placeholder"   # change to "model" once the ML model is wired in
    return f, source


def _to_minutes(ts: datetime) -> float:
    """
    Convert a datetime to a float (Unix seconds / 60).
    Used internally to get a consistent time scale for na_engine calls.
    This is the ONE place in the whole project that converts timestamps to minutes.
    """
    return ts.timestamp() / 60.0
