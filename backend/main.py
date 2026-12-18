"""
SmartPark - REST API

Thin layer between HTTP and the project's logic modules.
No maths lives here. All calculations are in na_engine.py, forecast.py, etc.

Endpoints
─────────
Section-8 calculator endpoints (no database):
  GET  /interpolate
  GET  /rate
  POST /peaks
  POST /utilization
  GET  /time-to-capacity

Facility / data endpoints (need the database):
  GET  /health
  GET  /facilities
  GET  /facilities/{id}/occupancy
  GET  /facilities/{id}/analysis
  GET  /facilities/{id}/availability
  GET  /facilities/{id}/time-to-capacity
  GET  /facilities/{id}/forecast          -> 501 (model not ready)
  GET  /model/metrics                     -> 501 (model not ready)

Chat:
  POST /chat
"""

from datetime import datetime
from typing import Optional

from fastapi import FastAPI, Request, Depends, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

import na_engine as na
from db import get_session, create_all_tables
from forecast import get_forecast_function, _to_minutes
from forecast import STATUS_LIMITED_THRESHOLD, STATUS_FULL_THRESHOLD

from contextlib import asynccontextmanager

@asynccontextmanager
async def lifespan(app):
    """Create all database tables when the server starts."""
    create_all_tables()
    yield

app = FastAPI(title="SmartPark API", lifespan=lifespan)


# ── CORS ──────────────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Error handlers ────────────────────────────────────────────────────────────
@app.exception_handler(ValueError)
async def value_error_handler(request: Request, exc: ValueError):
    return JSONResponse(status_code=400, content={"error": str(exc)})


# ── Request body models ───────────────────────────────────────────────────────
class PointsBody(BaseModel):
    """Body for /peaks and /utilization."""
    times: list[float]
    values: list[float]
    max_gap: float | None = None


class ChatBody(BaseModel):
    message: str


# ═════════════════════════════════════════════════════════════════════════════
# SECTION-8 CALCULATOR ENDPOINTS  (no database, plain maths)
# ═════════════════════════════════════════════════════════════════════════════

@app.get("/interpolate")
def interpolate(t0: float, y0: float, t1: float, y1: float, t: float):
    """Lagrange interpolation between two readings (Lab 7)."""
    return {"occupancy": na.interpolate(t0, y0, t1, y1, t)}


@app.get("/rate")
def rate(t0: float, y0: float, t1: float, y1: float):
    """First finite difference rate of change (Lab 8)."""
    r = na.rate_of_change(t0, y0, t1, y1)
    trend = "filling" if r > 0 else ("emptying" if r < 0 else "steady")
    return {"rate_per_minute": r, "trend": trend}


@app.post("/peaks")
def peaks(body: PointsBody):
    """Times where occupancy peaks (rate + to -, Lab 8)."""
    return {"peak_times": na.find_peaks(body.times, body.values)}


@app.post("/utilization")
def utilization(body: PointsBody):
    """Accumulated utilization via trapezoidal rule (Lab 10)."""
    sm = na.trapezoidal(body.times, body.values, body.max_gap)
    return {"space_minutes": sm, "space_hours": sm / 60}


@app.get("/time-to-capacity")
def time_to_capacity_simple(
    current: float,
    rate_per_minute: float,
    capacity: float,
    t_start: float = 0,
    t_end: float = 600,
):
    """
    Bisection on a straight-line forecast (Lab 4). Calculator endpoint only.
    For the facility-aware version see /facilities/{id}/time-to-capacity.
    """
    forecast = lambda t: current + rate_per_minute * t
    result = na.time_to_capacity(forecast, capacity, t_start, t_end)
    return {"minutes_to_full": result}


# ═════════════════════════════════════════════════════════════════════════════
# HEALTH
# ═════════════════════════════════════════════════════════════════════════════

@app.get("/health")
def health():
    """Quick liveness check."""
    return {"status": "ok"}


# ═════════════════════════════════════════════════════════════════════════════
# FACILITY ENDPOINTS
# ═════════════════════════════════════════════════════════════════════════════

@app.get("/facilities")
def list_facilities(session: Session = Depends(get_session)):
    """List all car parks stored in the database."""
    from models import ParkingFacility
    facilities = session.query(ParkingFacility).all()
    return [
        {"facility_id": f.facility_id, "name": f.name, "capacity": f.capacity}
        for f in facilities
    ]


@app.get("/facilities/{facility_id}/occupancy")
def facility_occupancy(
    facility_id: int,
    start: Optional[str] = Query(None, description="ISO datetime, e.g. 2016-10-04T08:00:00"),
    end:   Optional[str] = Query(None, description="ISO datetime, e.g. 2016-10-04T18:00:00"),
    session: Session = Depends(get_session),
):
    """
    Return occupancy records for a facility, optionally filtered by time range.
    Timestamps come back as ISO strings so JSON can represent them.
    """
    from models import OccupancyRecord, ParkingFacility

    facility = session.get(ParkingFacility, facility_id)
    if facility is None:
        raise HTTPException(status_code=404, detail="Facility not found")

    q = session.query(OccupancyRecord).filter(
        OccupancyRecord.facility_id == facility_id
    )
    if start:
        q = q.filter(OccupancyRecord.timestamp >= datetime.fromisoformat(start))
    if end:
        q = q.filter(OccupancyRecord.timestamp <= datetime.fromisoformat(end))

    records = q.order_by(OccupancyRecord.timestamp).all()
    return {
        "facility_id": facility_id,
        "capacity": facility.capacity,
        "records": [
            {"timestamp": r.timestamp.isoformat(), "occupied_spaces": r.occupied_spaces}
            for r in records
        ],
    }


