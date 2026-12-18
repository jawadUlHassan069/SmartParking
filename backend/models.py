"""
SmartPark - Database models (SQLAlchemy ORM)

Three tables mirror the design in the context file section 6:
  ParkingFacility  - one row per car park (id, name, capacity)
  OccupancyRecord  - one row per timestamped reading
  PredictionRecord - one row per saved ML prediction (unused until model is built)

SQLAlchemy maps each class to a table. The relationships let us write
  facility.records  to get all readings for a facility.
"""

from datetime import datetime

from sqlalchemy import (
    Column, Integer, String, Float, DateTime, ForeignKey, UniqueConstraint,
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

    # Back-reference: facility.records gives all OccupancyRecords for this facility.
    records     = relationship("OccupancyRecord", back_populates="facility",
                               order_by="OccupancyRecord.timestamp")
    predictions = relationship("PredictionRecord", back_populates="facility")

    def __repr__(self):
        return f"<ParkingFacility id={self.facility_id} name={self.name!r}>"


class OccupancyRecord(Base):
    """One timestamped occupancy reading for one facility."""
    __tablename__ = "occupancy_record"

    record_id      = Column(Integer, primary_key=True, autoincrement=True)
    facility_id    = Column(Integer, ForeignKey("parking_facility.facility_id"),
                            nullable=False, index=True)
    timestamp      = Column(DateTime, nullable=False, index=True)
    occupied_spaces = Column(Float, nullable=False)

    facility = relationship("ParkingFacility", back_populates="records")

    # A facility cannot have two readings at the exact same timestamp.
    __table_args__ = (
        UniqueConstraint("facility_id", "timestamp", name="uq_facility_timestamp"),
    )

    def __repr__(self):
        return (f"<OccupancyRecord facility={self.facility_id} "
                f"ts={self.timestamp} occ={self.occupied_spaces}>")


class PredictionRecord(Base):
    """
    One saved prediction. Not used until the ML model is built (Phase 3).
    The table is created now so the schema is complete.
    """
    __tablename__ = "prediction_record"

    prediction_id       = Column(Integer, primary_key=True, autoincrement=True)
    facility_id         = Column(Integer, ForeignKey("parking_facility.facility_id"),
                                 nullable=False, index=True)
    target_time         = Column(DateTime, nullable=False)
    predicted_occupancy = Column(Float, nullable=False)
    model_version       = Column(String, nullable=True)   # e.g. "v1.0"
    created_at          = Column(DateTime, default=datetime.utcnow, nullable=False)

    facility = relationship("ParkingFacility", back_populates="predictions")

    def __repr__(self):
        return (f"<PredictionRecord facility={self.facility_id} "
                f"target={self.target_time} pred={self.predicted_occupancy}>")
