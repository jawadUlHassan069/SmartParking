"""
SmartPark - Forecasting Service

Connects the trained ML model with the existing Numerical Analysis Engine.

Public function:
    get_forecast_function(facility_id, anchor_time, session)

Returns:
    forecast_function, source

The returned forecast function accepts minutes after the anchor
and returns predicted occupied parking spaces.

Possible sources:
    "model"        - trained Random Forest model
    "placeholder"  - straight-line fallback

The forecast never crosses calendar dates or closing time.
"""

from __future__ import annotations

import logging
import math
import threading

from bisect import bisect_right
from datetime import datetime, time

import na_engine as na

from ml.config import (
    MODEL_DIR,
    FORECAST_STEP_MINUTES,
)


logger = logging.getLogger("smartpark.forecast")


# ============================================================
# OPERATING HOURS
# ============================================================

OPENING_TIME = time(8, 0)
CLOSING_TIME = time(16, 30)


# ============================================================
# AVAILABILITY THRESHOLDS
# ============================================================

STATUS_LIMITED_THRESHOLD = 0.10
STATUS_FULL_THRESHOLD = 0.0


# ============================================================
# ML MODEL CACHE
# ============================================================

_CACHED_MODEL = None
_MODEL_LOAD_ATTEMPTED = False
_MODEL_LOAD_LOCK = threading.Lock()


def _load_model_once():
    """
    Load the ML model once per backend process.

    If loading fails, return None and allow placeholder
    forecasting to be used instead.

    Restart the backend after replacing the model files.
    """

    global _CACHED_MODEL
    global _MODEL_LOAD_ATTEMPTED

    if _MODEL_LOAD_ATTEMPTED:
        return _CACHED_MODEL

    with _MODEL_LOAD_LOCK:

        if _MODEL_LOAD_ATTEMPTED:
            return _CACHED_MODEL

        try:

            from ml.predict import ForecastModel

            _CACHED_MODEL = ForecastModel.load(
                MODEL_DIR
            )

            logger.info(
                "SmartPark ML model loaded: %s",
                _CACHED_MODEL.model_name,
            )

        except Exception:

            _CACHED_MODEL = None

            logger.exception(
                "Unable to load ML model. "
                "Using placeholder forecasting."
            )

        finally:

            _MODEL_LOAD_ATTEMPTED = True

    return _CACHED_MODEL


# ============================================================
# TIME CONVERSION
# ============================================================

def _to_minutes(ts: datetime) -> float:
    """
    Convert a timezone-naive datetime into absolute minutes.

    Uses datetime arithmetic instead of datetime.timestamp(),
    so results do not depend on the machine's local timezone.
    """

    if not isinstance(ts, datetime):
        raise ValueError(
            "Timestamp must be a datetime."
        )

    if ts.tzinfo is not None and ts.utcoffset() is not None:
        raise ValueError(
            "Timezone-aware timestamps are not supported."
        )

    epoch = datetime(1970, 1, 1)

    return (
        ts - epoch
    ).total_seconds() / 60.0


def validate_operating_time(
    ts: datetime,
    field_name: str = "time",
):
    """Validate a timestamp against the supported operating window."""

    _to_minutes(ts)

    if not (
        OPENING_TIME <= ts.time() <= CLOSING_TIME
    ):
        raise ValueError(
            f"{field_name} must be between 08:00 and 16:30."
        )


# ============================================================
# CONTINUOUS FORECAST CURVE
# ============================================================

