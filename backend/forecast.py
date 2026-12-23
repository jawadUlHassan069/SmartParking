"""
SmartPark - Same-day forecasting.

Uses the trained model (ml_model.py) when its file is present and the car
park was in its training data. Otherwise uses the latest one or two readings
from the anchor's calendar day to generate a straight-line forecast.

Rules:
- Never use readings from a previous day.
- Only use readings between 08:00 and 16:30.
- Never forecast beyond 16:30.
- Use the first finite difference for the occupancy rate.
- Do not clip the forecast at capacity because bisection needs
  to detect when the forecast crosses the capacity threshold.

The public function signature is the same for both sources.
"""

from datetime import datetime, time
import math

import na_engine as na
import ml_model


# ═══════════════════════════════════════════════════════════════════════════
# OPERATING HOURS
# ═══════════════════════════════════════════════════════════════════════════

OPENING_TIME = time(8, 0)
CLOSING_TIME = time(16, 30)


# ═══════════════════════════════════════════════════════════════════════════
# AVAILABILITY STATUS THRESHOLDS
# ═══════════════════════════════════════════════════════════════════════════

STATUS_LIMITED_THRESHOLD = 0.10
STATUS_FULL_THRESHOLD = 0.0

# Time-to-full looks for the first crossing in steps of this many minutes.
SEARCH_STEP_MINUTES = 5.0


def full_level(source: str) -> float:
    """
    Share of capacity that counts as full for a forecast source.

    The straight line can reach 100%. The trained model almost never outputs
    exactly 100%, so its forecasts count as full from ml_model.FULL_LEVEL.
    """

    return ml_model.FULL_LEVEL if source == "model" else 1.0


def first_time_at(forecast, level: float, horizon: float):
    """
    First minute in [0, horizon] when forecast reaches level, or None.

    A car park can fill at midday and be half empty again by closing time.
    Comparing only the two ends of the day would miss that, so we step
    through the window to bracket the first crossing, then use bisection
    (Lab 4) inside that bracket.
    """

    if forecast(0.0) >= level:
        return 0.0

    start = 0.0

    while start < horizon:

        end = min(start + SEARCH_STEP_MINUTES, horizon)

        if forecast(end) >= level:
            return na.time_to_capacity(forecast, level, start, end)

        start = end

    return None


# ═══════════════════════════════════════════════════════════════════════════
# VALIDATION
# ═══════════════════════════════════════════════════════════════════════════

def _validate_operating_time(
    value: datetime,
    field_name: str = "time",
) -> None:
    """
    Validate a timestamp against the supported operating window.

    SmartPark uses timezone-naive local timestamps.
    """

    if not isinstance(value, datetime):
        raise ValueError(
            f"{field_name} must be a datetime value."
        )

    if value.tzinfo is not None and value.utcoffset() is not None:
        raise ValueError(
            f"{field_name} must not contain a timezone offset."
        )

    if value.time() < OPENING_TIME:
        raise ValueError(
            f"{field_name} is before the 08:00 AM opening time."
        )

    if value.time() > CLOSING_TIME:
        raise ValueError(
            f"{field_name} is after the 04:30 PM closing time."
        )


# ═══════════════════════════════════════════════════════════════════════════
# TIME CONVERSION
# ═══════════════════════════════════════════════════════════════════════════

def _to_minutes(ts: datetime) -> float:
    """
    Convert a datetime into minutes on a consistent time scale.

    This is the ONE timestamp-to-minutes conversion function
    used by the backend.

    It uses datetime arithmetic rather than datetime.timestamp()
    so naive timestamps do not depend on the operating system's
    local timezone configuration.
    """

    if not isinstance(ts, datetime):
        raise TypeError(
            "ts must be a datetime value."
        )

    if ts.tzinfo is not None and ts.utcoffset() is not None:
        raise ValueError(
            "Timezone-aware timestamps are not supported."
        )

    epoch = datetime(1970, 1, 1)

    return (
        ts - epoch
    ).total_seconds() / 60.0


# ═══════════════════════════════════════════════════════════════════════════
# MAIN FORECAST FUNCTION
# ═══════════════════════════════════════════════════════════════════════════

