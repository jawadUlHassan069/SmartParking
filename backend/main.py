"""
SmartPark REST API.

Responsibilities:
- Expose the numerical-analysis calculator endpoints.
- Retrieve historical parking records.
- Calculate historical rates, peaks and utilization.
- Call the ML forecast service for future occupancy.
- Use the Numerical Analysis Engine for interpolation and bisection.
- Preserve existing authentication and LangGraph chat functionality.

All numerical calculations remain in na_engine.py or forecast.py.
"""

from contextlib import asynccontextmanager
from datetime import date, datetime, time, timedelta
from typing import Optional
import json
import logging

from fastapi import (
    Depends,
    FastAPI,
    HTTPException,
    Query,
    Request,
)

from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from pydantic import BaseModel
from sqlalchemy.orm import Session

import na_engine as na

from db import (
    create_all_tables,
    get_session,
)

from forecast import (
    CLOSING_TIME,
    OPENING_TIME,
    STATUS_FULL_THRESHOLD,
    STATUS_LIMITED_THRESHOLD,
    _to_minutes,
    get_forecast_function,
    validate_operating_time,
)

import auth_routes

from auth_routes import router as auth_router


logger = logging.getLogger("smartpark.api")


# ============================================================
# APPLICATION STARTUP
# ============================================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Create missing database tables at application startup."""

    create_all_tables()

    yield


app = FastAPI(
    title="SmartPark API",
    lifespan=lifespan,
)


# Existing authentication routes.
app.include_router(auth_router)


# ============================================================
# CORS
# ============================================================

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============================================================
# ERROR HANDLING
# ============================================================

@app.exception_handler(ValueError)
async def value_error_handler(
    request: Request,
    exc: ValueError,
):
    return JSONResponse(
        status_code=400,
        content={
            "error": str(exc)
        },
    )


# ============================================================
# REQUEST MODELS
# ============================================================

class PointsBody(BaseModel):
    """Request body for peak detection and utilization."""

    times: list[float]
    values: list[float]
    max_gap: float | None = None


class ChatBody(BaseModel):
    message: str


# ============================================================
# SHARED HELPERS
# ============================================================

