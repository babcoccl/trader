"""Tests for ``src/trader/backtest/portfolio.py`` (P4.0f)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from trader.backtest.portfolio import (
    evaluate_portfolio,
    independent_half_kelly,
    live_incubation_cone,
)


def _daily_index(n: int) -> pd.DatetimeIndex:
    return pd.date_range("2024-01-01", periods=n, freq="D")


def test_half_kelly_positive_drift_half_of_full() -> None:
    rng = np.random.default_rng(0)
    rets = pd.Series(0.001 + 0.01 * rng.standard_normal(400), index=_daily_index(400))
    out = independent_half_kelly(rets)
    assert out["full_kelly"] > 0.0
    assert out["half_kelly"] == pytest.approx(0.5 * out["full_kelly"])
    assert out["recommended_weight"] <= 1.0


def test_half_kelly_crash_day_caps_weight() -> None:
    rng = np.random.default_rng(1)
    rets = 0.002 + 0.005 * rng.standard_normal(400)
    rets[200] = -0.50
    series = pd.Series(rets, index=_daily_index(400))
    out = independent_half_kelly(series)
    assert out["shock_cap"] == pytest.approx(0.20 / 0.50, rel=1e-9)
    assert out["recommended_weight"] <= 0.40 + 1e-12


def test_half_kelly_negative_drift_zero() -> None:
    rng = np.random.default_rng(2)
    rets = pd.Series(-0.002 + 0.01 * rng.standard_normal(400), index=_daily_index(400))
    out = independent_half_kelly(rets)
    assert out["full_kelly"] == 0.0
    assert out["half_kelly"] == 0.0
    assert out["recommended_weight"] == 0.0


def test_half_kelly_insufficient_data_zero() -> None:
    rets = pd.Series([0.001] * 10, index=_daily_index(10))
    out = independent_half_kelly(rets)
    assert out["recommended_weight"] == 0.0


def test_incubation_cone_deterministic_and_ordered() -> None:
    rng = np.random.default_rng(3)
    rets = pd.Series(0.001 + 0.02 * rng.standard_normal(500), index=_daily_index(500))
    cone_a = live_incubation_cone(rets, seed=42)
    cone_b = live_incubation_cone(rets, seed=42)
    assert cone_a == cone_b
    assert len(cone_a["checkpoints"]) == 5
    for cp in cone_a["checkpoints"]:
        assert cp["p05"] <= cp["p25"] <= cp["p50"] <= cp["p75"] <= cp["p95"]
    assert cone_a["cone_dd95"] <= 0.0


def test_incubation_cone_clamps_to_horizon() -> None:
    rng = np.random.default_rng(4)
    rets = pd.Series(0.001 + 0.02 * rng.standard_normal(300), index=_daily_index(300))
    cone = live_incubation_cone(rets, horizon_days=90, seed=42)
    assert [cp["day"] for cp in cone["checkpoints"]] == [30.0, 60.0, 90.0]


def test_evaluate_identical_sleeves_warn_high_corr() -> None:
    rng = np.random.default_rng(5)
    rets = 0.001 + 0.01 * rng.standard_normal(300)
    eq = pd.Series((1.0 + rets).cumprod(), index=_daily_index(300))
    out = evaluate_portfolio({"sleeve_a": eq, "sleeve_b": eq.copy()})
    assert len(out["high_corr_pairs"]) == 1
    pair = out["high_corr_pairs"][0]
    assert pair["corr"] == pytest.approx(1.0, abs=1e-9)
    assert out["correlation"]["sleeve_a"]["sleeve_b"] == pytest.approx(1.0, abs=1e-9)


def test_evaluate_orthogonal_sleeves_no_warnings_diversification() -> None:
    n = 1024
    idx = _daily_index(n)
    # Deterministic orthogonal streams: sine/cosine over integer cycles have
    # exactly zero sample correlation and identical drift/volatility, so the
    # equal-weight blend diversifies in a reproducible way.
    t = np.arange(n, dtype=float)
    cycles = 2.0 * np.pi * t / 256.0
    drift = 0.0005
    amp = 0.01
    r1 = drift + amp * np.sin(cycles)
    r2 = drift + amp * np.cos(cycles)
    eq1 = pd.Series((1.0 + r1).cumprod(), index=idx)
    eq2 = pd.Series((1.0 + r2).cumprod(), index=idx)
    out = evaluate_portfolio({"sleeve_a": eq1, "sleeve_b": eq2})
    corr = abs(out["correlation"]["sleeve_a"]["sleeve_b"])
    assert corr < 0.10
    assert out["high_corr_pairs"] == []
    port = out["portfolio"]
    single_a = out["per_sleeve"]["sleeve_a"]["metrics"]
    single_b = out["per_sleeve"]["sleeve_b"]["metrics"]
    worst_single_dd = min(single_a["max_dd"], single_b["max_dd"])
    best_single_sharpe = max(single_a["sharpe"], single_b["sharpe"])
    assert port["max_dd"] >= worst_single_dd - 1e-12
    assert port["sharpe"] >= best_single_sharpe - 1e-12


def test_evaluate_validates_weights() -> None:
    idx = _daily_index(100)
    eq = pd.Series(np.linspace(1.0, 1.5, 100), index=idx)
    with pytest.raises(ValueError, match="positive"):
        evaluate_portfolio({"a": eq}, weights={"a": 0.0})
    with pytest.raises(ValueError, match="missing"):
        evaluate_portfolio({"a": eq, "b": eq.copy()}, weights={"a": 1.0})