def get_forecast_function(
    facility_id: int,
    anchor_time: datetime,
    session,
):
    """
    Return a forecast function for a selected car park.

    The returned function has the form:

        forecast(t_minutes) -> predicted occupancy

    where t_minutes is the number of minutes after anchor_time.

    PARAMETERS
    ----------
    facility_id:
        Database ID of the selected car park.

    anchor_time:
        Starting timestamp for the forecast.

    session:
        Open SQLAlchemy database session.

    RETURNS
    -------
    forecast:
        A callable that predicts occupied spaces.

    source:
        "model" when the trained model was used,
        "placeholder" when the straight line was used.

    FORECAST LOGIC
    --------------
    1. Retrieve the facility and its capacity.
    2. Retrieve the latest two readings from the anchor's date.
    3. Calculate the first finite-difference rate.
    4. Estimate occupancy at the anchor time.
    5. Generate a straight-line forecast.
    6. Restrict predictions to the remaining operating window.

    No readings from previous dates are used.
    """

    from models import (
        OccupancyRecord,
        ParkingFacility,
    )

    # ───────────────────────────────────────────────────────────────────────
    # STEP 1: Validate anchor time
    # ───────────────────────────────────────────────────────────────────────

    _validate_operating_time(
        anchor_time,
        "Anchor time",
    )


    # ───────────────────────────────────────────────────────────────────────
    # STEP 2: Retrieve facility and capacity
    # ───────────────────────────────────────────────────────────────────────

    facility = session.get(
        ParkingFacility,
        facility_id,
    )

    if facility is None:
        raise ValueError(
            f"Facility {facility_id} not found."
        )

    capacity = float(facility.capacity)

    if not math.isfinite(capacity) or capacity <= 0:
        raise ValueError(
            f"Facility {facility_id} has an invalid capacity."
        )


    # ───────────────────────────────────────────────────────────────────────
    # STEP 3: Retrieve same-day readings
    # ───────────────────────────────────────────────────────────────────────

    day_start = datetime.combine(
        anchor_time.date(),
        OPENING_TIME,
    )

    day_end = datetime.combine(
        anchor_time.date(),
        CLOSING_TIME,
    )

    last_two = (
        session.query(OccupancyRecord)
        .filter(
            OccupancyRecord.facility_id == facility_id,

            # Same calendar day.
            OccupancyRecord.timestamp >= day_start,

            # No readings after the anchor.
            OccupancyRecord.timestamp <= anchor_time,

            # No readings outside closing time.
            OccupancyRecord.timestamp <= day_end,
        )
        .order_by(
            OccupancyRecord.timestamp.desc()
        )
        .limit(2)
        .all()
    )


    if not last_two:
        raise ValueError(
            f"No readings at or before "
            f"{anchor_time.isoformat()} "
            f"for facility {facility_id} on that day."
        )


    # The newest reading is first.
    latest = last_two[0]

    latest_occupancy = float(
        latest.occupied_spaces
    )


    # ───────────────────────────────────────────────────────────────────────
    # STEP 4: Calculate the occupancy rate
    # ───────────────────────────────────────────────────────────────────────

    if len(last_two) == 1:

        # Only one same-day reading exists.
        # There is not enough information to calculate a rate.
        # Assume occupancy remains constant.

        rate_per_minute = 0.0

    else:

        previous = last_two[1]

        # Calculate the first finite difference.
        #
        # Rate = (change in occupancy) / (change in time)
        #
        # na.rate_of_change() returns spaces per minute.

        rate_per_minute = na.rate_of_change(

            _to_minutes(previous.timestamp),

            float(previous.occupied_spaces),

            _to_minutes(latest.timestamp),

            latest_occupancy,

        )


    # ───────────────────────────────────────────────────────────────────────
    # STEP 5: Determine occupancy at the anchor time
    # ───────────────────────────────────────────────────────────────────────

    minutes_from_latest_to_anchor = (
        _to_minutes(anchor_time)
        - _to_minutes(latest.timestamp)
    )

    occupancy_at_anchor = (
        latest_occupancy
        + rate_per_minute * minutes_from_latest_to_anchor
    )


    # ───────────────────────────────────────────────────────────────────────
    # STEP 6: Determine the maximum forecast horizon
    # ───────────────────────────────────────────────────────────────────────

    closing_datetime = datetime.combine(
        anchor_time.date(),
        CLOSING_TIME,
    )

    max_horizon_minutes = max(
        0.0,

        _to_minutes(closing_datetime)
        - _to_minutes(anchor_time),
    )


    # ───────────────────────────────────────────────────────────────────────
    # STEP 7: Trained model, or the straight-line forecast
    # ───────────────────────────────────────────────────────────────────────

    model_curve = ml_model.model_forecast(
        facility.name,
        capacity,
        min(capacity, max(0.0, occupancy_at_anchor)),
        rate_per_minute,
        anchor_time,
        max_horizon_minutes,
    )


    def forecast(t_minutes: float) -> float:
        """
        Estimate occupied spaces t_minutes after the anchor.

        Formula:

            model:         predicted curve from ml_model.py
            straight line: occupancy_at_anchor + rate * t

        The result is NOT clipped at capacity.

        This is important because bisection searches for:

            forecast(t) - capacity = 0

        Clipping at capacity would hide the crossing behaviour
        needed by the numerical method.
        """

        try:
            horizon = float(t_minutes)

        except (TypeError, ValueError) as exc:
            raise ValueError(
                "t_minutes must be a finite number."
            ) from exc


        if not math.isfinite(horizon):
            raise ValueError(
                "t_minutes must be a finite number."
            )


        if horizon < 0:
            raise ValueError(
                "Forecast time cannot be before the anchor."
            )


        if horizon > max_horizon_minutes + 1e-9:
            raise ValueError(
                "Forecast time extends beyond "
                "the 04:30 PM closing time."
            )


        if model_curve is not None:
            return model_curve(
                min(horizon, max_horizon_minutes)
            )


        predicted = (
            occupancy_at_anchor
            + rate_per_minute * horizon
        )

        return predicted


    # ───────────────────────────────────────────────────────────────────────
    # STEP 8: Return forecast and source
    # ───────────────────────────────────────────────────────────────────────

    source = (
        "model"
        if model_curve is not None
        else "placeholder"
    )

    return forecast, source