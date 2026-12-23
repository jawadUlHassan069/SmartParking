"""
SmartPark - Trained occupancy model

Loads the trained scikit-learn pipeline (random forest) and turns it into a
forecast curve for one car park and one known reading.

The model file is not in git (94 MB). Put it here:
  backend/data/smartpark_model.joblib
or set MODEL_PATH in backend/.env. If the file is missing, or a car park was
not in the training data, forecast.py falls back to the straight line.

Model inputs (checked against the scaler statistics stored in the file):
  fac       UCI SystemCodeNumber
  rate_now  occupied share of capacity at the known reading (0-1)
  delta     change in that share per minute since the previous reading
  h         minutes from the known reading to the target time
  tod       target time, in minutes since midnight
  dow       day of week, Monday = 0
Output: occupied share of capacity (0-1) at the target time.

Only load a model file from someone you trust: joblib files can run code.
"""

import logging
import os
import threading
from datetime import datetime
from functools import lru_cache

import na_engine as na

logger = logging.getLogger("smartpark.model")

DEFAULT_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "data", "smartpark_model.joblib"
)

FEATURES = ["fac", "rate_now", "delta", "h", "tod", "dow"]

# The curve is predicted every GRID_STEP minutes. Training readings are about
# 30 minutes apart, so the first prediction is at FIRST_STEP; before that we
# interpolate from the known reading itself.
GRID_STEP = 5
FIRST_STEP = 30

# The forest averages many trees, so it almost never outputs exactly 100%.
# On 9-19 Dec 2016 (days it was not trained on), 92% of the days it put at
# 95% or more really did reach 95%. "Full" for model forecasts means this.
FULL_LEVEL = 0.95

# Average miss, as a share of capacity, on those same days:
# (minutes ahead, average error)
TYPICAL_ERROR = [(0, 0.0), (30, 0.015), (70, 0.028), (135, 0.044),
                 (240, 0.062), (400, 0.079), (510, 0.079)]


_load_lock = threading.Lock()


def _load():
    """
    Return (pipeline, known facility codes), or None if unavailable.

    The slot view asks about 30 car parks at once. The lock makes the first
    request load the file while the others wait, so memory holds one copy.
    """
    with _load_lock:
        return _load_once()


@lru_cache(maxsize=1)
def _load_once():
    path = os.getenv("MODEL_PATH") or DEFAULT_PATH
    if not os.path.exists(path):
        logger.warning("No model file at %s; using the straight line.", path)
        return None
    try:
        import joblib

        pipeline = joblib.load(path)
        encoder = pipeline.named_steps["preprocessing"].named_transformers_["facility"]
        pipeline.named_steps["model"].n_jobs = 1   # small batches: threads only add overhead
        return pipeline, frozenset(encoder.categories_[0])
    except Exception:
        logger.exception("Could not load %s; using the straight line.", path)
        return None


@lru_cache(maxsize=4096)
def _curve(code, share_now, share_per_minute, anchor: datetime, horizon):
    """Predicted share at 0, 30, 35, ... minutes, up to horizon."""
    import pandas as pd

    pipeline, _codes = _load()

    steps = [float(m) for m in range(FIRST_STEP, int(horizon) + 1, GRID_STEP)]
    if not steps or steps[-1] < horizon:
        steps.append(float(horizon))

    clock = anchor.hour * 60 + anchor.minute + anchor.second / 60.0
    rows = pd.DataFrame({
        "fac": code,
        "rate_now": share_now,
        "delta": share_per_minute,
        "h": steps,
        "tod": [clock + m for m in steps],
        "dow": anchor.weekday(),
    }, columns=FEATURES)

    shares = [float(s) for s in pipeline.predict(rows)]
    return tuple([0.0] + steps), tuple([share_now] + shares)


def model_forecast(code, capacity, occupied_now, spaces_per_minute, anchor, horizon):
    """
    Return forecast(minutes) -> occupied spaces, or None if the model cannot
    be used here (no file, or a car park it was not trained on).
    """
    loaded = _load()
    if loaded is None or code not in loaded[1] or horizon <= 0:
        return None

    times, shares = _curve(
        code, occupied_now / capacity, spaces_per_minute / capacity, anchor, horizon
    )

    def forecast(minutes: float) -> float:
        # Lab 7: first-order Lagrange interpolation between predicted points.
        for i in range(len(times) - 1):
            if minutes <= times[i + 1]:
                share = na.interpolate(
                    times[i], shares[i], times[i + 1], shares[i + 1], minutes
                )
                return share * capacity
        return shares[-1] * capacity

    return forecast


def typical_error_share(minutes_ahead: float) -> float:
    """Average miss at this distance, interpolated from TYPICAL_ERROR (Lab 7)."""
    for (t0, e0), (t1, e1) in zip(TYPICAL_ERROR, TYPICAL_ERROR[1:]):
        if minutes_ahead <= t1:
            return na.interpolate(t0, e0, t1, e1, max(0.0, minutes_ahead))
    return TYPICAL_ERROR[-1][1]
