"""Tests for P5.2 portfolio risk and survival upgrades."""

import json
import math

import numpy as np
import pandas as pd
import pytest

from trader.backtest.portfolio import (
    cole_correlation_audit,
    cppi_drawdown_overlay,
    evaluate_portfolio,
    fitness_feedback_control,
    rebalanced_portfolio_returns,
)


def test_cppi_drawdown_overlay_crash_stays_above_floor() -> None:
    idx = pd.date_range("2024-01-01", periods=100, freq="D")
    raw = pd.Series(-0.01, index=idx)

    result = cppi_drawdown_overlay(raw, max_dd_floor=0.25)

    raw_eq = (1.0 + raw).cumprod()
    raw_max_dd = float((raw_eq / raw_eq.cummax() - 1.0).min())
    assert raw_max_dd < -0.60
    assert result["metrics"]["max_dd"] >= -0.25 - 1e-9
    assert result["floor_breached"] is False
    exposure = result["exposure"]
    assert bool(((exposure >= 0.0) & (exposure <= 1.0)).all())


def test_cppi_drawdown_overlay_positive_series_and_validation() -> None:
    idx = pd.date_range("2024-01-01", periods=30, freq="D")
    result = cppi_drawdown_overlay(pd.Series(0.01, index=idx))

    assert result["avg_exposure"] == pytest.approx(1.0)
    assert result["min_exposure"] == pytest.approx(1.0)
    with pytest.raises(ValueError, match="max_dd_floor"):
        cppi_drawdown_overlay(pd.Series(0.01, index=idx), max_dd_floor=0.0)
    with pytest.raises(ValueError, match="max_dd_floor"):
        cppi_drawdown_overlay(pd.Series(0.01, index=idx), max_dd_floor=1.0)
    with pytest.raises(ValueError, match="multiplier"):
        cppi_drawdown_overlay(pd.Series(0.01, index=idx), multiplier=0.0)


def test_fitness_feedback_control_regime_shift_and_causality() -> None:
    idx = pd.date_range("2024-01-01", periods=360, freq="D")
    noise = 0.002 * np.sin(np.arange(360) * 2.1)
    drift = np.concatenate(
        [np.full(120, 0.002), np.full(120, -0.004), np.full(120, 0.002)]
    )
    raw = pd.Series(drift + noise, index=idx)

    result = fitness_feedback_control(raw, window=20, phi_off=-0.5, phi_on=0.25)
    raw_eq = (1.0 + raw).cumprod()
    raw_max_dd = float((raw_eq / raw_eq.cummax() - 1.0).min())

    assert result["switches"] >= 1
    assert result["pct_active"] < 1.0
    assert result["metrics"]["max_dd"] > raw_max_dd

    perturb_day = 150
    perturbed = raw.copy()
    perturbed.iloc[perturb_day] = 0.20
    perturbed_result = fitness_feedback_control(
        perturbed, window=20, phi_off=-0.5, phi_on=0.25
    )
    assert bool(perturbed_result["active_mask"].iloc[perturb_day]) == bool(
        result["active_mask"].iloc[perturb_day]
    )


def test_fitness_feedback_control_validation_and_quit_drawdown() -> None:
    idx = pd.date_range("2024-01-01", periods=30, freq="D")
    raw = pd.Series(0.001, index=idx)
    with pytest.raises(ValueError, match="phi_on"):
        fitness_feedback_control(raw, phi_off=0.25, phi_on=-0.5)
    with pytest.raises(ValueError, match="window"):
        fitness_feedback_control(raw, window=4)

    falling = pd.Series(
        np.concatenate([np.full(10, -0.01), np.full(20, 0.001)]), index=idx
    )
    result = fitness_feedback_control(falling, window=5, quit_dd=-0.086)
    assert result["switches"] >= 1
    assert result["pct_active"] < 1.0
    assert bool((~result["active_mask"]).any())


def test_cole_correlation_audit_identical_and_non_overlapping() -> None:
    idx = pd.date_range("2024-01-01", periods=20, freq="D")
    a = pd.Series(0.01 + 0.001 * np.sin(np.arange(20)), index=idx)
    identical = cole_correlation_audit(pd.DataFrame({"a": a, "b": a.copy()}))

    assert identical[0]["overlap_pct"] == pytest.approx(1.0)
    assert identical[0]["directional_align_pct"] == pytest.approx(1.0)
    assert identical[0]["pnl_corr"] == pytest.approx(1.0)
    assert identical[0]["verdict"] == "REDUNDANT"

    even_active = np.zeros(20)
    odd_active = np.zeros(20)
    even_active[::2] = 0.01
    odd_active[1::2] = 0.01
    diversified = cole_correlation_audit(
        pd.DataFrame({"even": even_active, "odd": odd_active}, index=idx)
    )
    assert diversified[0]["overlap_pct"] == 0.0
    assert diversified[0]["directional_align_pct"] == 0.0
    assert diversified[0]["verdict"] == "DIVERSIFIED"


def test_rebalanced_portfolio_returns_kycek_compounding() -> None:
    idx = pd.date_range("2024-01-01", periods=2, freq="D")
    returns_df = pd.DataFrame({"a": [1.0, -0.5], "b": [-0.5, 1.0]}, index=idx)
    weights = {"a": 0.5, "b": 0.5}

    daily = rebalanced_portfolio_returns(returns_df, weights, rebalance_freq="daily")
    none = rebalanced_portfolio_returns(returns_df, weights, rebalance_freq="none")
    direct = pd.Series(
        returns_df.to_numpy(dtype=float) @ np.array([0.5, 0.5]),
        index=idx,
        name="portfolio",
    )

    pd.testing.assert_series_equal(daily, direct, check_exact=False, rtol=1e-12)
    assert float((1.0 + daily).prod() - 1.0) == pytest.approx(0.5625)
    assert float((1.0 + none).prod() - 1.0) == pytest.approx(0.0)
    assert float((1.0 + daily).prod()) > float((1.0 + none).prod())

    with pytest.raises(ValueError, match="rebalance_freq"):
        rebalanced_portfolio_returns(
            returns_df,
            weights,
            rebalance_freq="yearly",  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError, match="positive"):
        rebalanced_portfolio_returns(returns_df, {"a": 0.0, "b": 0.0})


def test_evaluate_portfolio_json_safety_and_backward_compatibility() -> None:
    idx = pd.date_range("2024-01-01", periods=80, freq="D")
    x = np.sin(np.arange(80) * 0.31) * 0.01 + 0.001
    y = np.cos(np.arange(80) * 0.17) * 0.008 + 0.0005
    equity_a = pd.Series(100_000.0 * (1.0 + x).cumprod(), index=idx)
    equity_b = pd.Series(100_000.0 * (1.0 + y).cumprod(), index=idx)

    baseline = evaluate_portfolio({"a": equity_a, "b": equity_b})
    upgraded = evaluate_portfolio(
        {"a": equity_a, "b": equity_b},
        rebalance_freq="monthly",
        cppi_max_dd=0.20,
    )

    assert baseline["rebalance_freq"] == "daily"
    assert "cole_audit" in baseline
    assert "cppi" not in baseline
    assert upgraded["rebalance_freq"] == "monthly"
    assert "cole_audit" in upgraded
    assert upgraded["cppi"]["max_dd_floor"] == pytest.approx(0.20)
    json.dumps(upgraded, allow_nan=False)
    assert all(math.isfinite(float(v)) for v in upgraded["portfolio"].values())
