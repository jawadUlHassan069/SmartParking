"""Tests for the trained-model forecast and the time-to-full search."""

import os
from datetime import datetime

import pytest

import forecast as fc
import ml_model


def test_fill_search_finds_a_midday_peak():
    """Full from 60 to 120 minutes, half empty at both ends of the window."""

    def curve(t):
        return 100 - abs(t - 90) if t <= 300 else 0

    # Reaches 70 at t = 60, although curve(0) and curve(300) are far below.
    assert fc.first_time_at(curve, 70, 300) == pytest.approx(60, abs=0.01)


def test_fill_search_returns_none_when_level_is_never_reached():
    assert fc.first_time_at(lambda t: 10 + 0.1 * t, 100, 300) is None


def test_fill_search_already_full():
    assert fc.first_time_at(lambda t: 100, 100, 300) == 0.0


def test_missing_model_file_falls_back(monkeypatch, tmp_path):
    monkeypatch.setenv("MODEL_PATH", str(tmp_path / "missing.joblib"))
    ml_model._load_once.cache_clear()
    try:
        assert ml_model.model_forecast(
            "Shopping", 1920, 900, 1.0, datetime(2016, 12, 12, 10, 0), 390
        ) is None
    finally:
        ml_model._load_once.cache_clear()


def test_model_file_is_loaded_once_under_parallel_requests(monkeypatch, tmp_path):
    import sys
    import time
    import types
    from concurrent.futures import ThreadPoolExecutor

    path = tmp_path / "model.joblib"
    path.write_bytes(b"x")
    loads = []

    def slow_load(_path):
        loads.append(1)
        time.sleep(0.05)
        raise ValueError("not a real model")

    monkeypatch.setenv("MODEL_PATH", str(path))
    monkeypatch.setitem(sys.modules, "joblib", types.SimpleNamespace(load=slow_load))
    ml_model._load_once.cache_clear()
    try:
        with ThreadPoolExecutor(8) as pool:
            assert list(pool.map(lambda _: ml_model._load(), range(8))) == [None] * 8
        assert len(loads) == 1
    finally:
        ml_model._load_once.cache_clear()


def test_typical_error_grows_with_distance():
    assert ml_model.typical_error_share(0) == 0
    assert ml_model.typical_error_share(60) < ml_model.typical_error_share(300)


needs_model = pytest.mark.skipif(
    not os.path.exists(os.getenv("MODEL_PATH") or ml_model.DEFAULT_PATH),
    reason="trained model file is not in backend/data/",
)


@needs_model
def test_model_curve_starts_at_the_known_reading():
    curve = ml_model.model_forecast(
        "Shopping", 1920, 900, 1.0, datetime(2016, 12, 12, 10, 0), 390
    )
    assert curve(0) == pytest.approx(900)
    assert all(0 <= curve(t) <= 1920 for t in range(0, 391, 10))


@needs_model
def test_model_is_not_used_for_an_unknown_car_park():
    assert ml_model.model_forecast(
        "BHMBRTARC01", 496, 100, 0.0, datetime(2016, 10, 4, 10, 0), 390
    ) is None
