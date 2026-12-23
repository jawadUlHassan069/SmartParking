"""
SmartPark - Availability endpoint tests.

These tests use a small in-memory SQLite database.

The full UCI Parking Birmingham dataset is NOT required.

Run from backend/:

    python -m pytest test_availability.py -v
"""

from datetime import datetime
from unittest.mock import patch

import pytest

from fastapi.testclient import TestClient

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from models import (
    Base,
    OccupancyRecord,
    ParkingFacility,
)


# ═══════════════════════════════════════════════════════════════════════════
# IN-MEMORY TEST DATABASE
# ═══════════════════════════════════════════════════════════════════════════

TEST_ENGINE = create_engine(
    "sqlite://",
    connect_args={
        "check_same_thread": False
    },
    poolclass=StaticPool,
)


TestingSession = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=TEST_ENGINE,
)


def _override_get_session():
    """Provide a session connected to the in-memory test database."""

    session = TestingSession()

    try:
        yield session

    finally:
        session.close()


# ═══════════════════════════════════════════════════════════════════════════
# TEST DATA
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture(scope="module", autouse=True)
def setup_db():
    """
    Create one test car park with readings on two dates.

    October 4:
        08:00 -> 100 cars
        08:30 -> 160 cars

    October 5:
        08:00 -> 50 cars
        08:30 -> 60 cars

    The difference between dates is intentional. It helps detect
    accidental calculations across an overnight gap.
    """

    Base.metadata.create_all(TEST_ENGINE)

    session = TestingSession()


    facility = ParkingFacility(
        name="TestFacility",
        capacity=200,
    )

    session.add(facility)
    session.flush()


    session.add_all([

        # October 4 - First reading.
        OccupancyRecord(
            facility_id=facility.facility_id,
            timestamp=datetime(
                2016, 10, 4, 8, 0, 0
            ),
            occupied_spaces=100,
        ),


        # October 4 - Second reading.
        OccupancyRecord(
            facility_id=facility.facility_id,
            timestamp=datetime(
                2016, 10, 4, 8, 30, 0
            ),
            occupied_spaces=160,
        ),


        # October 5 - First reading.
        # The previous day's last reading was 160.
        # It must not be used to calculate this day's rate.
        OccupancyRecord(
            facility_id=facility.facility_id,
            timestamp=datetime(
                2016, 10, 5, 8, 0, 0
            ),
            occupied_spaces=50,
        ),


        # October 5 - Second reading.
        OccupancyRecord(
            facility_id=facility.facility_id,
            timestamp=datetime(
                2016, 10, 5, 8, 30, 0
            ),
            occupied_spaces=60,
        ),

    ])


    session.commit()
    session.close()


    yield


    Base.metadata.drop_all(TEST_ENGINE)


# ═══════════════════════════════════════════════════════════════════════════
# FASTAPI TEST CLIENT
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture(scope="module")
def client(setup_db):
    """
    Create a FastAPI TestClient.

    The real on-disk database is not used.
    The application startup table-creation function is patched.
    """

    from main import app
    from db import get_session


    app.dependency_overrides[get_session] = (
        _override_get_session
    )


    with patch(
        "main.create_all_tables",
        return_value=None,
    ):

        with TestClient(app) as test_client:

            yield test_client


    app.dependency_overrides.clear()


def _facility_id(client):
    """Retrieve the test facility ID from the API."""

    response = client.get("/facilities")

    assert response.status_code == 200, response.text

    return response.json()[0]["facility_id"]


# ═══════════════════════════════════════════════════════════════════════════
# TEST 1: FRIENDLY CAR PARK LABELS
# ═══════════════════════════════════════════════════════════════════════════

def test_facilities_include_friendly_display_name(client):
    """The frontend receives a friendly name and the original ID remains."""

    response = client.get("/facilities")

    assert response.status_code == 200

    facilities = response.json()

    assert len(facilities) == 1

    assert facilities[0]["display_name"] == "Car Park 01"

    assert facilities[0]["capacity"] == 200

    # The original identifier is retained for internal compatibility.
    assert facilities[0]["name"] == "TestFacility"


# ═══════════════════════════════════════════════════════════════════════════
# TEST 2: INTERPOLATION
# ═══════════════════════════════════════════════════════════════════════════

