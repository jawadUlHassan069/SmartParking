"""
SmartPark - REST API (Phase 1)

This file is a thin layer between the web and the maths.
It receives HTTP requests, calls the right function in na_engine.py,
and returns JSON. No maths lives here.

Endpoints in this phase (all from section 8 of the context):
  GET  /interpolate       - estimate occupancy between two readings
  GET  /rate              - rate of filling or emptying
  POST /peaks             - times where occupancy peaks
  POST /utilization       - total accumulated utilization
  GET  /time-to-capacity  - minutes until a car park is full
"""

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import na_engine as na

app = FastAPI(title="SmartPark API")

# ── CORS ──────────────────────────────────────────────────────────────────────
# Allows the React dev server (port 5173) to call this API (port 8000).
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Error handler ─────────────────────────────────────────────────────────────
# na_engine raises ValueError for bad input.
# This converts every ValueError into a 400 response with a readable message.
@app.exception_handler(ValueError)
async def value_error_handler(request: Request, exc: ValueError):
    return JSONResponse(status_code=400, content={"error": str(exc)})


# ── Request body models ───────────────────────────────────────────────────────
# FastAPI uses these Pydantic classes to validate the JSON body of POST requests.

class PointsBody(BaseModel):
    """Body for /peaks and /utilization: a list of times and matching values."""
    times: list[float]
    values: list[float]
    max_gap: float | None = None   # optional; skips overnight gaps if given


# ── Endpoints ─────────────────────────────────────────────────────────────────

@app.get("/interpolate")
def interpolate(t0: float, y0: float, t1: float, y1: float, t: float):
    """
    Lagrange interpolation (Lab 7).
    Estimate occupancy at time t given readings (t0, y0) and (t1, y1).
    Returns 400 if t is outside [t0, t1] (no extrapolation).
    """
    result = na.interpolate(t0, y0, t1, y1, t)
    return {"occupancy": result}


@app.get("/rate")
def rate(t0: float, y0: float, t1: float, y1: float):
    """
    First finite difference (Lab 8).
    Returns spaces per minute, plus a human-readable trend label.
      filling  -> rate > 0
      emptying -> rate < 0
      steady   -> rate == 0
    """
    r = na.rate_of_change(t0, y0, t1, y1)
    if r > 0:
        trend = "filling"
    elif r < 0:
        trend = "emptying"
    else:
        trend = "steady"
    return {"rate_per_minute": r, "trend": trend}


@app.post("/peaks")
def peaks(body: PointsBody):
    """
    Detect occupancy peaks (Lab 8): times where the rate changes from + to -.
    Accepts a list of times and matching occupancy values.
    """
    result = na.find_peaks(body.times, body.values)
    return {"peak_times": result}


@app.post("/utilization")
def utilization(body: PointsBody):
    """
    Trapezoidal rule (Lab 10).
    Returns total accumulated utilization:
      space_minutes - the raw integral value
      space_hours   - divided by 60, easier to read
    If max_gap is provided, overnight gaps larger than that are skipped.
    """
    sm = na.trapezoidal(body.times, body.values, body.max_gap)
    return {"space_minutes": sm, "space_hours": sm / 60}


@app.get("/time-to-capacity")
def time_to_capacity(
    current: float,
    rate_per_minute: float,
    capacity: float,
    t_start: float = 0,
    t_end: float = 600,
):
    """
    Bisection on a straight-line forecast (Lab 4).
    Placeholder until the real ML forecast is wired in (Phase 4).

    forecast(t) = current + rate_per_minute * t

    Returns the number of minutes until the car park is full,
    or null if it never reaches capacity in [t_start, t_end].
    """
    # Build a simple straight-line forecast from the two parameters.
    # This is the only arithmetic in main.py and it is not a numerical method;
    # it is just constructing the input for time_to_capacity in na_engine.
    forecast = lambda t: current + rate_per_minute * t

    result = na.time_to_capacity(forecast, capacity, t_start, t_end)
    return {"minutes_to_full": result}
