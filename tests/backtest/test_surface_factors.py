"""Tests for Tier 1 volatility/surface/macro Factor Board factors (P4.1)."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from trader.backtest import factors, service
from trader.backtest.surface_factors import (
    daily_bipower_jump_ratio,
    daily_range_vol_spike,
    ibit_surface_metrics,
    macro_event_flag,
)


def _hourly_bars(returns: np.ndarray, start: str = "2024-01-01") -> pd.DataFrame:
    """Hourly close series whose consecutive log returns match ``returns``."""
    idx = pd.date_range(start, periods=len(returns) + 1, freq="h", tz="UTC")
    closes = 100.0 * np.exp(np.concatenate([[0.0], np.cumsum(returns)]))
    return pd.DataFrame({"close": closes}, index=idx)


def test_bipower_jump_ratio_smooth_is_near_zero() -> None:
    # Constant-step hourly returns: bipower variation matches realized
    # variance, so the jump share is exactly zero.
    bars = _hourly_bars(np.full(5 * 24, 0.001))
    jr = daily_bipower_jump_ratio(bars, window=3)
    assert float(jr.max()) < 0.05


def test_bipower_jump_ratio_detects_jump() -> None:
    returns = np.full(4 * 24, 0.001)
    for day in range(4):
        returns[day * 24 + 10] = 0.10  # single 10% jump hour per day
    bars = _hourly_bars(returns)
    jr = daily_bipower_jump_ratio(bars, window=3)
    assert float(jr.max()) > 0.50


def test_bipower_jump_ratio_omits_short_days() -> None:
    bars = _hourly_bars(np.full(5 * 24, 0.001))
    # Drop hours 5..23 of the 4th day, leaving only 5 bars that day.
    day4 = pd.Timestamp("2024-01-04", tz="UTC")
    drop_hours = [day4 + pd.Timedelta(hours=h) for h in range(5, 24)]
    bars = bars.drop(index=drop_hours)
    raw = daily_bipower_jump_ratio(bars, window=1)
    # 5 days of bars, but the 4th day has < 12 returns.
    assert len(raw) == 4


def test_bipower_jump_ratio_empty_after_return_filter() -> None:
    bars = pd.DataFrame(
        {"close": [100.0]},
        index=pd.date_range("2024-01-01", periods=1, freq="h", tz="UTC"),
    )

    assert daily_bipower_jump_ratio(bars, window=1).empty


def test_range_vol_spike_detects_spike_day() -> None:
    n_quiet = 25
    idx = pd.date_range("2024-01-01", periods=n_quiet + 1, freq="D")
    closes = pd.Series(np.full(n_quiet + 1, 100.0), index=idx)
    highs = pd.Series(np.full(n_quiet + 1, 100.5), index=idx)
    lows = pd.Series(np.full(n_quiet + 1, 99.5), index=idx)
    # Spike day: 3-dollar high-low range, close unchanged so no gap terms.
    highs.iloc[-1] = 101.5
    lows.iloc[-1] = 98.5
    rvs = daily_range_vol_spike(highs, lows, closes, window=20)
    # The rolling mean is inclusive of the spike day, so the denominator on
    # that day is (19 * 1 + 3) / 20 = 1.1 and the exact ratio is 3 / 1.1.
    assert rvs.iloc[-1] == pytest.approx(3.0 / 1.1)
    assert rvs.iloc[-1] == pytest.approx(3.0, rel=0.1)


def _chain_row(
    date: str,
    dte: int,
    side: str,
    delta: float,
    iv: float,
    bid: float = 1.0,
    ask: float = 1.1,
) -> dict[str, object]:
    d = pd.Timestamp(date)
    return {
        "date": d,
        "expiry": d + pd.Timedelta(days=dte),
        "side": side,
        "strike": 50.0,
        "bid": bid,
        "ask": ask,
        "delta": delta,
        "iv": iv,
        "spot": 50.0,
    }


def test_ibit_surface_metrics_exact() -> None:
    date = "2024-06-03"
    rows = [
        _chain_row(date, 7, "put", -0.25, 0.70),
        _chain_row(date, 7, "call", 0.25, 0.55),
        _chain_row(date, 7, "call", 0.50, 0.65),
        _chain_row(date, 7, "put", -0.50, 0.65),
        _chain_row(date, 30, "call", 0.50, 0.50),
        _chain_row(date, 30, "put", -0.50, 0.50),
        # Invalid quotes must be ignored.
        _chain_row(date, 7, "put", -0.25, 0.99, bid=0.0),
        _chain_row(date, 7, "call", 0.25, 6.5),
    ]
    chain = pd.DataFrame(rows)
    out = ibit_surface_metrics(chain)
    row = out.loc[pd.Timestamp(date)]
    assert row["ibit_rr25"] == pytest.approx(0.15)
    assert row["ibit_iv_slope"] == pytest.approx(0.15)


def test_ibit_surface_metrics_no_front_expiry_slope_is_nan() -> None:
    # Only a 19 DTE and a 30 DTE expiry: the 3..21 fallback may feed the
    # skew leg, but the slope needs a strict 5..14 front expiry.
    date = "2024-06-03"
    rows = [
        _chain_row(date, 19, "put", -0.25, 0.70),
        _chain_row(date, 19, "call", 0.25, 0.55),
        _chain_row(date, 19, "call", 0.50, 0.60),
        _chain_row(date, 30, "call", 0.50, 0.50),
    ]
    out = ibit_surface_metrics(pd.DataFrame(rows))
    row = out.loc[pd.Timestamp(date)]
    assert row["ibit_rr25"] == pytest.approx(0.15)
    assert np.isnan(row["ibit_iv_slope"])


def test_ibit_surface_metrics_without_near_atm_quotes_has_nan_slope() -> None:
    date = "2024-06-03"
    rows = [
        _chain_row(date, 7, "put", -0.25, 0.70),
        _chain_row(date, 7, "call", 0.25, 0.55),
        _chain_row(date, 30, "put", -0.25, 0.60),
        _chain_row(date, 30, "call", 0.25, 0.50),
    ]

    row = ibit_surface_metrics(pd.DataFrame(rows)).loc[pd.Timestamp(date)]

    assert np.isnan(row["ibit_iv_slope"])


def test_ibit_surface_metrics_without_any_skew_expiry_rr_is_nan() -> None:
    date = "2024-06-03"
    rows = [
        _chain_row(date, 30, "put", -0.25, 0.70),
        _chain_row(date, 30, "call", 0.25, 0.55),
    ]

    row = ibit_surface_metrics(pd.DataFrame(rows)).loc[pd.Timestamp(date)]

    assert np.isnan(row["ibit_rr25"])
    assert np.isnan(row["ibit_iv_slope"])


def test_ibit_surface_metrics_empty_chain_has_columns() -> None:
    chain = pd.DataFrame(
        {
            "date": pd.to_datetime([]),
            "expiry": pd.to_datetime([]),
            "side": [],
            "strike": [],
            "bid": [],
            "ask": [],
            "delta": [],
            "iv": [],
            "spot": [],
        }
    )
    out = ibit_surface_metrics(chain)
    assert list(out.columns) == ["ibit_rr25", "ibit_iv_slope"]
    assert len(out) == 0


def test_macro_event_flag_window() -> None:
    dates = pd.DatetimeIndex(pd.date_range("2024-06-09", periods=6, freq="D"))
    events = pd.DataFrame({"date": [pd.Timestamp("2024-06-12")], "event_type": ["CPI"]})
    flag = macro_event_flag(dates, events, pre_days=1, post_days=0)
    assert flag.loc[pd.Timestamp("2024-06-11")] == 1.0
    assert flag.loc[pd.Timestamp("2024-06-12")] == 1.0
    assert (
        float(
            flag.drop(
                index=[pd.Timestamp("2024-06-11"), pd.Timestamp("2024-06-12")]
            ).sum()
        )
        == 0.0
    )


def test_run_board_missing_sources(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(service, "IBIT_OPTIONS_CSV", tmp_path / "nope_options.csv")
    monkeypatch.setattr(service, "MACRO_EVENTS_CSV", tmp_path / "nope_events.csv")
    rows = factors.run_board(assets=("BTC", "ETH"), horizons=(5,))
    by_factor: dict[str, list[dict[str, object]]] = {}
    for r in rows:
        by_factor.setdefault(str(r["factor"]), []).append(r)
    for name in ("ibit_rr25", "ibit_iv_slope", "macro_event_window"):
        assert name in by_factor
        assert all(r["data_status"] == "missing" for r in by_factor[name])
    for name in ("bv_jump_ratio", "rvs_20d"):
        assert name in by_factor
        assert any(r["data_status"] == "ok" for r in by_factor[name])
        ok_rows = [r for r in by_factor[name] if r["data_status"] == "ok"]
        assert all(r["oos_p"] is not None for r in ok_rows)
        assert all(r["oos_q"] is not None for r in ok_rows)


def test_run_board_synthetic_surface(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # 60 trading days of synthetic two-expiry chain in the OOS window.
    rows = []
    for d in pd.date_range("2024-06-03", periods=60, freq="D"):
        date = d.strftime("%Y-%m-%d")
        rows.extend(
            [
                _chain_row(date, 7, "put", -0.25, 0.70),
                _chain_row(date, 7, "call", 0.25, 0.55),
                _chain_row(date, 7, "call", 0.50, 0.65),
                _chain_row(date, 30, "call", 0.50, 0.50),
                _chain_row(date, 30, "put", -0.50, 0.50),
            ]
        )
    chain_path = tmp_path / "ibit_options_eod.csv"
    pd.DataFrame(rows).to_csv(chain_path, index=False)
    events_path = tmp_path / "macro_events.csv"
    pd.DataFrame(
        {"date": ["2024-06-12", "2024-07-11"], "event_type": ["CPI", "CPI"]}
    ).to_csv(events_path, index=False)
    monkeypatch.setattr(service, "IBIT_OPTIONS_CSV", chain_path)
    monkeypatch.setattr(service, "MACRO_EVENTS_CSV", events_path)
    board = factors.run_board(assets=("BTC", "ETH"), horizons=(5,))
    for name in ("ibit_rr25", "ibit_iv_slope"):
        btc_rows = [r for r in board if r["factor"] == name and r["asset"] == "BTC"]
        eth_rows = [r for r in board if r["factor"] == name and r["asset"] == "ETH"]
        assert btc_rows and all(r["data_status"] == "ok" for r in btc_rows)
        assert eth_rows and all(r["data_status"] == "missing" for r in eth_rows)
    macro_rows = [r for r in board if r["factor"] == "macro_event_window"]
    assert macro_rows and any(r["data_status"] != "missing" for r in macro_rows)


def test_score_row_t_eff_nan_when_n_eff_too_small() -> None:
    """With n_eff <= 2.0 the overlap-adjusted t-stat is undefined: it must
    be NaN and must not emit a sqrt RuntimeWarning."""
    import math
    import warnings

    idx = pd.date_range("2024-01-01", periods=40, freq="D", tz="UTC")
    rng = np.random.default_rng(0)
    factor = pd.Series(rng.standard_normal(40), index=idx)
    fwd = pd.Series(rng.standard_normal(40), index=idx)
    mask = pd.Series(True, index=idx)
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        row = factors._score_row(factor, fwd, mask, horizon=30)
    # n / horizon = 40 / 30 < 2.0
    assert math.isnan(float(row["t_eff"]))
    assert math.isfinite(float(row["t_stat"]))


def test_compute_asset_factors_eth_never_loads_ibit_options(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The IBIT OPRA chain is BTC-only; parsing the 12 MB CSV for ETH is
    wasted work, so compute_asset_factors must not call load_ibit_options."""

    def _boom(_path: object) -> None:
        raise AssertionError("load_ibit_options called for non-BTC asset")

    monkeypatch.setattr(service, "load_ibit_options", _boom)
    _, closes = factors.load_prices()
    funding = service.load_funding(service.FUNDING_CSV)
    out = factors.compute_asset_factors(closes, funding, "ETH")
    assert out
    for name in ("ibit_rr25", "ibit_iv_slope"):
        assert name in out
        assert out[name].isna().all()
