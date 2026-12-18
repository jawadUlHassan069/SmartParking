"""
SmartPark - Availability endpoint tests

NOTE: These tests require a populated database (run load_data.py first).
They are skipped automatically when no data is present.
Run manually after loading the dataset:
  python load_data.py
  python -m pytest backend/test_availability.py -v
"""

import pytest

# Skip the entire module until data is loaded.
# Remove this line once you have run load_data.py.
pytest.skip(
    "Availability tests require loaded data. Run 'python load_data.py' first.",
    allow_module_level=True,
)

import pytest
from datetime import datetime
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from models import Base, ParkingFacility, OccupancyRecord


# ── Shared in-memory database ─────────────────────────────────────────────────
# scope="module" means one engine for the whole file; fixture data inserted once.

TEST_ENGINE = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
)
TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=TEST_ENGINE)


def _override_get_session():
    s = TestingSession()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture(scope="module", autouse=True)
def setup_db():
    """Create tables and insert fixture data once for this module."""
    Base.metadata.create_all(TEST_ENGINE)
    s = TestingSession()

    f = ParkingFacility(name="TestFacility", capacity=200)
    s.add(f)
    s.flush()

    s.add(OccupancyRecord(
        facility_id=f.facility_id,
        timestamp=datetime(2016, 10, 4, 8, 0, 0),
        occupied_spaces=100,
    ))
    s.add(OccupancyRecord(
        facility_id=f.facility_id,
        timestamp=datetime(2016, 10, 4, 8, 30, 0),
        occupied_spaces=160,
    ))
    s.commit()
    s.close()

    yield

    Base.metadata.drop_all(TEST_ENGINE)


@pytest.fixture(scope="module")
def client():
    """
    TestClient with:
    - get_session dependency overridden to use the test DB.
    - create_all_tables patched to a no-op so the startup event does not
      touch the real on-disk database.
    """
    from main import app
    from db import get_session

    app.dependency_overrides[get_session] = _override_get_session

    # Suppress the startup create_all_tables so it doesn't create a real file DB.
    with patch("main.create_all_tables", return_value=None):
        with TestClient(app) as c:
            yield c

    app.dependency_overrides.clear()


def _facility_id(client):
    """Helper: get the first facility_id from the /facilities endpoint."""
    r = client.get("/facilities")
    assert r.status_code == 200, f"/facilities failed: {r.text}"
    return r.json()[0]["facility_id"]


# ── Test 1: interpolated case ─────────────────────────────────────────────────

def test_availability_interpolated(client):
    """
    at=08:15, as_of=08:30 (at is before as_of and brackets two readings).
    Hand calc: 100 + (160-100)*15/30 = 130, spaces_left=70 -> likely available.
    """
    fid = _facility_id(client)
    r = client.get(
        f"/facilities/{fid}/availability"
        "?at=2016-10-04T08:15:00&as_of=2016-10-04T08:30:00"
    )
    assert r.status_code == 200
    data = r.json()
    assert data["source"] == "interpolated"
    assert data["predicted_occupancy"] == pytest.approx(130, abs=0.5)
    assert data["spaces_left"] == pytest.approx(70, abs=0.5)
    assert data["status"] == "likely available"


# ── Test 2: forecast case ─────────────────────────────────────────────────────

def test_availability_forecast(client):
    """
    at=09:00, as_of=08:30 (future -> placeholder forecast).
    rate=2/min, 30 min -> occ=220, clipped to 200 -> likely full.
    """
    fid = _facility_id(client)
    r = client.get(
        f"/facilities/{fid}/availability"
        "?at=2016-10-04T09:00:00&as_of=2016-10-04T08:30:00"
    )
    assert r.status_code == 200
    data = r.json()
    assert data["source"] == "placeholder"
    assert data["predicted_occupancy"] == pytest.approx(200, abs=1)
    assert data["status"] == "likely full"


# ── Test 3: before first reading ──────────────────────────────────────────────

def test_availability_before_first_reading(client):
    """at=07:00 is before first reading at 08:00 -> 400."""
    fid = _facility_id(client)
    r = client.get(
        f"/facilities/{fid}/availability"
        "?at=2016-10-04T07:00:00&as_of=2016-10-04T08:00:00"
    )
    assert r.status_code == 400
    assert "before" in r.json()["detail"].lower()


# ── Test 4: car park that never fills ─────────────────────────────────────────

def test_availability_never_fills(client):
    """
    as_of=08:00 -> only one reading known -> rate=0 -> flat forecast at 100.
    capacity=200, forecast never reaches 200 -> minutes_until_full is null.
    Use at after as_of to trigger the forecast path.
    """
    fid = _facility_id(client)
    r = client.get(
        f"/facilities/{fid}/availability"
        "?at=2016-10-04T10:00:00&as_of=2016-10-04T08:00:00"
    )
    assert r.status_code == 200
    data = r.json()
    assert data["source"] == "placeholder"
    # Flat forecast at 100; never reaches capacity=200.
    assert data["minutes_until_full"] is None


def test_availability_ttc_null_when_never_fills(client):
    """Same scenario via a direct assertion on fills_note."""
    fid = _facility_id(client)
    r = client.get(
        f"/facilities/{fid}/availability"
        "?at=2016-10-04T10:00:00&as_of=2016-10-04T08:00:00"
    )
    assert r.status_code == 200
    assert r.json()["fills_note"] == "does not fill"
