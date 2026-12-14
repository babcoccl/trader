"""Unit tests for ``src/trader/backtest/stats.py`` pure-math statistics."""

import math
from statistics import NormalDist

import numpy as np
import pytest

from trader.backtest.stats import (
    EULER_MASCHERONI,
    benjamini_hochberg_fdr,
    deflated_sharpe_ratio,
    monte_carlo_trades,
    return_moments,
    tail_risk_metrics,
    trade_concentration,
)

_STD_NORM = NormalDist(0.0, 1.0)


def _seeded_normal_series() -> np.ndarray:
    rng = np.random.default_rng(123)
    return rng.normal(loc=0.001, scale=0.01, size=1000) + 0.001


class TestDeflatedSharpeRatio:
    def test_monotonic_decreasing_in_n_trials(self) -> None:
        r = _seeded_normal_series()
        dsr1 = deflated_sharpe_ratio(r, n_trials=1)["dsr"]
        dsr10 = deflated_sharpe_ratio(r, n_trials=10)["dsr"]
        dsr60 = deflated_sharpe_ratio(r, n_trials=60)["dsr"]
        dsr500 = deflated_sharpe_ratio(r, n_trials=500)["dsr"]
        assert dsr1 > dsr10 > dsr60 > dsr500

    def test_zero_trials_raises(self) -> None:
        with pytest.raises(ValueError, match="n_trials must be >= 1"):
            deflated_sharpe_ratio([0.01, 0.02, 0.01, 0.02], n_trials=0)

    def test_constant_series_zero_dsr(self) -> None:
        r = np.full(100, 0.01)
        out = deflated_sharpe_ratio(r)
        assert out["dsr"] == 0.0
        assert out["sr_hat"] == 0.0

    def test_negative_skew_reduces_dsr(self) -> None:
        rng = np.random.default_rng(7)
        symmetric = rng.normal(loc=0.0015, scale=0.01, size=1000)
        mean = float(np.mean(symmetric))
        std = float(np.std(symmetric))
        # Right tail wins, one big left-tail crash: same mean/std-ish, negative skew
        skewed = symmetric.copy()
        skewed[:500] += 0.0003
        skewed[500:] -= 0.0003
        crash_idx = np.arange(0, 1000, 25)
        skewed[crash_idx] -= 0.02
        # Renormalize skewed to the same mean and std as symmetric
        skewed = (skewed - np.mean(skewed)) / np.std(skewed) * std + mean
        skew_new = return_moments(skewed)["skewness"]
        assert skew_new < return_moments(symmetric)["skewness"]
        assert abs(float(np.mean(skewed)) - mean) < 1e-9
        dsr_sym = deflated_sharpe_ratio(symmetric)["dsr"]
        dsr_skew = deflated_sharpe_ratio(skewed)["dsr"]
        assert dsr_skew < dsr_sym

    def test_sr_star_golden_formula(self) -> None:
        r = _seeded_normal_series()
        out = deflated_sharpe_ratio(r, n_trials=60)
        t = 1000
        sigma_sr = 1.0 / math.sqrt(t)
        expected = sigma_sr * (
            (1.0 - EULER_MASCHERONI) * _STD_NORM.inv_cdf(1.0 - 1.0 / 60)
            + EULER_MASCHERONI * _STD_NORM.inv_cdf(1.0 - 1.0 / (60 * math.e))
        )
        assert out["sr_star"] == pytest.approx(expected, abs=1e-9)

    def test_short_series_returns_zeros(self) -> None:
        out = deflated_sharpe_ratio([0.01, 0.02, 0.01])
        assert out["dsr"] == 0.0
        assert out["n_obs"] == 3.0


class TestMomentsAndTailRisk:
    def test_symmetric_series_small_skew(self) -> None:
        rng = np.random.default_rng(42)
        r = rng.normal(0.0, 0.01, size=5000)
        m = return_moments(r)
        assert abs(m["skewness"]) < 0.05

    def test_left_tail_outlier(self) -> None:
        rng = np.random.default_rng(42)
        r = rng.normal(0.0, 0.005, size=2000)
        r[100] = -0.30
        m = return_moments(r)
        assert m["skewness"] < 0.0
        assert m["excess_kurtosis"] > 0.0
        tr = tail_risk_metrics(r, periods_per_year=252)
        assert tr["cvar_99"] < 0.0

    def test_positive_only_sortino_zero(self) -> None:
        r = np.abs(np.random.default_rng(1).normal(0.01, 0.005, size=500)) + 0.001
        tr = tail_risk_metrics(r, periods_per_year=252)
        assert tr["sortino"] == 0.0
        assert math.isfinite(tr["cvar_99"])

    def test_too_few_observations(self) -> None:
        assert return_moments([0.01, 0.02])["n_obs"] == 2.0
        assert tail_risk_metrics([0.01], 252) == {"sortino": 0.0, "cvar_99": 0.0}