def test_availability_interpolates_between_same_day_readings(client):
    """
    At 08:15, occupancy is halfway between the two readings.

    08:00 = 100 cars
    08:30 = 160 cars

    Hand calculation:

    Occupancy = 100 + (160 - 100) * (15 / 30)
              = 130 cars

    Free spaces = 200 - 130
                = 70 spaces
    """

    facility_id = _facility_id(client)

    response = client.get(
        f"/facilities/{facility_id}/availability"
        "?at=2016-10-04T08:15:00"
        "&as_of=2016-10-04T08:30:00"
    )


    assert response.status_code == 200, response.text

    data = response.json()


    assert data["source"] == "interpolated"

    assert data["predicted_occupancy"] == pytest.approx(
        130.0,
        abs=0.01,
    )

    assert data["spaces_left"] == pytest.approx(
        70.0,
        abs=0.01,
    )

    assert data["status"] == "likely available"


# ═══════════════════════════════════════════════════════════════════════════
# TEST 3: FORECASTING
# ═══════════════════════════════════════════════════════════════════════════

def test_availability_forecasts_from_same_day_readings(client):
    """
    At 08:30:
        Occupancy = 160 cars

    Previous reading:
        08:00 = 100 cars

    Rate:
        (160 - 100) / 30 = 2 cars/minute

    At 09:00:
        160 + (2 * 30) = 220 cars

    Capacity = 200.

    Display occupancy is clipped to 200.

    The time-to-capacity root is 20 minutes after 08:30.
    """

    facility_id = _facility_id(client)

    response = client.get(
        f"/facilities/{facility_id}/availability"
        "?at=2016-10-04T09:00:00"
        "&as_of=2016-10-04T08:30:00"
    )


    assert response.status_code == 200, response.text

    data = response.json()


    assert data["source"] == "placeholder"

    assert data["predicted_occupancy"] == pytest.approx(
        200.0,
        abs=0.01,
    )

    assert data["spaces_left"] == pytest.approx(
        0.0,
        abs=0.01,
    )

    assert data["status"] == "likely full"

    assert data["minutes_until_full"] == pytest.approx(
        20.0,
        abs=0.1,
    )


# ═══════════════════════════════════════════════════════════════════════════
# TEST 4: BEFORE OPENING TIME
# ═══════════════════════════════════════════════════════════════════════════

def test_availability_before_opening_time_is_rejected(client):
    """A target before 08:00 must return HTTP 400."""

    facility_id = _facility_id(client)

    response = client.get(
        f"/facilities/{facility_id}/availability"
        "?at=2016-10-04T07:00:00"
        "&as_of=2016-10-04T08:00:00"
    )


    assert response.status_code == 400

    assert (
        "before"
        in response.json()["detail"].lower()
    )


# ═══════════════════════════════════════════════════════════════════════════
# TEST 5: AFTER CLOSING TIME
# ═══════════════════════════════════════════════════════════════════════════

def test_availability_after_closing_time_is_rejected(client):
    """A target after 16:30 must return HTTP 400."""

    facility_id = _facility_id(client)

    response = client.get(
        f"/facilities/{facility_id}/availability"
        "?at=2016-10-04T16:31:00"
        "&as_of=2016-10-04T16:00:00"
    )


    assert response.status_code == 400

    assert (
        "closing"
        in response.json()["detail"].lower()
    )


# ═══════════════════════════════════════════════════════════════════════════
# TEST 6: DIFFERENT CALENDAR DATES
# ═══════════════════════════════════════════════════════════════════════════

def test_anchor_and_target_must_be_on_same_date(client):
    """
    An October 4 anchor cannot be used for an October 5 target.
    """

    facility_id = _facility_id(client)

    response = client.get(
        f"/facilities/{facility_id}/availability"
        "?at=2016-10-05T08:30:00"
        "&as_of=2016-10-04T08:30:00"
    )


    assert response.status_code == 400

    assert (
        "same day"
        in response.json()["detail"].lower()
    )


# ═══════════════════════════════════════════════════════════════════════════
# TEST 7: ANCHOR MUST BE AN ACTUAL READING
# ═══════════════════════════════════════════════════════════════════════════

def test_anchor_must_be_an_actual_recorded_reading(client):
    """
    08:15 is not an actual reading in the fixture data.

    It cannot be used as a forecasting anchor.
    """

    facility_id = _facility_id(client)

    response = client.get(
        f"/facilities/{facility_id}/availability"
        "?at=2016-10-04T08:20:00"
        "&as_of=2016-10-04T08:15:00"
    )


    assert response.status_code == 400

    assert (
        "actual recorded reading"
        in response.json()["detail"].lower()
    )


# ═══════════════════════════════════════════════════════════════════════════
# TEST 8: NEW DAY MUST NOT USE PREVIOUS DAY DATA
# ═══════════════════════════════════════════════════════════════════════════

