"""
SmartPark ML feature calculation.

The feature definitions must match the training notebook exactly.
"""

from datetime import datetime
import math


def _validate_timestamp(value, name):
    """Validate a timestamp used by the forecasting model."""

    if not isinstance(value, datetime):
        raise ValueError(
            f"{name} must be a datetime."
        )

    if value.tzinfo is not None and value.utcoffset() is not None:
        raise ValueError(
            f"{name} must be timezone-naive."
        )


def anchor_features(
    cap,
    last_ts,
    last_occ,
    prev_ts=None,
    prev_occ=None,
):
    """
    Calculate model features available at the forecast anchor.

    Parameters
    ----------
    cap:
        Facility capacity in spaces.

    last_ts:
        Timestamp of the latest known reading.

    last_occ:
        Occupied spaces at the latest reading.

    prev_ts:
        Timestamp of the previous reading on the same day.

    prev_occ:
        Occupied spaces at the previous reading.

    Returns
    -------
    rate_now:
        Current occupancy fraction.

    delta:
        Change in occupancy fraction per minute.

    Notes
    -----
    The first reading of a day has delta = 0.

    Readings from a previous calendar day must never be used.
    """

    _validate_timestamp(
        last_ts,
        "last_ts",
    )

    try:
        cap = float(cap)
        last_occ = float(last_occ)

    except (TypeError, ValueError) as exc:
        raise ValueError(
            "Capacity and last occupancy must be numeric."
        ) from exc


    if not math.isfinite(cap) or cap <= 0:
        raise ValueError(
            "Capacity must be a finite number greater than zero."
        )

    if not math.isfinite(last_occ):
        raise ValueError(
            "Last occupancy must be finite."
        )

    if not 0 <= last_occ <= cap:
        raise ValueError(
            "Last occupancy must be between zero and capacity."
        )


    # --------------------------------------------------------
    # Feature 1: current occupancy fraction.
    # --------------------------------------------------------

    rate_now = last_occ / cap


    # --------------------------------------------------------
    # Feature 2: first finite difference.
    # --------------------------------------------------------

    delta = 0.0

    if prev_ts is not None and prev_occ is not None:

        _validate_timestamp(
            prev_ts,
            "prev_ts",
        )

        prev_occ = float(prev_occ)

        if not math.isfinite(prev_occ):
            raise ValueError(
                "Previous occupancy must be finite."
            )

        if not 0 <= prev_occ <= cap:
            raise ValueError(
                "Previous occupancy must be between zero and capacity."
            )


        # Only use the previous reading from the same day.
        if prev_ts.date() == last_ts.date():

            elapsed_minutes = (
                last_ts - prev_ts
            ).total_seconds() / 60.0

            if elapsed_minutes > 0:

                previous_rate = prev_occ / cap

                delta = (
                    rate_now - previous_rate
                ) / elapsed_minutes


    return (
        float(rate_now),
        float(delta),
    )