@app.get("/facilities/{facility_id}/analysis")
def facility_analysis(
    facility_id: int,
    start: Optional[str] = Query(None),
    end:   Optional[str] = Query(None),
    max_gap: float = Query(120.0, description="Minutes; gaps larger than this are skipped"),
    session: Session = Depends(get_session),
):
    """
    Rates, peaks, and utilization for a date range.
    max_gap (default 120 min) prevents integrating across overnight gaps.
    """
    from models import OccupancyRecord, ParkingFacility

    facility = session.get(ParkingFacility, facility_id)
    if facility is None:
        raise HTTPException(status_code=404, detail="Facility not found")

    q = session.query(OccupancyRecord).filter(
        OccupancyRecord.facility_id == facility_id
    )
    if start:
        q = q.filter(OccupancyRecord.timestamp >= datetime.fromisoformat(start))
    if end:
        q = q.filter(OccupancyRecord.timestamp <= datetime.fromisoformat(end))

    records = q.order_by(OccupancyRecord.timestamp).all()

    if len(records) < 2:
        raise HTTPException(
            status_code=400,
            detail="Need at least 2 readings to compute rates and peaks"
        )

    # Convert timestamps to minutes (the engine works in minutes).
    times  = [_to_minutes(r.timestamp) for r in records]
    values = [r.occupied_spaces for r in records]

    r_list    = na.rates(times, values)
    peak_list = na.find_peaks(times, values)
    util_sm   = na.trapezoidal(times, values, max_gap=max_gap)

    # Map minute-scale peak times back to ISO timestamps for the response.
    # Build a lookup: minute_value -> ISO string
    time_to_iso = {_to_minutes(r.timestamp): r.timestamp.isoformat()
                   for r in records}
    peak_iso = [time_to_iso.get(pt) for pt in peak_list]

    return {
        "facility_id": facility_id,
        "num_records": len(records),
        "rates_per_minute": r_list,
        "peak_timestamps": peak_iso,
        "utilization_space_minutes": util_sm,
        "utilization_space_hours": util_sm / 60,
    }


@app.get("/facilities/{facility_id}/availability")
def facility_availability(
    facility_id: int,
    at: str = Query(..., description="ISO datetime to check availability at"),
    as_of: Optional[str] = Query(None, description="'Current' time; defaults to latest reading"),
    session: Session = Depends(get_session),
):
    """
    'Will I get a spot?'

    Rules:
    - at <= as_of AND between two readings  -> interpolate (source: interpolated)
    - at > as_of                            -> placeholder forecast (source: placeholder)
    - at < first reading                    -> 400 error (no backwards extrapolation)

    Returns capacity, predicted_occupancy, spaces_left, status, minutes_until_full.
    """
    from models import OccupancyRecord, ParkingFacility

    facility = session.get(ParkingFacility, facility_id)
    if facility is None:
        raise HTTPException(status_code=404, detail="Facility not found")

    capacity = facility.capacity
    at_dt    = datetime.fromisoformat(at)

    # Determine as_of: use the latest stored reading if not provided.
    if as_of:
        as_of_dt = datetime.fromisoformat(as_of)
    else:
        latest = (
            session.query(OccupancyRecord)
            .filter(OccupancyRecord.facility_id == facility_id)
            .order_by(OccupancyRecord.timestamp.desc())
            .first()
        )
        if latest is None:
            raise HTTPException(
                status_code=400,
                detail="No readings stored for this facility yet"
            )
        as_of_dt = latest.timestamp

    # Get the first ever reading to guard against backward extrapolation.
    first = (
        session.query(OccupancyRecord)
        .filter(OccupancyRecord.facility_id == facility_id)
        .order_by(OccupancyRecord.timestamp.asc())
        .first()
    )
    if first and at_dt < first.timestamp:
        raise HTTPException(
            status_code=400,
            detail=(
                f"'at' ({at}) is before the first stored reading "
                f"({first.timestamp.isoformat()}). Cannot extrapolate backwards."
            )
        )

    # ── Decide how to get predicted occupancy ─────────────────────────────────
    if at_dt <= as_of_dt:
        # Past or present: try to interpolate between two bracketing readings.
        before = (
            session.query(OccupancyRecord)
            .filter(
                OccupancyRecord.facility_id == facility_id,
                OccupancyRecord.timestamp <= at_dt,
            )
            .order_by(OccupancyRecord.timestamp.desc())
            .first()
        )
        after = (
            session.query(OccupancyRecord)
            .filter(
                OccupancyRecord.facility_id == facility_id,
                OccupancyRecord.timestamp >= at_dt,
            )
            .order_by(OccupancyRecord.timestamp.asc())
            .first()
        )

        if before is None or after is None:
            raise HTTPException(
                status_code=400,
                detail="Cannot interpolate: no readings bracket this timestamp"
            )

        t0 = _to_minutes(before.timestamp)
        t1 = _to_minutes(after.timestamp)
        t  = _to_minutes(at_dt)
        predicted_occ = na.interpolate(t0, before.occupied_spaces,
                                       t1, after.occupied_spaces, t)
        source = "interpolated"
        anchor = as_of_dt

    else:
        # Future: use the placeholder forecast from anchor = as_of.
        f, source = get_forecast_function(facility_id, as_of_dt, session)
        t_ahead = (_to_minutes(at_dt) - _to_minutes(as_of_dt))
        predicted_occ = f(t_ahead)
        anchor = as_of_dt

    # ── Availability status ───────────────────────────────────────────────────
    spaces_left = capacity - predicted_occ
    fraction_left = spaces_left / capacity if capacity > 0 else 0

    if spaces_left <= STATUS_FULL_THRESHOLD * capacity:
        status = "likely full"
    elif fraction_left <= STATUS_LIMITED_THRESHOLD:
        status = "limited"
    else:
        status = "likely available"

    # ── Time until full (from anchor point) ───────────────────────────────────
    f_ttc, _ = get_forecast_function(facility_id, anchor, session)
    t_anchor  = _to_minutes(anchor)
    t_window  = 600.0   # look 600 minutes (10 hours) ahead

    minutes_until_full = na.time_to_capacity(
        f_ttc, capacity, t_start=0.0, t_end=t_window
    )
    fills_message = None if minutes_until_full is not None else "does not fill"

    return {
        "facility_id":        facility_id,
        "capacity":           capacity,
        "at":                 at_dt.isoformat(),
        "as_of":              as_of_dt.isoformat(),
        "predicted_occupancy": round(predicted_occ, 2),
        "spaces_left":        round(spaces_left, 2),
        "status":             status,
        "source":             source,
        "minutes_until_full": round(minutes_until_full, 2) if minutes_until_full else None,
        "fills_note":         fills_message,
    }


