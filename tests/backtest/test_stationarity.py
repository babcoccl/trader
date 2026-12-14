"""Tests for the pre-backtest stationarity gate (P4.0e)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from trader.backtest.stationarity import (
    adf_test,
    hurst_exponent,
    ou_half_life,
    stationarity_screen,
)


def _ar1_series(n: int = 500, phi: float = 0.85, seed: int = 42) -> np.ndarray:
    rng = np.random.default_rng(seed)
    eps = rng.standard_normal(n)
    y = np.zeros(n)
    for t in range(1, n):
        y[t] = phi * y[t - 1] + eps[t]
    return y


def test_ar1_mean_reverting_series_passes_gate() -> None:
    y = _ar1_series()
    adf = adf_test(y)
    hurst = hurst_exponent(y)
    half_life = ou_half_life(y)
    screen = stationarity_screen(pd.Series(y), name="synthetic_ar1")

    assert adf["is_stationary_5pct"] is True
    assert hurst < 0.35
    assert 2.5 <= half_life <= 7.0
    assert screen["verdict"] == "PASS"
    assert screen["half_life"] == half_life
    assert screen["hurst"] == hurst
    assert screen["adf_t"] == adf["adf_t"]


def test_random_walk_fails_gate() -> None:
    rng = np.random.default_rng(42)
    rw = np.cumsum(rng.standard_normal(500))
    adf = adf_test(rw)
    hurst = hurst_exponent(rw)
    screen = stationarity_screen(pd.Series(rw), name="random_walk")

    assert adf["is_stationary_5pct"] is False
    assert hurst > 0.40
    assert screen["verdict"] == "FAIL"


def test_monotonic_trend_fails_gate() -> None:
    trend = np.arange(300, dtype=np.float64)
    hurst = hurst_exponent(trend)
    half_life = ou_half_life(trend)
    screen = stationarity_screen(pd.Series(trend), name="trend")

    assert hurst > 0.80
    assert half_life == float("inf")
    assert screen["verdict"] == "FAIL"


def test_short_series_is_not_stationary() -> None:
    short = np.arange(10, dtype=np.float64)
    adf = adf_test(short)
    assert adf["is_stationary_5pct"] is False
    assert adf["adf_t"] == 0.0
    assert adf["n_obs"] == 10.0


def test_non_finite_values_are_filtered() -> None:
    y = _ar1_series()
    dirty = np.concatenate([y, [np.nan, np.inf, -np.inf]])
    clean = adf_test(y)
    dirty_result = adf_test(dirty)
    assert dirty_result["adf_t"] == clean["adf_t"]
    assert dirty_result["n_obs"] == clean["n_obs"]


def test_hourly_datetime_index_half_life_converts_to_days() -> None:
    """An hourly OU series with a ~5-day half-life (~120 hourly bars) must
    convert to ~5 days and pass the 2-60 day window, not be rejected as
    120 > 60 bars."""
    rng = np.random.default_rng(42)
    n = 8000
    eps = rng.standard_normal(n)
    phi = 0.99423  # half-life ~120 hourly bars ~ 5 days
    y = np.zeros(n)
    for t in range(1, n):
        y[t] = phi * y[t - 1] + eps[t]
    index = pd.date_range("2024-01-01", periods=n, freq="h")
    screen = stationarity_screen(pd.Series(y, index=index), name="hourly_ou")

    assert screen["bar_days"] == pytest.approx(1 / 24)
    assert screen["half_life"] == pytest.approx(
        screen["half_life_bars"] * (1 / 24), rel=1e-9
    )
    assert 2.0 <= screen["half_life"] <= 60.0
    assert screen["half_life_bars"] > 60.0
    assert screen["verdict"] == "PASS"


def test_hurst_short_and_zero_variance_fallbacks() -> None:
    assert hurst_exponent(np.arange(10), max_lag=20) == pytest.approx(0.5)
    assert hurst_exponent(np.full(100, 1.0), max_lag=20) == pytest.approx(0.5)


def test_ou_half_life_needs_three_points() -> None:
    assert ou_half_life(np.array([1.0, 1.1])) == float("inf")


def test_stationarity_nonpositive_bar_spacing_defaults_to_daily() -> None:
    y = _ar1_series(n=160, phi=0.5)
    index = pd.DatetimeIndex([pd.Timestamp("2024-01-01")] * len(y))
    screen = stationarity_screen(pd.Series(y, index=index), name="duplicate_stamps")

    assert screen["bar_days"] == pytest.approx(1.0)
    assert screen["half_life"] == pytest.approx(screen["half_life_bars"])
