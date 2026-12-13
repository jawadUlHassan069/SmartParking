import pytest
from backend.na_engine import (interpolate, rate_of_change, find_peaks,
                       trapezoidal, bisection, time_to_capacity)


def test_interpolate():
    assert interpolate(0, 100, 30, 160, 10) == pytest.approx(120)
    assert interpolate(0, 100, 30, 160, 20) == pytest.approx(140)
    assert interpolate(0, 100, 30, 160, 0) == pytest.approx(100)  # at a reading


def test_interpolate_errors():
    with pytest.raises(ValueError):
        interpolate(5, 1, 5, 2, 5)       # same time
    with pytest.raises(ValueError):
        interpolate(0, 100, 30, 160, 45)  # extrapolation


def test_rate():
    assert rate_of_change(0, 100, 30, 160) == pytest.approx(2)
    assert rate_of_change(0, 160, 30, 100) == pytest.approx(-2)


def test_peaks():
    times = [0, 30, 60, 90, 120]
    values = [100, 160, 180, 150, 170]
    assert find_peaks(times, values) == [60]  # 90 is a low point, not a peak


def test_trapezoidal():
    assert trapezoidal([0, 30, 60], [100, 160, 180]) == pytest.approx(9000)
    assert 9000 / 60 == 150  # space-hours


def test_trapezoidal_skips_overnight_gap():
    times = [0, 60, 1000, 1060]          # big gap between 60 and 1000
    values = [100, 120, 90, 100]
    with_gap = trapezoidal(times, values, max_gap=120)
    assert with_gap == pytest.approx(60 * 110 + 60 * 95)


def test_bisection():
    assert bisection(lambda x: x**2 - 4, 1, 3) == pytest.approx(2, abs=1e-3)
    with pytest.raises(ValueError):
        bisection(lambda x: x**2 + 1, 0, 3)


def test_time_to_capacity():
    forecast = lambda t: 100 + 2 * t     # rises 2 spaces/minute
    assert time_to_capacity(forecast, 200, 0, 120) == pytest.approx(50, abs=1e-3)
    assert time_to_capacity(forecast, 500, 0, 120) is None  # never fills