def _build_curve_function(minutes, spaces):
    """
    Build a continuous occupancy function using NA interpolation.

    The forecast is only defined inside its available window.
    No extrapolation is allowed.
    """

    minutes = [
        float(value)
        for value in minutes
    ]

    spaces = [
        float(value)
        for value in spaces
    ]

    if not minutes or len(minutes) != len(spaces):
        raise ValueError(
            "Forecast arrays must be non-empty and have equal lengths."
        )

    if abs(minutes[0]) > 1e-8:
        raise ValueError(
            "Forecast must start at minute zero."
        )

    if not all(
        math.isfinite(value)
        for value in minutes + spaces
    ):
        raise ValueError(
            "Forecast contains non-finite values."
        )

    if any(
        minutes[i] >= minutes[i + 1]
        for i in range(len(minutes) - 1)
    ):
        raise ValueError(
            "Forecast times must be strictly increasing."
        )

    def forecast(t_minutes: float) -> float:
        """
        Predict occupancy at t_minutes after the anchor.

        Exact grid points return their stored prediction.
        Intermediate points use the NA Engine.
        """

        try:
            t = float(t_minutes)

        except (TypeError, ValueError) as exc:
            raise ValueError(
                "Forecast time must be numeric."
            ) from exc

        if not math.isfinite(t):
            raise ValueError(
                "Forecast time must be finite."
            )

        if (
            t < -1e-8
            or t > minutes[-1] + 1e-8
        ):
            raise ValueError(
                "Requested time is outside the available forecast window. "
                "Extrapolation is not allowed."
            )

        # First point is the actual observed reading.
        if abs(t) <= 1e-8:
            return spaces[0]

        # Return final prediction directly.
        if abs(t - minutes[-1]) <= 1e-8:
            return spaces[-1]

        index = bisect_right(
            minutes,
            t,
        ) - 1

        return float(
            na.interpolate(
                minutes[index],
                spaces[index],
                minutes[index + 1],
                spaces[index + 1],
                t,
            )
        )

    # Attach curve information for the API and bisection.
    forecast.max_horizon_minutes = float(
        minutes[-1]
    )

    forecast.curve_minutes = minutes

    forecast.curve_spaces = spaces

    return forecast


# ============================================================
# PLACEHOLDER FALLBACK
# ============================================================

def _placeholder_curve(
    capacity: float,
    anchor_time: datetime,
    last_two,
):
    """
    Create a straight-line fallback when the ML model
    cannot be used.

    The rate is calculated from the latest two readings
    from the same calendar day.

    The forecast is not upper-clipped at capacity, because
    bisection must detect when the curve crosses capacity.
    """

    latest = last_two[0]

    current_occupancy = float(
        latest.occupied_spaces
    )

    if len(last_two) == 2:

        previous = last_two[1]

        rate = na.rate_of_change(

            _to_minutes(previous.timestamp),

            float(previous.occupied_spaces),

            _to_minutes(latest.timestamp),

            current_occupancy,

        )

    else:

        # Only one same-day reading is available.
        rate = 0.0


    closing_datetime = datetime.combine(
        anchor_time.date(),
        CLOSING_TIME,
    )

    max_horizon = max(
        0.0,
        _to_minutes(closing_datetime)
        - _to_minutes(anchor_time),
    )


    step = int(FORECAST_STEP_MINUTES)

    if step <= 0:
        raise ValueError(
            "Forecast step must be positive."
        )


    number_of_steps = int(
        max_horizon // step
    )


    minutes = [
        float(index * step)
        for index in range(number_of_steps + 1)
    ]


    if not minutes:
        minutes = [0.0]


    # Include closing-time endpoint where needed.
    if (
        max_horizon - minutes[-1] > 1e-8
    ):
        minutes.append(
            float(max_horizon)
        )


    spaces = [

        max(
            0.0,
            current_occupancy + rate * t,
        )

        for t in minutes

    ]


    # Ensure the first point is exactly the actual observation.
    spaces[0] = current_occupancy


    return _build_curve_function(
        minutes,
        spaces,
    )


# ============================================================
# MAIN PUBLIC FUNCTION
# ============================================================