class TestTradeConcentration:
    def test_simple_positive(self) -> None:
        out = trade_concentration([50, 30, 10, 5, 5, 0])
        assert out["top5_pnl_share"] == pytest.approx(1.0)
        assert out["max_trade_pnl_share"] == pytest.approx(0.5)

    def test_net_negative_zero(self) -> None:
        out = trade_concentration([10, -50, -30])
        assert out["top5_pnl_share"] == 0.0
        assert out["max_trade_pnl_share"] == 0.0

    def test_winners_subsidizing_losers_unclamped(self) -> None:
        out = trade_concentration([100, 100, 100, 100, 100, -400])
        assert out["top5_pnl_share"] == pytest.approx(5.0)


class TestMonteCarloTrades:
    def test_deterministic_with_seed(self) -> None:
        rng = np.random.default_rng(5)
        trades = rng.normal(0.005, 0.02, size=200).tolist()
        a = monte_carlo_trades(trades, 250.0, seed=42)
        b = monte_carlo_trades(trades, 250.0, seed=42)
        assert a == b

    def test_insufficient_trades(self) -> None:
        out = monte_carlo_trades([0.01, 0.02, -0.01], 250.0)
        assert out["mc_sufficient"] is False
        assert out["mc_median_ret"] == 0.0

    def test_all_negative_ruin_prob_one(self) -> None:
        out = monte_carlo_trades([-0.10] * 20, 100.0, ruin_dd=-0.40)
        assert out["mc_sufficient"] is True
        assert out["mc_ruin_prob"] == 1.0

    def test_quit_dd_limit_formula(self) -> None:
        rng = np.random.default_rng(11)
        trades = rng.normal(0.004, 0.02, size=150).tolist()
        hist_dd = -0.20
        out = monte_carlo_trades(trades, 250.0, hist_max_dd=hist_dd)
        mc_dd95 = float(out["mc_dd95"])
        expected = -min(1.5 * abs(hist_dd), abs(mc_dd95))
        assert out["quit_dd_limit"] == pytest.approx(expected)
        assert float(out["quit_dd_limit"]) <= 0.0

    def test_quit_dd_limit_no_hist(self) -> None:
        rng = np.random.default_rng(11)
        trades = rng.normal(0.004, 0.02, size=150).tolist()
        out = monte_carlo_trades(trades, 250.0, hist_max_dd=0.0)
        assert out["quit_dd_limit"] == pytest.approx(float(out["mc_dd95"]))


class TestBenjaminiHochberg:
    def test_golden_vector(self) -> None:
        qs = benjamini_hochberg_fdr([0.001, 0.01, 0.04, 0.50, None])
        assert qs[0] == pytest.approx(0.004, abs=1e-6)
        assert qs[1] == pytest.approx(0.02, abs=1e-6)
        assert qs[2] == pytest.approx(0.04 * 4 / 3, abs=1e-6)
        assert qs[3] == pytest.approx(0.50, abs=1e-6)
        assert qs[4] is None

    def test_monotone_non_decreasing(self) -> None:
        qs = benjamini_hochberg_fdr([0.001, 0.01, 0.04, 0.50, None])
        valid = [q for q in qs if q is not None]
        assert all(b >= a - 1e-12 for a, b in zip(valid[:-1], valid[1:], strict=True))

    def test_none_positions_preserved(self) -> None:
        qs = benjamini_hochberg_fdr([None, 0.01, None, 0.02])
        assert qs[0] is None
        assert qs[2] is None
        assert qs[1] is not None
        assert qs[3] is not None

    def test_all_none(self) -> None:
        assert benjamini_hochberg_fdr([None, None]) == [None, None]


def test_tail_risk_clamps_nonfinite_extreme_values() -> None:
    with np.errstate(over="ignore"):
        overflowing = tail_risk_metrics([1e308] * 4, 252)
        upside = tail_risk_metrics([1e308, -1e-14], 252)

    assert overflowing["cvar_99"] == 0.0
    assert upside["sortino"] == 0.0