def test_new_day_forecast_does_not_use_previous_day_reading(client):
    """
    October 5:
        08:00 = 50 cars

    Only one reading is known at the anchor.

    Therefore, the placeholder must use a zero rate.

    Expected occupancy at 08:15 = 50 cars.

    The October 4 reading of 160 cars must not be included.
    """

    facility_id = _facility_id(client)

    response = client.get(
        f"/facilities/{facility_id}/availability"
        "?at=2016-10-05T08:15:00"
        "&as_of=2016-10-05T08:00:00"
    )


    assert response.status_code == 200, response.text

    data = response.json()


    assert data["source"] == "placeholder"

    assert data["predicted_occupancy"] == pytest.approx(
        50.0,
        abs=0.01,
    )


# ═══════════════════════════════════════════════════════════════════════════
# TEST 9: ANALYSIS MUST NOT CROSS DATES
# ═══════════════════════════════════════════════════════════════════════════

def test_analysis_does_not_calculate_rates_across_dates(client):
    """
    October 4:
        100 -> 160
        Rate = 60 / 30 = 2 cars/minute

    October 5:
        50 -> 60
        Rate = 10 / 30 = 1/3 cars/minute

    There must be exactly TWO rates.

    A third rate between October 4 and October 5 would indicate
    an incorrect overnight calculation.

    Utilization:

    Day 1:
        30 * (100 + 160) / 2 = 3900 space-minutes

    Day 2:
        30 * (50 + 60) / 2 = 1650 space-minutes

    Total:
        5550 space-minutes
    """

    facility_id = _facility_id(client)

    response = client.get(
        f"/facilities/{facility_id}/analysis"
        "?start=2016-10-04"
        "&end=2016-10-05"
        "&max_gap=120"
    )


    assert response.status_code == 200, response.text

    data = response.json()


    assert data["days_analysed"] == 2

    assert data["num_records"] == 4

    assert len(data["rates_per_minute"]) == 2


    assert data["rates_per_minute"][0] == pytest.approx(
        2.0
    )

    assert data["rates_per_minute"][1] == pytest.approx(
        1.0 / 3.0
    )


    assert data["utilization_space_minutes"] == pytest.approx(
        5550.0
    )


# ═══════════════════════════════════════════════════════════════════════════
# TEST 10: TIME-TO-CAPACITY IS LIMITED TO CLOSING
# ═══════════════════════════════════════════════════════════════════════════

def test_time_to_capacity_search_is_limited_to_same_day_closing(client):
    """
    At 08:30:
        Occupancy = 160
        Rate = 2 cars/minute
        Capacity = 200

    Expected result = 20 minutes.

    Although t_end is 600 minutes, the backend must restrict
    its search to the remaining operating window.
    """

    facility_id = _facility_id(client)

    response = client.get(
        f"/facilities/{facility_id}/time-to-capacity"
        "?as_of=2016-10-04T08:30:00"
        "&t_end=600"
    )


    assert response.status_code == 200, response.text

    data = response.json()


    assert data["minutes_to_full"] == pytest.approx(
        20.0,
        abs=0.1,
    )

    assert data["fills_note"] is None


# ═══════════════════════════════════════════════════════════════════════════
# TEST 11: DEFAULT ANCHOR USES LATEST DAYTIME READING
# ═══════════════════════════════════════════════════════════════════════════

def test_time_to_capacity_default_uses_latest_daytime_reading(client):
    """Without as_of, use the latest valid daytime reading."""

    facility_id = _facility_id(client)

    response = client.get(
        f"/facilities/{facility_id}/time-to-capacity"
    )


    assert response.status_code == 200, response.text

    assert (
        response.json()["as_of"]
        == "2016-10-05T08:30:00"
    )


# ═══════════════════════════════════════════════════════════════════════════
# TEST 12: CAR PARK DOES NOT FILL
# ═══════════════════════════════════════════════════════════════════════════

def test_forecast_does_not_fill_when_only_one_anchor_reading_is_known(client):
    """
    At October 4, 08:00, only one reading is available.

    Therefore:
        Current occupancy = 100
        Estimated rate = 0
        Capacity = 200

    The forecast stays at 100 cars.

    No capacity root exists in the search window.
    """

    facility_id = _facility_id(client)

    response = client.get(
        f"/facilities/{facility_id}/availability"
        "?at=2016-10-04T10:00:00"
        "&as_of=2016-10-04T08:00:00"
    )


    assert response.status_code == 200, response.text

    data = response.json()


    assert data["source"] == "placeholder"

    assert data["minutes_until_full"] is None

    assert data["fills_note"] == "does not fill"