def get_forecast_function(
    facility_id: int,
    anchor_time: datetime,
    session,
):
    """
    Return a future occupancy function for a facility.

    PARAMETERS
    ----------
    facility_id:
        Integer primary key from ParkingFacility.

    anchor_time:
        Actual reading timestamp used as the forecast starting point.

    session:
        Active SQLAlchemy session.

    RETURNS
    -------
    forecast:
        Callable accepting minutes after anchor_time.

    source:
        "model" or "placeholder".

    IMPORTANT
    ---------
    Random Forest was trained with original UCI facility codes,
    so facility.name is passed to the model instead of the integer
    database facility_id.
    """

    from models import (
        OccupancyRecord,
        ParkingFacility,
    )


    # --------------------------------------------------------
    # STEP 1: Validate anchor time.
    # --------------------------------------------------------

    validate_operating_time(
        anchor_time,
        "Forecast anchor",
    )


    # --------------------------------------------------------
    # STEP 2: Retrieve facility.
    # --------------------------------------------------------

    facility = session.get(
        ParkingFacility,
        facility_id,
    )

    if facility is None:
        raise ValueError(
            f"Facility {facility_id} not found."
        )


    capacity = float(
        facility.capacity
    )

    if not math.isfinite(capacity) or capacity <= 0:
        raise ValueError(
            "Facility capacity must be greater than zero."
        )


    # --------------------------------------------------------
    # STEP 3: Retrieve the latest two SAME-DAY readings.
    # --------------------------------------------------------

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

            OccupancyRecord.timestamp >= day_start,

            OccupancyRecord.timestamp <= anchor_time,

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
            f"No daytime readings at or before "
            f"{anchor_time.isoformat()} for facility {facility_id}."
        )


    latest = last_two[0]


    # An anchor must be an actual observation.
    if latest.timestamp != anchor_time:
        raise ValueError(
            "Forecast anchor must match an actual recorded reading. "
            f"Latest reading is {latest.timestamp.isoformat()}."
        )


    previous = (
        last_two[1]
        if len(last_two) == 2
        else None
    )


    # --------------------------------------------------------
    # STEP 4: Calculate training-compatible anchor features.
    # --------------------------------------------------------

    try:

        from ml.features import anchor_features

        rate_now, delta = anchor_features(

            cap=capacity,

            last_ts=latest.timestamp,

            last_occ=latest.occupied_spaces,

            prev_ts=(
                previous.timestamp
                if previous is not None
                else None
            ),

            prev_occ=(
                previous.occupied_spaces
                if previous is not None
                else None
            ),

        )

    except Exception:

        logger.exception(
            "Unable to calculate ML anchor features. "
            "Using placeholder."
        )

        return (
            _placeholder_curve(
                capacity,
                anchor_time,
                last_two,
            ),
            "placeholder",
        )


    # --------------------------------------------------------
    # STEP 5: Load and use the trained model.
    # --------------------------------------------------------

    model = _load_model_once()

    if model is not None:

        try:

            minutes, spaces = model.curve(

                # Original UCI identifier.
                facility_id=facility.name,

                cap=capacity,

                rate_now=rate_now,

                delta=delta,

                last_ts=latest.timestamp,

            )


            forecast = _build_curve_function(
                minutes,
                spaces,
            )


            # The first point must be the observed occupancy.
            if not math.isclose(
                forecast(0.0),
                float(latest.occupied_spaces),
                rel_tol=0.0,
                abs_tol=1e-5,
            ):
                raise ValueError(
                    "Forecast curve does not start at the observed reading."
                )


            logger.info(
                "Generated Random Forest forecast for %s at %s.",
                facility.name,
                anchor_time.isoformat(),
            )


            return forecast, "model"


        except Exception:

            logger.exception(
                "ML forecasting failed for facility %s. "
                "Using placeholder fallback.",
                facility.name,
            )


    # --------------------------------------------------------
    # STEP 6: Fallback.
    # --------------------------------------------------------

    return (
        _placeholder_curve(
            capacity,
            anchor_time,
            last_two,
        ),
        "placeholder",
    )