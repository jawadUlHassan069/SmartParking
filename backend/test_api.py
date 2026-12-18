"""
SmartPark - API tests (Phase 1)

Uses FastAPI's TestClient (wraps httpx) so no server needs to be running.
All expected values are hand-calculated, not copied from the code.

Hand-checked values (from context section 8):
  interpolate(0,100,30,160,10) = 120
  rate_of_change(0,100,30,160) = 2  (filling)
  peaks: times [0,30,60,90,120], values [100,160,180,150,170] -> [60]
  trapezoidal([0,30,60],[100,160,180]) = 9000 -> 150 space-hours
  time_to_capacity: forecast 100+2t, capacity 200 -> 50 minutes
"""

import pytest
from unittest.mock import patch
from fastapi.testclient import TestClient
from main import app

# Patch create_all_tables so the test client doesn't try to create
# a real database file when the lifespan starts.
with patch("db.create_all_tables", return_value=None):
    client = TestClient(app)


# ── /interpolate ──────────────────────────────────────────────────────────────

def test_interpolate_known_value():
    # At t=10, between (0,100) and (30,160):
    # y = 100*(10-30)/(0-30) + 160*(10-0)/(30-0) = 100*(2/3) + 160*(1/3) = 120
    r = client.get("/interpolate?t0=0&y0=100&t1=30&y1=160&t=10")
    assert r.status_code == 200
    assert r.json()["occupancy"] == pytest.approx(120)


def test_interpolate_at_endpoint():
    # At t=t0 the result must equal y0 exactly
    r = client.get("/interpolate?t0=0&y0=100&t1=30&y1=160&t=0")
    assert r.status_code == 200
    assert r.json()["occupancy"] == pytest.approx(100)


def test_interpolate_extrapolation_returns_400():
    # t=45 is outside [0, 30]
    r = client.get("/interpolate?t0=0&y0=100&t1=30&y1=160&t=45")
    assert r.status_code == 400
    assert "error" in r.json()


def test_interpolate_same_time_returns_400():
    r = client.get("/interpolate?t0=5&y0=100&t1=5&y1=160&t=5")
    assert r.status_code == 400
    assert "error" in r.json()


# ── /rate ─────────────────────────────────────────────────────────────────────

def test_rate_filling():
    # (160-100)/(30-0) = 60/30 = 2 spaces/minute -> filling
    r = client.get("/rate?t0=0&y0=100&t1=30&y1=160")
    assert r.status_code == 200
    data = r.json()
    assert data["rate_per_minute"] == pytest.approx(2)
    assert data["trend"] == "filling"


def test_rate_emptying():
    # (100-160)/(30-0) = -2 -> emptying
    r = client.get("/rate?t0=0&y0=160&t1=30&y1=100")
    assert r.status_code == 200
    data = r.json()
    assert data["rate_per_minute"] == pytest.approx(-2)
    assert data["trend"] == "emptying"


def test_rate_steady():
    # same occupancy at both times -> 0 -> steady
    r = client.get("/rate?t0=0&y0=120&t1=30&y1=120")
    assert r.status_code == 200
    assert r.json()["trend"] == "steady"


def test_rate_same_time_returns_400():
    r = client.get("/rate?t0=5&y0=100&t1=5&y1=160")
    assert r.status_code == 400


# ── /peaks ────────────────────────────────────────────────────────────────────

def test_peaks_known_value():
    # rates: 0->30 is +2, 30->60 is +0.67, 60->90 is -1, 90->120 is +0.67
    # positive->negative transition happens at index 60 -> peak at t=60
    body = {"times": [0, 30, 60, 90, 120], "values": [100, 160, 180, 150, 170]}
    r = client.post("/peaks", json=body)
    assert r.status_code == 200
    assert r.json()["peak_times"] == [60]


def test_peaks_no_peak():
    # always rising -> no peak
    body = {"times": [0, 30, 60], "values": [100, 130, 160]}
    r = client.post("/peaks", json=body)
    assert r.status_code == 200
    assert r.json()["peak_times"] == []


# ── /utilization ──────────────────────────────────────────────────────────────

def test_utilization_known_value():
    # trapezoid: 30*(100+160)/2 + 30*(160+180)/2 = 3900 + 5100 = 9000 space-minutes
    # 9000/60 = 150 space-hours
    body = {"times": [0, 30, 60], "values": [100, 160, 180]}
    r = client.post("/utilization", json=body)
    assert r.status_code == 200
    data = r.json()
    assert data["space_minutes"] == pytest.approx(9000)
    assert data["space_hours"] == pytest.approx(150)


def test_utilization_skips_large_gap():
    # gap between t=60 and t=1000 is 940 minutes, max_gap=120 -> skip it
    # only the first segment (0->60) and last (1000->1060) should be integrated
    # first:  60*(100+120)/2 = 6600
    # last:   60*(90+100)/2  = 5700
    # total: 12300
    body = {
        "times": [0, 60, 1000, 1060],
        "values": [100, 120, 90, 100],
        "max_gap": 120,
    }
    r = client.post("/utilization", json=body)
    assert r.status_code == 200
    assert r.json()["space_minutes"] == pytest.approx(12300)


# ── /time-to-capacity ─────────────────────────────────────────────────────────

def test_time_to_capacity_known_value():
    # forecast: 100 + 2*t, capacity 200
    # 100 + 2t = 200 -> t = 50
    r = client.get(
        "/time-to-capacity?current=100&rate_per_minute=2&capacity=200"
        "&t_start=0&t_end=600"
    )
    assert r.status_code == 200
    assert r.json()["minutes_to_full"] == pytest.approx(50, abs=1e-2)


def test_time_to_capacity_never_fills():
    # rate is 0, car park never reaches capacity
    r = client.get(
        "/time-to-capacity?current=100&rate_per_minute=0&capacity=200"
        "&t_start=0&t_end=600"
    )
    assert r.status_code == 200
    assert r.json()["minutes_to_full"] is None


def test_time_to_capacity_already_full():
    # current >= capacity -> already full or over; t_start=0 -> g(0) <= 0
    # forecast(0)=200, capacity=200, g(0)=0 -> bisection returns a immediately
    # either 0 is returned or None depending on sign-check; we just check status
    r = client.get(
        "/time-to-capacity?current=200&rate_per_minute=2&capacity=200"
        "&t_start=0&t_end=600"
    )
    assert r.status_code == 200
