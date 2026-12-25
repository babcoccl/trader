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


def test_evaluate_clamps_to_shared_overlap() -> None:
    idx_a = pd.date_range("2024-01-01", periods=200, freq="D")
    idx_b = pd.date_range("2024-03-01", periods=200, freq="D")
    eq_a = pd.Series(np.linspace(1.0, 1.4, 200), index=idx_a)
    eq_b = pd.Series(np.linspace(1.0, 1.3, 200), index=idx_b)
    out = evaluate_portfolio({"a": eq_a, "b": eq_b})
    assert out["start"] == "2024-03-02"  # first day after pct_change dropna
    assert out["end"] == "2024-07-18"  # min end: sleeve a ends 2024-07-18
    assert out["n_days"] == 139  # 140 overlap days minus first pct_change


def test_evaluate_dedupes_intraday_timestamps() -> None:
    idx_daily = pd.date_range("2024-01-01", periods=100, freq="D")
    eq_daily = pd.Series(np.linspace(1.0, 1.3, 100), index=idx_daily)
    # Intraday sleeve: several bars per date, all sharing the same date.
    intra_times = []
    values = []
    equity = 1.0
    for day in idx_daily:
        for hour in (0, 8, 16):
            equity *= 1.0005
            intra_times.append(day + pd.Timedelta(hours=hour))
            values.append(equity)
    eq_intra = pd.Series(values, index=pd.DatetimeIndex(intra_times))
    out = evaluate_portfolio({"daily": eq_daily, "intra": eq_intra})
    assert out["n_days"] > 0


def test_weekday_only_series_not_misannualized() -> None:
    idx = pd.bdate_range("2023-01-02", periods=260)
    rets = pd.Series(np.full(260, 0.001), index=idx)
    eq = (1.0 + rets).cumprod()
    out = evaluate_portfolio({"weekday": eq})
    port = out["portfolio"]
    # 0.1% per weekday over ~260 weekdays is ~29.6% over one calendar year,
    # so CAGR should be near 29.6%, not the 44% a 365-period year implies.
    assert port["cagr"] == pytest.approx(1.001**260 - 1.0, rel=0.05)


def test_two_mark_cagr_not_minus_hundred() -> None:
    idx = pd.date_range("2024-01-01", periods=60, freq="D")
    # Sleeve a spans all 60 days; sleeve b only the last 2 -> 2 overlapping
    # equity marks, 1 compounding interval. CAGR must reflect 1 day of time,
    # not zero elapsed time.
    eq_a = pd.Series(np.linspace(1.0, 1.1, 60), index=idx)
    eq_b = pd.Series([1.0, 1.01], index=idx[-2:])
    out = evaluate_portfolio({"a": eq_a, "b": eq_b})
    assert out["portfolio"]["cagr"] > 0.0


def test_single_date_overlap_raises() -> None:
    idx_a = pd.date_range("2024-01-01", periods=50, freq="D")
    eq_a = pd.Series(np.linspace(1.0, 1.1, 50), index=idx_a)
    eq_b = pd.Series([1.0], index=[idx_a[-1]])
    with pytest.raises(ValueError, match="overlapping"):
        evaluate_portfolio({"a": eq_a, "b": eq_b})


def test_series_metrics_day_one_loss_counts_toward_max_dd() -> None:
    from trader.backtest.portfolio import _series_metrics

    idx = pd.date_range("2024-01-01", periods=3, freq="D")
    r_port = pd.Series([-0.10, 0.02, 0.02], index=idx)
    out = _series_metrics(r_port)
    assert out["max_dd"] == pytest.approx(-0.10, abs=1e-6)


def test_infer_periods_per_year_degenerate_inputs_use_daily_default() -> None:
    from trader.backtest.portfolio import PERIODS_PER_YEAR, _infer_periods_per_year

    assert _infer_periods_per_year(0, 10) == pytest.approx(PERIODS_PER_YEAR)
    assert _infer_periods_per_year(10, 0) == pytest.approx(PERIODS_PER_YEAR)


def test_rebalanced_portfolio_requires_weight_for_every_sleeve() -> None:
    from trader.backtest.portfolio import rebalanced_portfolio_returns

    idx = pd.date_range("2024-01-01", periods=2, freq="D")
    returns = pd.DataFrame({"a": [0.01, 0.01], "b": [0.0, 0.0]}, index=idx)
    with pytest.raises(ValueError, match="missing weights"):
        rebalanced_portfolio_returns(returns, {"a": 1.0})


def test_rebalanced_weekly_boundary_resets_to_target_weights() -> None:
    from trader.backtest.portfolio import rebalanced_portfolio_returns

    idx = pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-08"])
    returns = pd.DataFrame({"a": [0.1, 0.1, 0.1], "b": [0.0, 0.0, 0.0]}, index=idx)

    out = rebalanced_portfolio_returns(
        returns, {"a": 0.5, "b": 0.5}, rebalance_freq="weekly"
    )

    assert out.iloc[-1] == pytest.approx(0.05)


def test_evaluate_portfolio_requires_at_least_one_sleeve() -> None:
    with pytest.raises(ValueError, match="at least one sleeve"):
        evaluate_portfolio({})
