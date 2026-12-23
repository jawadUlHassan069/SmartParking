"""Additional unit tests for SmartPark's Numerical Analysis engine.

Place this file in the repository's backend/ directory.
Run from the repository root with:
    python -m pytest -q

These tests exercise boundary conditions and error handling for the existing
functions in backend/na_engine.py. They do not require a database or API key.
"""

import pytest

from backend.na_engine import (
    bisection,
    find_peaks,
    interpolate,
    rate_of_change,
    rates,
    time_to_capacity,
    trapezoidal,
)


# ---------------------------------------------------------------------------
# Lab 7: First-order Lagrange interpolation
# ---------------------------------------------------------------------------


def test_interpolate_reversed_reading_order():
    """The function should also work when the two known readings are reversed."""
    assert interpolate(30, 160, 0, 100, 10) == pytest.approx(120)


def test_interpolate_at_both_boundaries():
    assert interpolate(0, 100, 30, 160, 0) == pytest.approx(100)
    assert interpolate(0, 100, 30, 160, 30) == pytest.approx(160)


@pytest.mark.parametrize("target_time", [-1, 31])
def test_interpolate_rejects_extrapolation_on_both_sides(target_time):
    with pytest.raises(ValueError, match="extrapolation"):
        interpolate(0, 100, 30, 160, target_time)


def test_interpolate_rejects_equal_reading_times():
    with pytest.raises(ValueError, match="different times"):
        interpolate(10, 100, 10, 160, 10)


# ---------------------------------------------------------------------------
# Lab 8: First finite difference / rate of change
# ---------------------------------------------------------------------------


def test_rate_of_change_when_parking_is_filling():
    assert rate_of_change(0, 100, 30, 160) == pytest.approx(2)


def test_rate_of_change_when_parking_is_emptying():
    assert rate_of_change(0, 160, 30, 100) == pytest.approx(-2)


def test_rate_of_change_when_occupancy_is_steady():
    assert rate_of_change(0, 100, 30, 100) == pytest.approx(0)


def test_rate_of_change_rejects_equal_times():
    with pytest.raises(ValueError, match="different times"):
        rate_of_change(5, 100, 5, 120)


def test_rates_calculates_each_consecutive_interval():
    times = [0, 30, 60]
    values = [100, 160, 100]
    assert rates(times, values) == pytest.approx([2, -2])


def test_rates_rejects_a_duplicate_timestamp():
    with pytest.raises(ValueError, match="different times"):
        rates([0, 30, 30], [100, 120, 130])


# ---------------------------------------------------------------------------
# Lab 8: Peak finding (positive rate followed by negative rate)
# ---------------------------------------------------------------------------


def test_find_peaks_detects_rising_then_falling_occupancy():
    times = [0, 10, 20, 30]
    values = [100, 120, 150, 130]
    assert find_peaks(times, values) == [20]


def test_find_peaks_does_not_report_a_trough():
    times = [0, 10, 20]
    values = [150, 100, 130]
    assert find_peaks(times, values) == []


def test_find_peaks_returns_empty_for_monotonic_increase():
    assert find_peaks([0, 10, 20], [100, 120, 140]) == []


def test_find_peaks_ignores_a_flat_section_between_rising_and_falling():
    """The current implementation requires an immediate + to - sign change."""
    times = [0, 10, 20, 30]
    values = [100, 120, 120, 100]
    assert find_peaks(times, values) == []


# ---------------------------------------------------------------------------
# Lab 10: Trapezoidal rule with unequal intervals
# ---------------------------------------------------------------------------


def test_trapezoidal_calculates_unequal_intervals():
    # First area: 10 * (0 + 10) / 2 = 50
    # Second area: 20 * (10 + 10) / 2 = 200
    assert trapezoidal([0, 10, 30], [0, 10, 10]) == pytest.approx(250)


def test_trapezoidal_includes_a_gap_equal_to_max_gap():
    # Both intervals are exactly 10 minutes, so both are included.
    assert trapezoidal([0, 10, 20], [2, 2, 2], max_gap=10) == pytest.approx(40)


def test_trapezoidal_skips_only_gaps_larger_than_max_gap():
    # The 11-minute interval is skipped; the 5-minute interval is included.
    assert trapezoidal([0, 5, 16], [2, 2, 2], max_gap=10) == pytest.approx(10)


def test_trapezoidal_rejects_different_array_lengths():
    with pytest.raises(ValueError, match="same length"):
        trapezoidal([0, 10, 20], [100, 120])


def test_trapezoidal_rejects_decreasing_times():
    with pytest.raises(ValueError, match="increasing order"):
        trapezoidal([0, 20, 10], [100, 120, 110])


def test_trapezoidal_returns_zero_for_one_reading():
    assert trapezoidal([0], [100]) == pytest.approx(0)


# ---------------------------------------------------------------------------
# Lab 4: Bisection root finding
# ---------------------------------------------------------------------------


def test_bisection_finds_root_when_function_changes_from_negative_to_positive():
    assert bisection(lambda x: x - 5, 0, 10) == pytest.approx(5, abs=1e-4)


def test_bisection_finds_root_when_function_changes_from_positive_to_negative():
    assert bisection(lambda x: x - 5, 10, 0) == pytest.approx(5, abs=1e-4)


def test_bisection_returns_left_endpoint_when_it_is_already_a_root():
    assert bisection(lambda x: x - 5, 5, 10) == pytest.approx(5)


def test_bisection_returns_right_endpoint_when_it_is_already_a_root():
    assert bisection(lambda x: x - 5, 0, 5) == pytest.approx(5)


def test_bisection_rejects_interval_without_sign_change():
    with pytest.raises(ValueError, match="same sign"):
        bisection(lambda x: x * x + 1, -2, 2)


# ---------------------------------------------------------------------------
# Lab 4: Time until a parking facility reaches capacity
# ---------------------------------------------------------------------------


def test_time_to_capacity_finds_increasing_forecast_crossing():
    forecast = lambda t: 100 + 2 * t
    assert time_to_capacity(forecast, 200, 0, 100) == pytest.approx(50, abs=1e-3)


def test_time_to_capacity_finds_decreasing_forecast_crossing():
    forecast = lambda t: 200 - 2 * t
    assert time_to_capacity(forecast, 100, 0, 100) == pytest.approx(50, abs=1e-3)


def test_time_to_capacity_returns_none_when_capacity_is_not_reached():
    forecast = lambda t: 100 + 2 * t
    assert time_to_capacity(forecast, 500, 0, 100) is None


def test_time_to_capacity_returns_start_when_already_at_capacity():
    forecast = lambda t: 100 + 2 * t
    assert time_to_capacity(forecast, 100, 0, 100) == pytest.approx(0)


def test_time_to_capacity_returns_end_when_capacity_is_reached_at_end():
    forecast = lambda t: 100 + 2 * t
    assert time_to_capacity(forecast, 200, 0, 50) == pytest.approx(50)
