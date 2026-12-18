"""
SmartPark - Database model tests

Uses an in-memory SQLite database (never the real dataset).
Each test gets a fresh empty database via the `session` fixture.

Hand-calculated checks:
  - A facility with capacity 100 is stored and retrieved correctly.
  - Two occupancy records with known timestamps and values are stored.
  - Duplicate (facility_id, timestamp) insert raises an IntegrityError.
  - A PredictionRecord can be stored and retrieved.
"""

import pytest
from datetime import datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from models import Base, ParkingFacility, OccupancyRecord, PredictionRecord


# ── Fixture: in-memory SQLite session ─────────────────────────────────────────

@pytest.fixture
def session():
    """
    Creates a fresh in-memory database for each test.
    Nothing is written to disk; everything is gone when the test ends.
    """
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    s = Session()
    yield s
    s.close()
    Base.metadata.drop_all(engine)


# ── ParkingFacility ───────────────────────────────────────────────────────────

def test_create_facility(session):
    f = ParkingFacility(name="TestLot", capacity=100)
    session.add(f)
    session.commit()

    retrieved = session.query(ParkingFacility).filter_by(name="TestLot").first()
    assert retrieved is not None
    assert retrieved.capacity == 100
    assert retrieved.facility_id is not None   # autoincrement assigned


def test_facility_name_unique(session):
    """Two facilities with the same name should not be allowed."""
    from sqlalchemy.exc import IntegrityError
    session.add(ParkingFacility(name="Duplicate", capacity=50))
    session.commit()
    session.add(ParkingFacility(name="Duplicate", capacity=60))
    with pytest.raises(IntegrityError):
        session.commit()


# ── OccupancyRecord ───────────────────────────────────────────────────────────

def test_create_occupancy_records(session):
    """
    Two records for the same facility, 30 minutes apart.
    Hand values: occupancy 100 at t0, 160 at t1.
    """
    f = ParkingFacility(name="Lot1", capacity=200)
    session.add(f)
    session.flush()

    t0 = datetime(2016, 10, 4, 8, 0, 0)
    t1 = datetime(2016, 10, 4, 8, 30, 0)

    session.add(OccupancyRecord(facility_id=f.facility_id, timestamp=t0, occupied_spaces=100))
    session.add(OccupancyRecord(facility_id=f.facility_id, timestamp=t1, occupied_spaces=160))
    session.commit()

    records = (session.query(OccupancyRecord)
               .filter_by(facility_id=f.facility_id)
               .order_by(OccupancyRecord.timestamp)
               .all())
    assert len(records) == 2
    assert records[0].occupied_spaces == 100
    assert records[1].occupied_spaces == 160


def test_duplicate_timestamp_raises(session):
    """The same (facility_id, timestamp) pair must be rejected."""
    from sqlalchemy.exc import IntegrityError
    f = ParkingFacility(name="Lot2", capacity=50)
    session.add(f)
    session.flush()

    ts = datetime(2016, 10, 4, 9, 0, 0)
    session.add(OccupancyRecord(facility_id=f.facility_id, timestamp=ts, occupied_spaces=20))
    session.commit()
    session.add(OccupancyRecord(facility_id=f.facility_id, timestamp=ts, occupied_spaces=25))
    with pytest.raises(IntegrityError):
        session.commit()


def test_facility_records_relationship(session):
    """facility.records should return all OccupancyRecords via the relationship."""
    f = ParkingFacility(name="Lot3", capacity=80)
    session.add(f)
    session.flush()

    # Use minutes 0, 15, 30 — not multiples of 30 that could overflow to minute=60.
    for i, minute in enumerate([0, 15, 30]):
        session.add(OccupancyRecord(
            facility_id=f.facility_id,
            timestamp=datetime(2016, 10, 4, 8, minute, 0),
            occupied_spaces=50 + i * 10,
        ))
    session.commit()

    # Expire the cache so SQLAlchemy re-fetches from the database.
    session.expire(f)
    assert len(f.records) == 3


# ── PredictionRecord ──────────────────────────────────────────────────────────

def test_create_prediction_record(session):
    f = ParkingFacility(name="Lot4", capacity=120)
    session.add(f)
    session.flush()

    pr = PredictionRecord(
        facility_id=f.facility_id,
        target_time=datetime(2016, 10, 4, 12, 0, 0),
        predicted_occupancy=95.5,
        model_version="v0.1",
    )
    session.add(pr)
    session.commit()

    retrieved = session.query(PredictionRecord).filter_by(facility_id=f.facility_id).first()
    assert retrieved.predicted_occupancy == 95.5
    assert retrieved.model_version == "v0.1"
