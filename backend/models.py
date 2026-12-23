"""
SmartPark - Database models (SQLAlchemy ORM)

Five tables:
  ParkingFacility  - one row per car park (id, name, capacity)
  OccupancyRecord  - one row per timestamped reading
  PredictionRecord - one row per saved ML prediction (unused until model is built)
  User             - registered user (id, username, password_hash, created_at)
  LoginAttempt     - every login attempt for the guard (id, username, timestamp, success)

SQLAlchemy maps each class to a table.
"""

from datetime import datetime

from sqlalchemy import (
    Column, Integer, String, Float, DateTime, ForeignKey,
    UniqueConstraint, Boolean,
)
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    """All models inherit from this base so SQLAlchemy can find them."""
    pass


class ParkingFacility(Base):
    """One row per car park."""
    __tablename__ = "parking_facility"

    facility_id = Column(Integer, primary_key=True, autoincrement=True)
    name        = Column(String, nullable=False, unique=True)
    capacity    = Column(Integer, nullable=False)

    records     = relationship("OccupancyRecord", back_populates="facility",
                               order_by="OccupancyRecord.timestamp")
    predictions = relationship("PredictionRecord", back_populates="facility")

    def __repr__(self):
        return f"<ParkingFacility id={self.facility_id} name={self.name!r}>"


class OccupancyRecord(Base):
    """One timestamped occupancy reading for one facility."""
    __tablename__ = "occupancy_record"

    record_id       = Column(Integer, primary_key=True, autoincrement=True)
    facility_id     = Column(Integer, ForeignKey("parking_facility.facility_id"),
                             nullable=False, index=True)
    timestamp       = Column(DateTime, nullable=False, index=True)
    occupied_spaces = Column(Float, nullable=False)

    facility = relationship("ParkingFacility", back_populates="records")

    __table_args__ = (
        UniqueConstraint("facility_id", "timestamp", name="uq_facility_timestamp"),
    )


class PredictionRecord(Base):
    """One saved ML prediction (not used until the model is built)."""
    __tablename__ = "prediction_record"

    prediction_id       = Column(Integer, primary_key=True, autoincrement=True)
    facility_id         = Column(Integer, ForeignKey("parking_facility.facility_id"),
                                 nullable=False, index=True)
    target_time         = Column(DateTime, nullable=False)
    predicted_occupancy = Column(Float, nullable=False)
    model_version       = Column(String, nullable=True)
    created_at          = Column(DateTime, default=datetime.utcnow, nullable=False)

    facility = relationship("ParkingFacility", back_populates="predictions")


# ── Authentication models ──────────────────────────────────────────────────────

class User(Base):
    """
    One registered user.
    password_hash stores the Argon2 hash — never the plaintext password.
    """
    __tablename__ = "user"

    id            = Column(Integer, primary_key=True, autoincrement=True)
    username      = Column(String, nullable=False, unique=True, index=True)
    password_hash = Column(String, nullable=False)
    created_at    = Column(DateTime, default=datetime.utcnow, nullable=False)

    def __repr__(self):
        return f"<User id={self.id} username={self.username!r}>"


class LoginAttempt(Base):
    """
    One row per login attempt, used by the login guard to compute scores.
    success=True means the password was correct.
    success=False means it was wrong (or the username does not exist).
    """
    __tablename__ = "login_attempt"

    id        = Column(Integer, primary_key=True, autoincrement=True)
    username  = Column(String, nullable=False, index=True)
    timestamp = Column(DateTime, nullable=False, default=datetime.utcnow)
    success   = Column(Boolean, nullable=False)

    def __repr__(self):
        return (f"<LoginAttempt username={self.username!r} "
                f"ts={self.timestamp} ok={self.success}>")
