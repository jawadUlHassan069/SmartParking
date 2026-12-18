"""
SmartPark - Dataset loader

Run from backend/:
  python load_data.py

What it does:
  1. Reads backend/data/dataset.csv (UCI Parking Birmingham).
  2. Cleans the data (see CLEANING RULES below).
  3. Loads each facility and its readings into the database.
  4. Prints how many rows each rule removed or changed.
  5. Is safe to run a second time: existing rows are skipped, not duplicated.

If dataset.csv is missing, the script prints a clear message and exits.
The backend server starts fine without this script having been run.

CLEANING RULES (each rule is documented at the point where it is applied):
  A. Drop rows where Capacity is missing or zero.
  B. Parse LastUpdated as a datetime; drop rows that cannot be parsed.
  C. Drop duplicate (SystemCodeNumber, LastUpdated) rows (keep first).
  D. Clip negative occupancy to 0 (record the count).
  E. Clip occupancy above capacity to capacity (record the count).
  F. Sort by SystemCodeNumber and then by timestamp.
"""

import os
import sys

import pandas as pd

# ── Path setup ────────────────────────────────────────────────────────────────
# This script is run directly (python load_data.py), so we add the backend
# directory to the path so it can import db and models.
THIS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, THIS_DIR)

CSV_PATH = os.path.join(THIS_DIR, "data", "dataset.csv")


def load():
    # ── Check the file exists ─────────────────────────────────────────────────
    if not os.path.exists(CSV_PATH):
        print(
            f"\n[load_data] dataset.csv not found at:\n  {CSV_PATH}\n"
            "Place the UCI Parking Birmingham CSV there and run again.\n"
            "The backend server works without it; this is a separate step.\n"
        )
        sys.exit(0)   # exit cleanly, not an error

    print(f"[load_data] Reading {CSV_PATH} ...")
    df = pd.read_csv(CSV_PATH)
    total_start = len(df)
    print(f"  Rows read: {total_start}")

    # ── RULE A: Drop rows with missing or zero Capacity ───────────────────────
    # A car park with capacity 0 would cause division-by-zero in availability.
    before = len(df)
    df = df.dropna(subset=["Capacity", "SystemCodeNumber"])
    df = df[df["Capacity"] > 0]
    print(f"  Rule A (bad capacity):   removed {before - len(df)} rows")

    # ── RULE B: Parse LastUpdated; drop unparseable rows ──────────────────────
    before = len(df)
    df["LastUpdated"] = pd.to_datetime(df["LastUpdated"], errors="coerce")
    df = df.dropna(subset=["LastUpdated"])
    print(f"  Rule B (bad timestamp):  removed {before - len(df)} rows")

    # ── RULE C: Drop duplicate (SystemCodeNumber, LastUpdated) ────────────────
    # The dataset occasionally repeats a reading. Keep the first occurrence.
    before = len(df)
    df = df.drop_duplicates(subset=["SystemCodeNumber", "LastUpdated"], keep="first")
    print(f"  Rule C (duplicates):     removed {before - len(df)} rows")

    # ── RULE D: Clip negative occupancy to 0 ─────────────────────────────────
    # Negative values are sensor errors. We clip (not drop) so we don't lose
    # the timestamp from the sequence; a reading of 0 is still informative.
    neg_count = (df["Occupancy"] < 0).sum()
    df["Occupancy"] = df["Occupancy"].clip(lower=0)
    print(f"  Rule D (negative occ):   clipped {neg_count} rows to 0")

    # ── RULE E: Clip occupancy above capacity ─────────────────────────────────
    # Same reasoning: clip rather than drop to keep the time sequence intact.
    over_count = (df["Occupancy"] > df["Capacity"]).sum()
    df["Occupancy"] = df.apply(
        lambda row: min(row["Occupancy"], row["Capacity"]), axis=1
    )
    print(f"  Rule E (over capacity):  clipped {over_count} rows to capacity")

    # ── RULE F: Sort by facility and time ─────────────────────────────────────
    df = df.sort_values(["SystemCodeNumber", "LastUpdated"]).reset_index(drop=True)
    print(f"  Rule F (sorted). Final row count: {len(df)}")

    # ── Load into the database ────────────────────────────────────────────────
    from db import SessionLocal, create_all_tables
    from models import ParkingFacility, OccupancyRecord

    create_all_tables()
    session = SessionLocal()

    facilities_added  = 0
    records_added     = 0
    records_skipped   = 0

    # Group by facility so we do one facility at a time.
    for facility_code, group in df.groupby("SystemCodeNumber"):
        capacity = int(group["Capacity"].iloc[0])
        name     = str(facility_code)

        # Get or create the facility row.
        facility = session.query(ParkingFacility).filter_by(name=name).first()
        if facility is None:
            facility = ParkingFacility(name=name, capacity=capacity)
            session.add(facility)
            session.flush()   # assigns facility_id without committing
            facilities_added += 1

        # Insert occupancy records; skip any that already exist (safe re-run).
        for _, row in group.iterrows():
            ts = row["LastUpdated"].to_pydatetime()
            exists = session.query(OccupancyRecord).filter_by(
                facility_id=facility.facility_id,
                timestamp=ts,
            ).first()
            if exists:
                records_skipped += 1
                continue

            session.add(OccupancyRecord(
                facility_id=facility.facility_id,
                timestamp=ts,
                occupied_spaces=float(row["Occupancy"]),
            ))
            records_added += 1

        session.commit()

    session.close()
    print(
        f"\n[load_data] Done.\n"
        f"  Facilities added : {facilities_added}\n"
        f"  Records added    : {records_added}\n"
        f"  Records skipped  : {records_skipped} (already in database)\n"
    )


if __name__ == "__main__":
    load()
