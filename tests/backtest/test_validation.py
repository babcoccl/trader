"""P4.0c: sweep Romano-Wolf / White's RC, parameter plateau, unanchored WFA."""

import math

import numpy as np
import pandas as pd
import pytest

from trader.api.schemas import BacktestParams
from trader.backtest import validation


def _synthetic_matrix(
    n_obs: int = 500, n_noise: int = 9, drift: float = 0.003, seed: int = 7
) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    noise = rng.normal(0.0, 0.01, size=(n_obs, n_noise))
    signal = rng.normal(drift, 0.01, size=(n_obs, 1))
    data = np.concatenate([noise, signal], axis=1)
    cols = [f"noise_{i}" for i in range(n_noise)] + ["signal"]
    return pd.DataFrame(data, columns=cols)


def test_reality_check_detects_signal() -> None:
    df = _synthetic_matrix()
    out = validation.reality_check_romano_wolf(df, n_boot=500, block_size=10, seed=42)
    assert out["white_rc_p"] <= 0.05
    rw = out["romano_wolf_p"]
    assert rw["signal"] <= 0.05
    noise_ps = [rw[c] for c in rw if c.startswith("noise_")]
    assert all(p > 0.10 for p in noise_ps)
    assert out["n_strategies"] == 10
    assert out["n_obs"] == 500


def test_reality_check_all_noise_not_significant() -> None:
    rng = np.random.default_rng(3)
    df = pd.DataFrame(
        rng.normal(0.0, 0.01, size=(500, 10)),
        columns=[f"n{i}" for i in range(10)],
    )
    out = validation.reality_check_romano_wolf(df, n_boot=500, block_size=10, seed=42)
    assert out["white_rc_p"] > 0.10


def test_reality_check_deterministic() -> None:
    df = _synthetic_matrix()
    a = validation.reality_check_romano_wolf(df, n_boot=200, seed=42)
    b = validation.reality_check_romano_wolf(df, n_boot=200, seed=42)
    assert a == b


def test_reality_check_small_sample_fallback() -> None:
    df = pd.DataFrame({"a": [0.01, -0.01, 0.02], "b": [0.0, 0.01, -0.02]})
    out = validation.reality_check_romano_wolf(df)
    assert out["white_rc_p"] == 1.0
    assert out["romano_wolf_p"] == {"a": 1.0, "b": 1.0}


def _params(**kw) -> BacktestParams:
    kw.setdefault("asset_universe", ["BTC-USD", "ETH-USD"])
    kw.setdefault("start_date", "2021-01-01")
    kw.setdefault("end_date", "2024-12-31")
    kw.setdefault("strategy_sleeve", "regime_composite")
    kw.setdefault("include_series", False)
    return BacktestParams(**kw)


def test_plateau_grid_cap() -> None:
    grid = {"p1": list(range(5)), "p2": list(range(5)), "p3": list(range(5))}
    with pytest.raises(ValueError, match="combinations"):
        validation.plateau_stability(_params(), grid)


def test_plateau_stability_small_grid() -> None:
    out = validation.plateau_stability(
        _params(), {"rebalance_band": [0.15, 0.20, 0.25]}
    )
    assert out["n_combos"] == 3
    assert math.isfinite(out["base_sharpe"])
    assert math.isfinite(out["median_sharpe"])
    assert math.isfinite(out["min_sharpe"])
    assert 0.0 <= out["pct_profitable"] <= 1.0
    assert math.isfinite(out["sharpe_retention"])
    assert out["verdict"] in ("PASS", "FAIL")
    assert len(out["rows"]) == 3
    for row in out["rows"]:
        assert "rebalance_band" in row["params"]
        assert math.isfinite(row["sharpe"])
        assert math.isfinite(row["cagr"])


def test_unanchored_wfa_regime_composite() -> None:
    out = validation.unanchored_wfa(
        _params(start_date="2018-04-01", end_date="2026-11-19")
    )
    assert out["n_windows"] >= 5
    assert math.isfinite(out["wfe"])
    assert math.isfinite(out["stitched_oos_cagr"])
    assert math.isfinite(out["stitched_oos_max_dd"])
    assert 0.0 <= out["pct_positive_oos"] <= 1.0
    assert len(out["windows"]) == out["n_windows"]
    for w in out["windows"]:
        assert math.isfinite(w["is_cagr"])
        assert math.isfinite(w["oos_cagr"])