@app.get("/facilities/{facility_id}/time-to-capacity")
def facility_time_to_capacity(
    facility_id: int,
    as_of: Optional[str] = Query(None, description="Anchor time; defaults to latest reading"),
    t_end: float = Query(600.0, description="Search window in minutes (default 600)"),
    session: Session = Depends(get_session),
):
    """
    When will this facility be full?
    Uses the forecast function (placeholder straight-line until ML model exists).
    """
    from models import OccupancyRecord, ParkingFacility

    facility = session.get(ParkingFacility, facility_id)
    if facility is None:
        raise HTTPException(status_code=404, detail="Facility not found")

    if as_of:
        anchor = datetime.fromisoformat(as_of)
    else:
        latest = (
            session.query(OccupancyRecord)
            .filter(OccupancyRecord.facility_id == facility_id)
            .order_by(OccupancyRecord.timestamp.desc())
            .first()
        )
        if latest is None:
            raise HTTPException(status_code=400, detail="No readings for this facility")
        anchor = latest.timestamp

    f, source = get_forecast_function(facility_id, anchor, session)
    minutes = na.time_to_capacity(f, facility.capacity, t_start=0.0, t_end=t_end)

    return {
        "facility_id":      facility_id,
        "as_of":            anchor.isoformat(),
        "minutes_to_full":  round(minutes, 2) if minutes else None,
        "fills_note":       None if minutes else "does not fill",
        "forecast_source":  source,   # always "placeholder" until model is ready
    }


# ═════════════════════════════════════════════════════════════════════════════
# NOT-YET-IMPLEMENTED ENDPOINTS (ML model not built yet)
# ═════════════════════════════════════════════════════════════════════════════

@app.get("/facilities/{facility_id}/forecast")
def facility_forecast(facility_id: int):
    """Returns 501 until the ML model is trained and loaded."""
    return JSONResponse(
        status_code=501,
        content={"status": "model_not_ready",
                 "detail": "ML forecasting model has not been built yet."}
    )


@app.get("/model/metrics")
def model_metrics():
    """Returns 501 until the ML model is trained and evaluated."""
    return JSONResponse(
        status_code=501,
        content={"status": "model_not_ready",
                 "detail": "ML forecasting model has not been built yet."}
    )


# ═════════════════════════════════════════════════════════════════════════════
# CHAT
# ═════════════════════════════════════════════════════════════════════════════

@app.post("/chat")
async def chat(body: ChatBody):
    """
    Pass a message to the LangGraph agent and return its reply.
    If the agent cannot be loaded (e.g. missing API key), returns a clear
    error message instead of crashing.
    """
    try:
        from agent import run_agent
        reply = run_agent(body.message)
        return {"reply": reply}
    except RuntimeError as exc:
        # run_agent raises RuntimeError when OPENAI_API_KEY is missing.
        return JSONResponse(status_code=503,
                            content={"error": str(exc)})
