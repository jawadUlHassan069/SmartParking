"""
SmartPark - Database connection and session management

Reads DATABASE_URL from the environment (backend/.env).
  - If DATABASE_URL is set, it uses that (PostgreSQL in production).
  - If it is not set, it falls back to SQLite stored in backend/smartpark.db.
    This keeps tests and local development simple with zero configuration.

Usage in other modules:
  from db import SessionLocal, engine
  with SessionLocal() as session:
      facilities = session.query(ParkingFacility).all()

Call create_all_tables() once at application startup to create any missing tables.
"""

import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from dotenv import load_dotenv

# Load variables from backend/.env into os.environ.
# load_dotenv() does nothing if .env does not exist, so this is safe.
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), ".env"))

# ── Database URL ──────────────────────────────────────────────────────────────
# PostgreSQL example: postgresql://user:password@localhost:5432/smartpark
# SQLite example:     sqlite:///./smartpark.db
DATABASE_URL = os.getenv("DATABASE_URL", "")

# If no DATABASE_URL is set, default to SQLite inside the backend/ folder.
# Using an absolute path ensures the file is always created in backend/,
# whether the app is started from backend/ or from the project root.
if not DATABASE_URL:
    _backend_dir = os.path.dirname(os.path.abspath(__file__))
    DATABASE_URL = f"sqlite:///{os.path.join(_backend_dir, 'smartpark.db')}"

# SQLite needs connect_args={"check_same_thread": False} when used with FastAPI
# because FastAPI can call the same connection from different threads.
# For PostgreSQL this argument is not needed; we add it only for SQLite.
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(DATABASE_URL, connect_args=connect_args)

# A factory that produces new database sessions.
# autocommit=False means we must call session.commit() explicitly.
# autoflush=False means SQLAlchemy will not send SQL until we ask it to.
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def create_all_tables():
    """
    Create all tables that are defined in models.py if they do not exist yet.
    Safe to call multiple times; it will not drop existing tables.
    Called once when main.py starts.
    """
    from models import Base   # import here to avoid circular imports
    Base.metadata.create_all(bind=engine)


def get_session():
    """
    FastAPI dependency: yields a database session and closes it when done.

    Usage in an endpoint:
      from fastapi import Depends
      from db import get_session
      def my_endpoint(session: Session = Depends(get_session)):
          ...
    """
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
