"""
SmartPark REST API.

Thin layer between HTTP and the project's logic modules.
Numerical calculations are performed by na_engine.py.
Forecasting is delegated to forecast.py.

Historical-data rules:
- The user-facing operating window is 08:00 to 16:30.
- No calculation may join readings from different calendar dates.
- No backward extrapolation or overnight forecasting is allowed.
- The database retains the original UCI SystemCodeNumber.
- The frontend receives friendly Car Park display names.
"""

import mimetypes
from contextlib import asynccontextmanager
from datetime import date, datetime, time
from pathlib import Path
from typing import Optional

from fastapi import (
    Depends,
    FastAPI,
    HTTPException,
    Query,
    Request,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy.orm import Session

import na_engine as na
import ml_model

from db import get_session, create_all_tables

from forecast import (
    get_forecast_function,
    first_time_at,
    full_level,
    _to_minutes,
    STATUS_LIMITED_THRESHOLD,
    STATUS_FULL_THRESHOLD,
)

import auth_routes
from auth_routes import router as auth_router


# ═══════════════════════════════════════════════════════════════════════════
# CONFIGURATION
# ═══════════════════════════════════════════════════════════════════════════

OPENING_TIME = time(8, 0)
CLOSING_TIME = time(16, 30)


# ═══════════════════════════════════════════════════════════════════════════
# APPLICATION STARTUP
# ═══════════════════════════════════════════════════════════════════════════

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Create all database tables when the server starts."""

    create_all_tables()

    yield


app = FastAPI(
    title="SmartPark API",
    lifespan=lifespan,
)


# Register authentication routes.
app.include_router(auth_router)


# ═══════════════════════════════════════════════════════════════════════════
# CORS
# ═══════════════════════════════════════════════════════════════════════════

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ═══════════════════════════════════════════════════════════════════════════
# ERROR HANDLING
# ═══════════════════════════════════════════════════════════════════════════

@app.exception_handler(ValueError)
async def value_error_handler(
    request: Request,
    exc: ValueError,
):
    return JSONResponse(
        status_code=400,
        content={"error": str(exc)},
    )


# ═══════════════════════════════════════════════════════════════════════════
# REQUEST MODELS
# ═══════════════════════════════════════════════════════════════════════════

class PointsBody(BaseModel):
    """Request body for peaks and utilization endpoints."""

    times: list[float]
    values: list[float]
    max_gap: float | None = None


class ChatBody(BaseModel):
    message: str


# ═══════════════════════════════════════════════════════════════════════════
# SHARED HELPERS
# ═══════════════════════════════════════════════════════════════════════════

def _parse_datetime(value: str, field_name: str) -> datetime:
    """
    Parse an ISO datetime.

    The dataset and current API use timezone-naive timestamps.
    Offset-aware values are rejected to avoid mixing timezones.
    """

    try:
        parsed = datetime.fromisoformat(value)

    except (TypeError, ValueError) as exc:

        raise HTTPException(
            status_code=400,
            detail=f"{field_name} must be a valid ISO datetime.",
        ) from exc


    if parsed.tzinfo is not None:

        raise HTTPException(
            status_code=400,
            detail=f"{field_name} must not include a timezone offset.",
        )

    return parsed


def _parse_range_datetime(
    value: str,
    field_name: str,
    is_end: bool = False,
) -> datetime:
    """
    Accept either:
        YYYY-MM-DD
        YYYY-MM-DDTHH:MM:SS

    A date-only end value includes the entire selected day.
    """

    if len(value) == 10:

        try:
            selected_day = date.fromisoformat(value)

            if is_end:
                return datetime.combine(
                    selected_day,
                    time.max,
                )

            return datetime.combine(
                selected_day,
                time.min,
            )

        except ValueError as exc:

            raise HTTPException(
                status_code=400,
                detail=f"{field_name} must be a valid date.",
            ) from exc


    return _parse_datetime(value, field_name)


def _validate_operating_time(
    value: datetime,
    field_name: str,
):
    """Reject times outside the documented operating window."""

    if value.time() < OPENING_TIME:

        raise HTTPException(
            status_code=400,
            detail=(
                f"{field_name} is before the "
                "08:00 AM opening time."
            ),
        )


    if value.time() > CLOSING_TIME:

        raise HTTPException(
            status_code=400,
            detail=(
                f"{field_name} is after the "
                "04:30 PM closing time."
            ),
        )


def _get_facility_or_404(
    session: Session,
    facility_id: int,
):
    """Retrieve a facility or return HTTP 404."""

    from models import ParkingFacility

    facility = session.get(
        ParkingFacility,
        facility_id,
    )

    if facility is None:

        raise HTTPException(
            status_code=404,
            detail="Facility not found",
        )

    return facility


def _day_records(
    session: Session,
    facility_id: int,
    selected_day: date,
):
    """
    Retrieve one facility's readings for one calendar day.

    Only readings within 08:00-16:30 are returned.
    """

    from models import OccupancyRecord

    day_start = datetime.combine(
        selected_day,
        OPENING_TIME,
    )

    day_end = datetime.combine(
        selected_day,
        CLOSING_TIME,
    )


    return (
        session.query(OccupancyRecord)
        .filter(
            OccupancyRecord.facility_id == facility_id,
            OccupancyRecord.timestamp >= day_start,
            OccupancyRecord.timestamp <= day_end,
        )
        .order_by(
            OccupancyRecord.timestamp.asc()
        )
        .all()
    )


def _get_anchor_record(
    session: Session,
    facility_id: int,
    anchor_time: datetime,
):
    """
    Verify that the forecast anchor is an actual recorded reading.

    Returns:
        (anchor_record, all_records_for_that_day)
    """

    _validate_operating_time(
        anchor_time,
        "Known reading time",
    )

    records = _day_records(
        session,
        facility_id,
        anchor_time.date(),
    )


    for record in records:

        if record.timestamp == anchor_time:

            return record, records


    raise HTTPException(
        status_code=400,
        detail=(
            "The known reading time must match an actual "
            "recorded reading for the selected car park and day."
        ),
    )


def _latest_valid_reading(
    session: Session,
    facility_id: int,
):
    """
    Return the latest recorded reading within operating hours.

    Used when an endpoint is called without an explicit date.
    """

    from models import OccupancyRecord

    records = (
        session.query(OccupancyRecord)
        .filter(
            OccupancyRecord.facility_id == facility_id
        )
        .order_by(
            OccupancyRecord.timestamp.desc()
        )
        .all()
    )


    for record in records:

        if (
            OPENING_TIME
            <= record.timestamp.time()
            <= CLOSING_TIME
        ):

            return record


    return None


def _minutes_until_full(
    facility_id: int,
    capacity: float,
    anchor_time: datetime,
    session: Session,
):
    """
    Find the first time the forecast reaches its "full" level.

    The search window ends at 16:30 on the anchor's date.
    """

    forecast, source = get_forecast_function(
        facility_id,
        anchor_time,
        session,
    )


    closing_datetime = datetime.combine(
        anchor_time.date(),
        CLOSING_TIME,
    )


    remaining_minutes = max(
        0.0,
        _to_minutes(closing_datetime)
        - _to_minutes(anchor_time),
    )


    return first_time_at(
        forecast,
        full_level(source) * capacity,
        remaining_minutes,
    ), source


# ═══════════════════════════════════════════════════════════════════════════
# SECTION 1: BASIC NUMERICAL CALCULATOR ENDPOINTS
# These endpoints do not need the database.
# ═══════════════════════════════════════════════════════════════════════════

@app.get("/interpolate")
def interpolate(
    t0: float,
    y0: float,
    t1: float,
    y1: float,
    t: float,
):
    """Lagrange interpolation between two readings (Lab 7)."""

    return {
        "occupancy": na.interpolate(
            t0,
            y0,
            t1,
            y1,
            t,
        )
    }


@app.get("/rate")
def rate(
    t0: float,
    y0: float,
    t1: float,
    y1: float,
):
    """First finite-difference rate of change (Lab 8)."""

    result = na.rate_of_change(
        t0,
        y0,
        t1,
        y1,
    )

    trend = (
        "filling"
        if result > 0
        else "emptying"
        if result < 0
        else "steady"
    )

    return {
        "rate_per_minute": result,
        "trend": trend,
    }


@app.post("/peaks")
def peaks(body: PointsBody):
    """Find positive-to-negative rate changes (Lab 8)."""

    if len(body.times) != len(body.values):

        raise HTTPException(
            status_code=400,
            detail="Times and values must have the same length.",
        )


    if len(body.times) < 3:

        raise HTTPException(
            status_code=400,
            detail="At least 3 readings are needed to detect a peak.",
        )


    if any(
        body.times[i] >= body.times[i + 1]
        for i in range(len(body.times) - 1)
    ):

        raise HTTPException(
            status_code=400,
            detail="Times must be in strictly increasing order.",
        )


    return {
        "peak_times": na.find_peaks(
            body.times,
            body.values,
        )
    }


@app.post("/utilization")
def utilization(body: PointsBody):
    """Calculate accumulated utilization (Lab 10)."""

    if len(body.times) != len(body.values):

        raise HTTPException(
            status_code=400,
            detail="Times and values must have the same length.",
        )


    if len(body.times) < 2:

        raise HTTPException(
            status_code=400,
            detail="At least 2 readings are needed to calculate utilization.",
        )


    if any(
        body.times[i] >= body.times[i + 1]
        for i in range(len(body.times) - 1)
    ):

        raise HTTPException(
            status_code=400,
            detail="Times must be in strictly increasing order.",
        )


    if body.max_gap is not None and body.max_gap < 0:

        raise HTTPException(
            status_code=400,
            detail="max_gap cannot be negative.",
        )


    space_minutes = na.trapezoidal(
        body.times,
        body.values,
        body.max_gap,
    )

    return {
        "space_minutes": space_minutes,
        "space_hours": space_minutes / 60.0,
    }


@app.get("/time-to-capacity")
def time_to_capacity_simple(
    current: float,
    rate_per_minute: float,
    capacity: float,
    t_start: float = 0.0,
    t_end: float = 600.0,
):
    """
    Bisection on a user-entered straight-line forecast (Lab 4).

    This is the manual calculator endpoint.
    The facility-aware endpoint is defined separately below.
    """

    if capacity <= 0:

        raise HTTPException(
            status_code=400,
            detail="Capacity must be greater than zero.",
        )


    if t_end <= t_start:

        raise HTTPException(
            status_code=400,
            detail="The search window must be greater than zero.",
        )


    def forecast(minutes: float) -> float:

        return current + rate_per_minute * minutes


    result = na.time_to_capacity(
        forecast,
        capacity,
        t_start,
        t_end,
    )


    return {
        "minutes_to_full": result,
    }


# ═══════════════════════════════════════════════════════════════════════════
# SECTION 2: HEALTH
# ═══════════════════════════════════════════════════════════════════════════

@app.get("/health")
def health():
    """Quick server liveness check."""

    return {
        "status": "ok",
    }


# ═══════════════════════════════════════════════════════════════════════════
# SECTION 3: FACILITIES
# ═══════════════════════════════════════════════════════════════════════════

@app.get("/facilities")
def list_facilities(
    session: Session = Depends(get_session),
):
    """
    Return car parks with friendly display labels.

    Original UCI SystemCodeNumber remains in `name`.
    The frontend must display `display_name`, not `name`.
    """

    from models import ParkingFacility

    facilities = (
        session.query(ParkingFacility)
        .order_by(
            ParkingFacility.name.asc()
        )
        .all()
    )


    return [
        {
            "facility_id": facility.facility_id,

            # Original UCI identifier retained for compatibility.
            "name": facility.name,

            # Friendly label for the user interface.
            "display_name": f"Car Park {index:02d}",

            "capacity": facility.capacity,
        }

        for index, facility in enumerate(
            facilities,
            start=1,
        )
    ]


# ═══════════════════════════════════════════════════════════════════════════
# SECTION 4: OCCUPANCY RECORDS
# ═══════════════════════════════════════════════════════════════════════════

@app.get("/facilities/{facility_id}/occupancy")
def facility_occupancy(
    facility_id: int,
    start: Optional[str] = Query(
        None,
        description="ISO datetime or YYYY-MM-DD",
    ),
    end: Optional[str] = Query(
        None,
        description="ISO datetime or YYYY-MM-DD",
    ),
    session: Session = Depends(get_session),
):
    """
    Return historical occupancy records.

    This endpoint preserves raw observations, including records outside
    the user-facing operating window. Analysis and forecast endpoints
    apply their own same-day operating-window restrictions.
    """

    from models import OccupancyRecord

    facility = _get_facility_or_404(
        session,
        facility_id,
    )


    query = session.query(OccupancyRecord).filter(
        OccupancyRecord.facility_id == facility_id
    )


    if start:

        start_dt = _parse_range_datetime(
            start,
            "start",
        )

        query = query.filter(
            OccupancyRecord.timestamp >= start_dt
        )


    if end:

        end_dt = _parse_range_datetime(
            end,
            "end",
            is_end=True,
        )

        query = query.filter(
            OccupancyRecord.timestamp <= end_dt
        )


    if start and end and start_dt > end_dt:

        raise HTTPException(
            status_code=400,
            detail="start must be earlier than or equal to end.",
        )


    records = (
        query.order_by(
            OccupancyRecord.timestamp.asc()
        )
        .all()
    )


    return {
        "facility_id": facility_id,

        "capacity": facility.capacity,

        "records": [
            {
                "timestamp": record.timestamp.isoformat(),
                "occupied_spaces": record.occupied_spaces,
            }
            for record in records
        ],
    }


# ═══════════════════════════════════════════════════════════════════════════
# SECTION 5: HISTORICAL ANALYSIS
# ═══════════════════════════════════════════════════════════════════════════

@app.get("/facilities/{facility_id}/analysis")
def facility_analysis(
    facility_id: int,
    start: Optional[str] = Query(None),
    end: Optional[str] = Query(None),
    max_gap: float = Query(
        120.0,
        description="Gaps larger than this many minutes are skipped",
    ),
    session: Session = Depends(get_session),
):
    """
    Calculate rates, peaks and utilization.

    Each calendar date is processed independently.

    This prevents the first reading of one day from being paired
    with the last reading of the previous day.
    """

    from models import OccupancyRecord

    _get_facility_or_404(
        session,
        facility_id,
    )


    if max_gap < 0:

        raise HTTPException(
            status_code=400,
            detail="max_gap cannot be negative.",
        )


    query = session.query(OccupancyRecord).filter(
        OccupancyRecord.facility_id == facility_id
    )


    if start:

        start_dt = _parse_range_datetime(
            start,
            "start",
        )

        query = query.filter(
            OccupancyRecord.timestamp >= start_dt
        )


    if end:

        end_dt = _parse_range_datetime(
            end,
            "end",
            is_end=True,
        )

        query = query.filter(
            OccupancyRecord.timestamp <= end_dt
        )


    if start and end and start_dt > end_dt:

        raise HTTPException(
            status_code=400,
            detail="start must be earlier than or equal to end.",
        )


    raw_records = (
        query.order_by(
            OccupancyRecord.timestamp.asc()
        )
        .all()
    )


    # Group daytime readings by calendar date.
    records_by_day = {}

    for record in raw_records:

        if (
            OPENING_TIME
            <= record.timestamp.time()
            <= CLOSING_TIME
        ):

            records_by_day.setdefault(
                record.timestamp.date(),
                [],
            ).append(record)


    all_rates = []
    peak_timestamps = []

    total_space_minutes = 0.0
    days_analysed = 0


    # Perform each numerical operation separately for each day.
    for day_records in records_by_day.values():

        if len(day_records) < 2:
            continue


        times = [
            _to_minutes(record.timestamp)
            for record in day_records
        ]


        values = [
            record.occupied_spaces
            for record in day_records
        ]


        # Lab 8: finite differences.
        all_rates.extend(
            na.rates(times, values)
        )


        # Lab 8: peak detection.
        peak_minutes = na.find_peaks(
            times,
            values,
        )


        minute_to_timestamp = {
            _to_minutes(record.timestamp): record.timestamp.isoformat()
            for record in day_records
        }


        peak_timestamps.extend(
            minute_to_timestamp[minute]
            for minute in peak_minutes
            if minute in minute_to_timestamp
        )


        # Lab 10: trapezoidal rule.
        total_space_minutes += na.trapezoidal(
            times,
            values,
            max_gap=max_gap,
        )


        days_analysed += 1


    if days_analysed == 0:

        raise HTTPException(
            status_code=400,
            detail=(
                "Need at least 2 readings on the same day "
                "between 08:00 AM and 04:30 PM to compute analysis."
            ),
        )


    return {
        "facility_id": facility_id,

        "num_records": sum(
            len(day_records)
            for day_records in records_by_day.values()
        ),

        "days_analysed": days_analysed,

        "rates_per_minute": all_rates,

        "peak_timestamps": peak_timestamps,

        "utilization_space_minutes": total_space_minutes,

        "utilization_space_hours": total_space_minutes / 60.0,
    }


# ═══════════════════════════════════════════════════════════════════════════
# SECTION 6: AVAILABILITY
# ═══════════════════════════════════════════════════════════════════════════

@app.get("/facilities/{facility_id}/availability")
def facility_availability(
    facility_id: int,
    at: str = Query(
        ...,
        description="Target ISO datetime on the selected day",
    ),
    as_of: Optional[str] = Query(
        None,
        description="Actual known reading timestamp on the same day",
    ),
    session: Session = Depends(get_session),
):
    """
    Estimate parking occupancy at a selected time.

    Rules:

    1. at <= as_of:
       Use interpolation between readings from the selected date.

    2. at > as_of:
       Use forecasting from the selected actual reading.

    3. Do not extrapolate before the first reading.

    4. Do not combine readings from different dates.

    5. Do not forecast past 16:30.

    Returns capacity, predicted occupancy, spaces left, status,
    prediction source and time-to-capacity.
    """

    facility = _get_facility_or_404(
        session,
        facility_id,
    )


    if facility.capacity <= 0:

        raise HTTPException(
            status_code=400,
            detail="Facility capacity must be greater than zero.",
        )


    at_dt = _parse_datetime(
        at,
        "at",
    )

    _validate_operating_time(
        at_dt,
        "Target time",
    )


    # Retrieve only readings from the target's calendar date.
    day_records = _day_records(
        session,
        facility_id,
        at_dt.date(),
    )


    if not day_records:

        raise HTTPException(
            status_code=400,
            detail=(
                "No readings exist for this car park on the "
                "selected day during operating hours."
            ),
        )


    # Resolve the known reading (forecast anchor).
    if as_of:

        as_of_dt = _parse_datetime(
            as_of,
            "as_of",
        )


        if as_of_dt.date() != at_dt.date():

            raise HTTPException(
                status_code=400,
                detail=(
                    "The known reading and target time "
                    "must be on the same day."
                ),
            )


        _anchor_record, day_records = _get_anchor_record(
            session,
            facility_id,
            as_of_dt,
        )


    else:

        # Default to the latest reading on the selected date.
        # Do not use the latest reading in the entire database.
        _anchor_record = day_records[-1]
        as_of_dt = _anchor_record.timestamp


    # ───────────────────────────────────────────────────────────────────────
    # CASE 1: Past or present time -> interpolation
    # ───────────────────────────────────────────────────────────────────────

    if at_dt <= as_of_dt:

        before = next(
            (
                record
                for record in reversed(day_records)
                if record.timestamp <= at_dt
            ),
            None,
        )


        after = next(
            (
                record
                for record in day_records
                if record.timestamp >= at_dt
            ),
            None,
        )


        if before is None:

            raise HTTPException(
                status_code=400,
                detail=(
                    "The selected time is before the first "
                    "reading of that day. Backward extrapolation "
                    "is not allowed."
                ),
            )


        if after is None:

            raise HTTPException(
                status_code=400,
                detail=(
                    "No later reading on that day brackets "
                    "the selected time. Extrapolation is not allowed."
                ),
            )


        # An exact recorded time does not need interpolation.
        if before.timestamp == after.timestamp:

            predicted_occupancy = float(
                before.occupied_spaces
            )


        else:

            predicted_occupancy = na.interpolate(
                _to_minutes(before.timestamp),
                before.occupied_spaces,

                _to_minutes(after.timestamp),
                after.occupied_spaces,

                _to_minutes(at_dt),
            )


        source = "interpolated"
        typical_error = 0.0


    # ───────────────────────────────────────────────────────────────────────
    # CASE 2: Future time -> forecast
    # ───────────────────────────────────────────────────────────────────────

    else:

        # The forecast.py implementation must select its previous
        # readings from the same calendar date as as_of_dt.
        forecast, source = get_forecast_function(
            facility_id,
            as_of_dt,
            session,
        )


        minutes_ahead = (
            _to_minutes(at_dt)
            - _to_minutes(as_of_dt)
        )


        predicted_occupancy = forecast(
            minutes_ahead
        )


        # Only the trained model has a measured error.
        typical_error = (
            ml_model.typical_error_share(minutes_ahead)
            * facility.capacity
            if source == "model"
            else None
        )


    # ───────────────────────────────────────────────────────────────────────
    # Availability calculation
    # ───────────────────────────────────────────────────────────────────────

    # The display value must stay within the facility's capacity.
    predicted_occupancy = max(
        0.0,
        min(
            float(facility.capacity),
            float(predicted_occupancy),
        ),
    )


    spaces_left = max(
        0.0,
        float(facility.capacity) - predicted_occupancy,
    )


    fraction_left = (
        spaces_left / float(facility.capacity)
    )


    if (
        spaces_left
        <= STATUS_FULL_THRESHOLD * facility.capacity
        or (
            source == "model"
            and predicted_occupancy
            >= full_level(source) * facility.capacity
        )
    ):

        status = "likely full"


    elif fraction_left <= STATUS_LIMITED_THRESHOLD:

        status = "limited"


    else:

        status = "likely available"


    # ───────────────────────────────────────────────────────────────────────
    # Time until full: anchor to today's closing time
    # ───────────────────────────────────────────────────────────────────────

    minutes_until_full, fill_source = _minutes_until_full(
        facility_id,
        facility.capacity,
        as_of_dt,
        session,
    )


    return {

        "facility_id": facility_id,

        "capacity": facility.capacity,

        "at": at_dt.isoformat(),

        "as_of": as_of_dt.isoformat(),

        "predicted_occupancy": round(
            predicted_occupancy,
            2,
        ),

        "spaces_left": round(
            spaces_left,
            2,
        ),

        "status": status,

        "source": source,

        # Average miss at this distance, in spaces. None if not measured.
        "typical_error": (
            round(typical_error, 1)
            if typical_error is not None
            else None
        ),

        # Share of capacity that minutes_until_full refers to.
        "full_level": full_level(fill_source),

        "minutes_until_full": (
            round(minutes_until_full, 2)
            if minutes_until_full is not None
            else None
        ),

        "fills_note": (
            None
            if minutes_until_full is not None
            else "does not fill"
        ),

    }


# ═══════════════════════════════════════════════════════════════════════════
# SECTION 7: FACILITY TIME-TO-CAPACITY
# ═══════════════════════════════════════════════════════════════════════════

@app.get("/facilities/{facility_id}/time-to-capacity")
def facility_time_to_capacity(
    facility_id: int,
    as_of: Optional[str] = Query(
        None,
        description="Actual anchor reading; defaults to latest daytime reading",
    ),
    t_end: float = Query(
        600.0,
        gt=0,
        description="Maximum search window in minutes",
    ),
    session: Session = Depends(get_session),
):
    """
    Estimate when the facility will reach capacity.

    The search is limited to the remaining operating time
    on the anchor's calendar date.
    """

    facility = _get_facility_or_404(
        session,
        facility_id,
    )


    # Resolve the forecast anchor.
    if as_of:

        anchor = _parse_datetime(
            as_of,
            "as_of",
        )

        _get_anchor_record(
            session,
            facility_id,
            anchor,
        )


    else:

        latest = _latest_valid_reading(
            session,
            facility_id,
        )

        if latest is None:

            raise HTTPException(
                status_code=400,
                detail="No daytime readings exist for this facility.",
            )

        anchor = latest.timestamp


    # Calculate the remaining minutes before closing.
    closing_datetime = datetime.combine(
        anchor.date(),
        CLOSING_TIME,
    )


    remaining_minutes = max(
        0.0,
        _to_minutes(closing_datetime)
        - _to_minutes(anchor),
    )


    # Never search beyond the remaining operating window.
    search_window = min(
        float(t_end),
        remaining_minutes,
    )


    forecast, source = get_forecast_function(
        facility_id,
        anchor,
        session,
    )


    if search_window <= 0:

        minutes = (
            0.0
            if forecast(0.0) >= full_level(source) * facility.capacity
            else None
        )


    else:

        minutes = first_time_at(
            forecast,
            full_level(source) * facility.capacity,
            search_window,
        )


    return {

        "facility_id": facility_id,

        "as_of": anchor.isoformat(),

        "minutes_to_full": (
            round(minutes, 2)
            if minutes is not None
            else None
        ),

        "fills_note": (
            None
            if minutes is not None
            else "does not fill"
        ),

        "forecast_source": source,

        # Share of capacity that minutes_to_full refers to.
        "full_level": full_level(source),

    }


# ═══════════════════════════════════════════════════════════════════════════
# SECTION 8: ML FORECAST ENDPOINTS
# ═══════════════════════════════════════════════════════════════════════════

@app.get("/facilities/{facility_id}/forecast")
def facility_forecast(facility_id: int):
    """Return 501 until the trained ML model is integrated."""

    return JSONResponse(
        status_code=501,
        content={
            "status": "model_not_ready",
            "detail": (
                "ML forecasting model has not been built yet."
            ),
        },
    )


@app.get("/model/metrics")
def model_metrics():
    """Return 501 until the trained model has been evaluated."""

    return JSONResponse(
        status_code=501,
        content={
            "status": "model_not_ready",
            "detail": (
                "ML forecasting model has not been built yet."
            ),
        },
    )


# ═══════════════════════════════════════════════════════════════════════════
# SECTION 9: LANGGRAPH ASSISTANT
# ═══════════════════════════════════════════════════════════════════════════

@app.post("/chat")
async def chat(
    body: ChatBody,
    user=Depends(auth_routes.get_current_user()),
):
    """
    Pass a message to the LangGraph agent.

    Requires:
        Authorization: Bearer <token>

    Error handling:
        401: Missing or invalid JWT (handled by authentication dependency).
        429: Provider rate limit.
        502: Provider authentication or connection error.
        503: Missing LLM configuration.
    """

    import logging

    logger = logging.getLogger(
        "smartpark.chat"
    )


    try:

        from agent import run_agent

        reply = run_agent(
            body.message
        )

        return {
            "reply": reply
        }


    except RuntimeError as exc:

        return JSONResponse(
            status_code=503,
            content={
                "error": str(exc)
            },
        )


    except Exception as exc:

        logger.exception(
            "Chat failed"
        )

        error_text = str(exc).lower()


        # Provider rate limit.
        if (
            "rate" in error_text
            and "limit" in error_text
        ):

            return JSONResponse(
                status_code=429,
                content={
                    "error": (
                        "The assistant is very busy right now. "
                        "Please try again in a moment."
                    )
                },
            )


        # Provider authentication or rejected key.
        if (
            "auth" in error_text
            or "401" in error_text
            or "api key" in error_text
            or "invalid" in error_text
        ):

            return JSONResponse(
                status_code=502,
                content={
                    "error": (
                        "The assistant service rejected its access key. "
                        "Please check the configuration and try again."
                    )
                },
            )


        # Generic provider or connection error.
        return JSONResponse(
            status_code=502,
            content={
                "error": (
                    "The assistant service could not be reached. "
                    "Please try again shortly."
                )
            },
        )


# ═══════════════════════════════════════════════════════════════════════════
# SECTION 10: WEBSITE
# ═══════════════════════════════════════════════════════════════════════════

# Serve the built frontend, so one server runs the whole project (see run.py).
# This stays last: the API routes above are matched first.
WEBSITE = Path(__file__).resolve().parent.parent / "frontend" / "dist"

if WEBSITE.is_dir():

    # Some Windows PCs list .js as plain text, which browsers refuse to run.
    mimetypes.add_type("text/javascript", ".js")

    app.mount(
        "/",
        StaticFiles(directory=WEBSITE, html=True),
        name="website",
    )