def test_unanchored_wfa_weekday_only_calendar_annualization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Weekday-only curve compounding at 10% per calendar year must yield a
    stitched OOS CAGR near 10%, not the ~14% that bar-count (365/260)
    annualization would report."""
    from types import SimpleNamespace

    n_bars = 200  # business days (~280 calendar days)
    idx = pd.date_range("2021-01-04", periods=n_bars, freq="B")
    rate = 0.10
    elapsed = (idx - idx[0]).days / 365.0
    equity = pd.Series((1.0 + rate) ** elapsed, index=idx)

    points = [
        SimpleNamespace(timestamp=ts.isoformat(), equity=float(eq))
        for ts, eq in zip(idx, equity, strict=True)
    ]
    fake_result = SimpleNamespace(timeseries_data=points)
    monkeypatch.setattr(
        validation.service, "execute_backtest", lambda params: fake_result
    )

    out = validation.unanchored_wfa(_params(), is_days=100, oos_days=40, step_days=40)
    assert out["n_windows"] >= 2
    assert out["stitched_oos_cagr"] == pytest.approx(0.10, abs=0.015)


def _fake_points_result(monkeypatch: pytest.MonkeyPatch, equity: pd.Series) -> None:
    from types import SimpleNamespace

    points = [
        SimpleNamespace(timestamp=ts.isoformat(), equity=float(eq))
        for ts, eq in zip(equity.index, equity, strict=True)
    ]
    fake = SimpleNamespace(timeseries_data=points)
    monkeypatch.setattr(validation.service, "execute_backtest", lambda params: fake)


def test_unanchored_wfa_no_timeseries_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    monkeypatch.setattr(
        validation.service,
        "execute_backtest",
        lambda params: SimpleNamespace(timeseries_data=None),
    )
    with pytest.raises(ValueError, match="no timeseries"):
        validation.unanchored_wfa(_params())


def test_unanchored_wfa_too_short_no_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    idx = pd.date_range("2021-01-01", periods=30, freq="D")
    _fake_points_result(monkeypatch, pd.Series(1.0, index=idx))
    out = validation.unanchored_wfa(_params(), is_days=100, oos_days=50, step_days=50)
    assert out["n_windows"] == 0
    assert out["wfe"] == 0.0
    assert out["windows"] == []
    assert out["stitched_oos_cagr"] == 0.0


def test_unanchored_wfa_nonpositive_equity_cagr_edges(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Window starting at zero equity yields a 0.0 CAGR; a segment that
    ends non-positive after a positive start yields -1.0."""
    idx = pd.date_range("2021-01-01", periods=40, freq="D")
    eq = pd.Series(1.0, index=idx)
    eq.iloc[0] = 0.0  # first IS window starts at zero
    eq.iloc[24] = -1.0  # OOS segment of the w=10 window ends negative
    _fake_points_result(monkeypatch, eq)
    out = validation.unanchored_wfa(_params(), is_days=10, oos_days=5, step_days=5)
    assert out["n_windows"] >= 3
    first = out["windows"][0]
    assert first["is_cagr"] == 0.0
    assert any(w["oos_cagr"] == -1.0 for w in out["windows"])


def test_unanchored_wfa_all_nan_equity_empty_stitch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Windows exist but every stitched OOS return is NaN: the stitched
    stats fall back to zero instead of crashing."""
    idx = pd.date_range("2021-01-01", periods=40, freq="D")
    eq = pd.Series(float("nan"), index=idx)
    _fake_points_result(monkeypatch, eq)
    out = validation.unanchored_wfa(_params(), is_days=10, oos_days=5, step_days=5)
    assert out["n_windows"] >= 1
    assert out["stitched_oos_cagr"] == 0.0
    assert out["stitched_oos_max_dd"] == 0.0