def _parse_datetime(
    value: str,
    field_name: str,
) -> datetime:
    """Parse an ISO datetime and reject timezone-aware values."""

    try:

        parsed = datetime.fromisoformat(value)

    except (TypeError, ValueError) as exc:

        raise HTTPException(
            status_code=400,
            detail=f"{field_name} must be a valid ISO datetime.",
        ) from exc


    if (
        parsed.tzinfo is not None
        and parsed.utcoffset() is not None
    ):

        raise HTTPException(
            status_code=400,
            detail=f"{field_name} must be timezone-naive.",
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

            selected_date = date.fromisoformat(value)

            return datetime.combine(
                selected_date,
                time.max if is_end else time.min,
            )

        except ValueError as exc:

            raise HTTPException(
                status_code=400,
                detail=f"{field_name} must be a valid date.",
            ) from exc


    return _parse_datetime(
        value,
        field_name,
    )


def _facility_or_404(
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


    if facility.capacity <= 0:

        raise HTTPException(
            status_code=400,
            detail="Facility capacity must be greater than zero.",
        )


    return facility


def _day_records(
    session: Session,
    facility_id: int,
    selected_day: date,
):
    """
    Retrieve readings for one facility on one calendar day.

    Only the documented operating window is included.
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


def _latest_daytime_record(
    session: Session,
    facility_id: int,
    selected_day: date | None = None,
):
    """Find the latest available observation within operating hours."""

    from models import OccupancyRecord

    query = session.query(OccupancyRecord).filter(
        OccupancyRecord.facility_id == facility_id
    )


    if selected_day is not None:

        query = query.filter(
            OccupancyRecord.timestamp >= datetime.combine(
                selected_day,
                OPENING_TIME,
            ),

            OccupancyRecord.timestamp <= datetime.combine(
                selected_day,
                CLOSING_TIME,
            ),
        )


    records = (
        query.order_by(
            OccupancyRecord.timestamp.desc()
        )
        .all()
    )


    return next(
        (
            record
            for record in records
            if OPENING_TIME
            <= record.timestamp.time()
            <= CLOSING_TIME
        ),
        None,
    )


def _require_anchor_record(
    session: Session,
    facility_id: int,
    anchor: datetime,
):
    """
    Verify that the selected anchor exactly matches
    a recorded observation.
    """

    validate_operating_time(
        anchor,
        "Known reading time",
    )

    from models import OccupancyRecord

    record = (
        session.query(OccupancyRecord)
        .filter(
            OccupancyRecord.facility_id == facility_id,
            OccupancyRecord.timestamp == anchor,
        )
        .first()
    )


    if record is None:

        raise HTTPException(
            status_code=400,
            detail=(
                "Known reading time must match an actual "
                "recorded reading for this car park."
            ),
        )


    return record


def _resolve_anchor(
    session: Session,
    facility_id: int,
    target: datetime | None = None,
    as_of: str | None = None,
):
    """
    Resolve the forecast anchor.

    If as_of is supplied:
        Require an actual reading on the target's date.

    If only target is supplied:
        Use the latest actual reading at or before target.

    If neither is supplied:
        Use the latest daytime reading in the database.
    """

    if as_of:

        anchor = _parse_datetime(
            as_of,
            "as_of",
        )


        if (
            target is not None
            and anchor.date() != target.date()
        ):

            raise HTTPException(
                status_code=400,
                detail=(
                    "Target and known reading must be "
                    "on the same calendar day."
                ),
            )


        return _require_anchor_record(
            session,
            facility_id,
            anchor,
        )


    if target is not None:

        records = _day_records(
            session,
            facility_id,
            target.date(),
        )

        earlier = [
            record
            for record in records
            if record.timestamp <= target
        ]


        if not earlier:

            raise HTTPException(
                status_code=400,
                detail=(
                    "No recorded reading exists at or before "
                    "the requested time on that day."
                ),
            )


        return earlier[-1]


    latest = _latest_daytime_record(
        session,
        facility_id,
    )

    if latest is None:

        raise HTTPException(
            status_code=400,
            detail="No daytime readings exist for this facility.",
        )


    return latest


def _time_to_full(
    forecast,
    capacity: float,
):
    """
    Find the time when predicted occupancy reaches capacity.

    Bisection is restricted to the available forecast curve.
    """

    if forecast(0.0) >= capacity:
        return 0.0


    window = float(
        getattr(
            forecast,
            "max_horizon_minutes",
            0.0,
        )
    )


    if window <= 0:
        return None


    return na.time_to_capacity(
        forecast,
        capacity,
        t_start=0.0,
        t_end=window,
    )


def _availability_status(
    capacity: float,
    predicted_occupancy: float,
):
    """Calculate displayed occupancy, spaces remaining and status."""

    predicted = max(
        0.0,
        min(
            float(capacity),
            float(predicted_occupancy),
        ),
    )


    spaces_left = max(
        0.0,
        float(capacity) - predicted,
    )


    fraction_left = (
        spaces_left / capacity
        if capacity > 0
        else 0.0
    )


    if spaces_left <= STATUS_FULL_THRESHOLD * capacity:

        status = "likely full"

    elif fraction_left <= STATUS_LIMITED_THRESHOLD:

        status = "limited"

    else:

        status = "likely available"


    return predicted, spaces_left, status


# ============================================================
# SECTION 1: BASIC NUMERICAL CALCULATOR ENDPOINTS
# No database required.
# ============================================================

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
    """Identify positive-to-negative rate changes (Lab 8)."""

    if len(body.times) != len(body.values):

        raise HTTPException(
            status_code=400,
            detail="Times and values must have the same length.",
        )


    if len(body.times) < 3:

        raise HTTPException(
            status_code=400,
            detail="At least 3 readings are required to detect a peak.",
        )


    if any(
        body.times[i] >= body.times[i + 1]
        for i in range(len(body.times) - 1)
    ):

        raise HTTPException(
            status_code=400,
            detail="Times must be strictly increasing.",
        )


    return {
        "peak_times": na.find_peaks(
            body.times,
            body.values,
        )
    }


@app.post("/utilization")
def utilization(body: PointsBody):
    """Calculate accumulated utilization using the trapezoidal rule."""

    if len(body.times) != len(body.values):

        raise HTTPException(
            status_code=400,
            detail="Times and values must have the same length.",
        )


    if len(body.times) < 2:

        raise HTTPException(
            status_code=400,
            detail="At least 2 readings are required for utilization.",
        )


    if any(
        body.times[i] >= body.times[i + 1]
        for i in range(len(body.times) - 1)
    ):

        raise HTTPException(
            status_code=400,
            detail="Times must be strictly increasing.",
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
    """Manual calculator endpoint for bisection (Lab 4)."""

    if capacity <= 0:

        raise HTTPException(
            status_code=400,
            detail="Capacity must be greater than zero.",
        )


    if t_end <= t_start:

        raise HTTPException(
            status_code=400,
            detail="t_end must be greater than t_start.",
        )


    forecast = lambda t: current + rate_per_minute * t


    result = na.time_to_capacity(
        forecast,
        capacity,
        t_start,
        t_end,
    )


    return {
        "minutes_to_full": result,
    }


# ============================================================
# SECTION 2: HEALTH
# ============================================================

@app.get("/health")
def health():
    return {
        "status": "ok"
    }


# ============================================================
# SECTION 3: FACILITIES
# ============================================================

@app.get("/facilities")
def list_facilities(
    session: Session = Depends(get_session),
):
    """
    Return original UCI codes for internal use
    and friendly names for the frontend.
    """

    from models import ParkingFacility

    facilities = (
        session.query(ParkingFacility)
        .order_by(ParkingFacility.name.asc())
        .all()
    )


    return [

        {
            "facility_id": facility.facility_id,

            # Original UCI identifier retained.
            "name": facility.name,

            # User-friendly frontend label.
            "display_name": f"Car Park {index:02d}",

            "capacity": facility.capacity,
        }

        for index, facility in enumerate(
            facilities,
            start=1,
        )

    ]


# ============================================================
# SECTION 4: OCCUPANCY RECORDS
# ============================================================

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
    """Retrieve original recorded occupancy observations."""

    from models import OccupancyRecord

    facility = _facility_or_404(
        session,
        facility_id,
    )


    query = session.query(OccupancyRecord).filter(
        OccupancyRecord.facility_id == facility_id
    )


    start_dt = (
        _parse_range_datetime(start, "start")
        if start
        else None
    )

    end_dt = (
        _parse_range_datetime(
            end,
            "end",
            is_end=True,
        )
        if end
        else None
    )


    if start_dt and end_dt and start_dt > end_dt:

        raise HTTPException(
            status_code=400,
            detail="start must be earlier than or equal to end.",
        )


    if start_dt:
        query = query.filter(
            OccupancyRecord.timestamp >= start_dt
        )


    if end_dt:
        query = query.filter(
            OccupancyRecord.timestamp <= end_dt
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


# ============================================================
# SECTION 5: HISTORICAL ANALYSIS
# ============================================================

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
    Calculate historical rates, peaks and utilization.

    Each calendar date is processed independently.
    Overnight gaps are never used to calculate rates.
    """

    from models import OccupancyRecord

    _facility_or_404(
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


    start_dt = (
        _parse_range_datetime(start, "start")
        if start
        else None
    )

    end_dt = (
        _parse_range_datetime(
            end,
            "end",
            is_end=True,
        )
        if end
        else None
    )


    if start_dt and end_dt and start_dt > end_dt:

        raise HTTPException(
            status_code=400,
            detail="start must be earlier than or equal to end.",
        )


    if start_dt:
        query = query.filter(
            OccupancyRecord.timestamp >= start_dt
        )


    if end_dt:
        query = query.filter(
            OccupancyRecord.timestamp <= end_dt
        )


    all_records = (
        query.order_by(
            OccupancyRecord.timestamp.asc()
        )
        .all()
    )


    # Group records by date.
    grouped = {}

    for record in all_records:

        if (
            OPENING_TIME
            <= record.timestamp.time()
            <= CLOSING_TIME
        ):

            grouped.setdefault(
                record.timestamp.date(),
                [],
            ).append(record)


    all_rates = []

    peak_timestamps = []

    utilization_space_minutes = 0.0

    days_analysed = 0

    record_count = 0


    # Run methods separately on each calendar date.
    for day_records in grouped.values():

        if len(day_records) < 2:
            continue


        times = [
            _to_minutes(record.timestamp)
            for record in day_records
        ]


        values = [
            float(record.occupied_spaces)
            for record in day_records
        ]


        # Lab 8: first finite differences.
        rates = na.rates(
            times,
            values,
        )


        # Lab 8: peak detection.
        peaks_for_day = na.find_peaks(
            times,
            values,
        )


        # Lab 10: trapezoidal rule.
        utilization_space_minutes += na.trapezoidal(
            times,
            values,
            max_gap=max_gap,
        )


        all_rates.extend(rates)


        minute_to_timestamp = {
            _to_minutes(record.timestamp): record.timestamp.isoformat()
            for record in day_records
        }


        peak_timestamps.extend(
            minute_to_timestamp[peak]
            for peak in peaks_for_day
            if peak in minute_to_timestamp
        )


        days_analysed += 1

        record_count += len(day_records)


    if days_analysed == 0:

        raise HTTPException(
            status_code=400,
            detail=(
                "Need at least two daytime readings on the same day "
                "to calculate historical analysis."
            ),
        )


    return {

        "facility_id": facility_id,

        "num_records": record_count,

        "days_analysed": days_analysed,

        "rates_per_minute": all_rates,

        "peak_timestamps": peak_timestamps,

        "utilization_space_minutes": utilization_space_minutes,

        "utilization_space_hours": (
            utilization_space_minutes / 60.0
        ),

    }


# ============================================================
# SECTION 6: AVAILABILITY
# ============================================================

@app.get("/facilities/{facility_id}/availability")
def facility_availability(
    facility_id: int,
    at: str = Query(
        ...,
        description="Target ISO datetime on the selected date",
    ),
    as_of: Optional[str] = Query(
        None,
        description="Actual recorded anchor reading timestamp",
    ),
    session: Session = Depends(get_session),
):
    """
    Estimate occupancy at a selected time.

    Cases:

    1. Target equals an actual observation:
       Return the recorded occupancy.

    2. Target is before an explicit as_of:
       Interpolate using same-day readings known by as_of.

    3. Target is after the anchor:
       Use the trained ML forecast model.

    No future observation is used as an input to a future prediction.
    """

    facility = _facility_or_404(
        session,
        facility_id,
    )

    capacity = float(
        facility.capacity
    )


    # --------------------------------------------------------
    # Target validation
    # --------------------------------------------------------

    at_dt = _parse_datetime(
        at,
        "at",
    )


    try:

        validate_operating_time(
            at_dt,
            "Target time",
        )

    except ValueError as exc:

        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc


    day_records = _day_records(
        session,
        facility_id,
        at_dt.date(),
    )


    if not day_records:

        raise HTTPException(
            status_code=400,
            detail=(
                "No daytime readings exist for this car park "
                "on the selected date."
            ),
        )


    # --------------------------------------------------------
    # Resolve anchor
    # --------------------------------------------------------

    anchor_record = _resolve_anchor(
        session,
        facility_id,
        target=at_dt,
        as_of=as_of,
    )

    anchor = anchor_record.timestamp


    # --------------------------------------------------------
    # CASE 1: Future target -> ML model
    #
    # Even if the actual target reading is in the database,
    # it must not be used for a genuine forecast from an earlier anchor.
    # --------------------------------------------------------

    if at_dt > anchor:

        forecast, source = get_forecast_function(
            facility_id,
            anchor,
            session,
        )


        minutes_ahead = (
            _to_minutes(at_dt)
            - _to_minutes(anchor)
        )


        try:

            predicted_occupancy = forecast(
                minutes_ahead
            )

        except ValueError as exc:

            raise HTTPException(
                status_code=400,
                detail=str(exc),
            ) from exc


    # --------------------------------------------------------
    # CASE 2: Historical target -> recorded value/interpolation
    # --------------------------------------------------------

    else:

        exact = next(
            (
                record
                for record in day_records
                if record.timestamp == at_dt
            ),
            None,
        )


        if exact is not None:

            predicted_occupancy = float(
                exact.occupied_spaces
            )

            source = "observed"


        else:

            # Only observations at or before the explicit anchor
            # are available to historical interpolation.
            eligible = [
                record
                for record in day_records
                if record.timestamp <= anchor
            ]


            before = next(
                (
                    record
                    for record in reversed(eligible)
                    if record.timestamp < at_dt
                ),
                None,
            )


            after = next(
                (
                    record
                    for record in eligible
                    if record.timestamp > at_dt
                ),
                None,
            )


            if before is None or after is None:

                raise HTTPException(
                    status_code=400,
                    detail=(
                        "Cannot interpolate: two same-day readings "
                        "known by the selected anchor must bracket the target."
                    ),
                )


            predicted_occupancy = na.interpolate(

                _to_minutes(before.timestamp),
                before.occupied_spaces,

                _to_minutes(after.timestamp),
                after.occupied_spaces,

                _to_minutes(at_dt),

            )

            source = "interpolated"


    # --------------------------------------------------------
    # Availability result
    # --------------------------------------------------------

    predicted_occupancy, spaces_left, status = _availability_status(
        capacity,
        predicted_occupancy,
    )


    # --------------------------------------------------------
    # Time until full
    # --------------------------------------------------------

    forecast_for_ttc, forecast_source = get_forecast_function(
        facility_id,
        anchor,
        session,
    )


    minutes_until_full = _time_to_full(
        forecast_for_ttc,
        capacity,
    )


    return {

        "facility_id": facility_id,

        "capacity": capacity,

        "at": at_dt.isoformat(),

        "as_of": anchor.isoformat(),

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

        "forecast_source": forecast_source,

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


# ============================================================
# SECTION 7: FACILITY TIME-TO-CAPACITY
# ============================================================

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
        description="Maximum requested search window in minutes",
    ),
    session: Session = Depends(get_session),
):
    """Find when the forecast occupancy curve reaches capacity."""

    facility = _facility_or_404(
        session,
        facility_id,
    )


    anchor_record = _resolve_anchor(
        session,
        facility_id,
        as_of=as_of,
    )

    anchor = anchor_record.timestamp


    forecast, source = get_forecast_function(
        facility_id,
        anchor,
        session,
    )


    available_window = float(
        getattr(
            forecast,
            "max_horizon_minutes",
            0.0,
        )
    )


    # Do not search beyond the actual forecast endpoint.
    search_window = min(
        float(t_end),
        available_window,
    )


    if forecast(0.0) >= facility.capacity:

        minutes = 0.0

    elif search_window > 0:

        minutes = na.time_to_capacity(
            forecast,
            float(facility.capacity),
            t_start=0.0,
            t_end=search_window,
        )

    else:

        minutes = None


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

    }


# ============================================================
# SECTION 8: ML FORECAST CURVE
# ============================================================

@app.get("/facilities/{facility_id}/forecast")
def facility_forecast(
    facility_id: int,
    as_of: Optional[str] = Query(
        None,
        description="Actual recorded forecast anchor timestamp",
    ),
    session: Session = Depends(get_session),
):
    """
    Return the full model forecast curve.

    The curve contains:
        minutes: minutes after the anchor
        spaces: occupied spaces
        timestamps: corresponding clock timestamps
        source: model or placeholder
    """

    facility = _facility_or_404(
        session,
        facility_id,
    )


    anchor_record = _resolve_anchor(
        session,
        facility_id,
        as_of=as_of,
    )

    anchor = anchor_record.timestamp


    forecast, source = get_forecast_function(
        facility_id,
        anchor,
        session,
    )


    minutes = list(
        forecast.curve_minutes
    )

    spaces = list(
        forecast.curve_spaces
    )


    timestamps = [

        (
            anchor
            + timedelta(minutes=float(minute))
        ).isoformat()

        for minute in minutes

    ]


    return {

        "facility_id": facility_id,

        "facility_code": facility.name,

        "capacity": facility.capacity,

        "as_of": anchor.isoformat(),

        "minutes": minutes,

        "spaces": [
            round(float(value), 2)
            for value in spaces
        ],

        "timestamps": timestamps,

        "source": source,

    }


# ============================================================
# SECTION 9: MODEL METRICS
# ============================================================

@app.get("/model/metrics")
def model_metrics():
    """Return model metadata and the evaluation report from Kaggle training."""

    from ml.config import METADATA_PATH


    if not METADATA_PATH.exists():

        return JSONResponse(
            status_code=503,
            content={
                "status": "model_not_ready",
                "detail": "Model metadata was not found.",
            },
        )


    try:

        with open(
            METADATA_PATH,
            "r",
            encoding="utf-8",
        ) as file:

            return json.load(file)


    except (OSError, json.JSONDecodeError):

        logger.exception(
            "Unable to read model metadata."
        )

        return JSONResponse(
            status_code=500,
            content={
                "error": "Unable to read model metadata."
            },
        )


# ============================================================
# SECTION 10: AUTHENTICATED LANGGRAPH CHAT
# ============================================================

@app.post("/chat")
async def chat(
    body: ChatBody,
    user=Depends(auth_routes.get_current_user()),
):
    """
    Pass a message to the LangGraph agent.

    Requires an Authorization Bearer token.

    Missing LLM configuration -> 503.
    Provider rate limit -> 429.
    Provider authentication/connection failure -> 502.
    """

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


        if any(
            item in error_text
            for item in (
                "auth",
                "401",
                "api key",
                "invalid",
            )
        ):

            return JSONResponse(
                status_code=502,
                content={
                    "error": (
                        "The assistant service rejected its access key. "
                        "Please check the configuration."
                    )
                },
            )


        return JSONResponse(
            status_code=502,
            content={
                "error": (
                    "The assistant service could not be reached. "
                    "Please try again shortly."
                )
            },
        )