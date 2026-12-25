"""Tests for Tier 3 on-chain, macro, and CUSUM factors (P4.5)."""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import fetch_backtest_data as fbd  # noqa: E402

from trader.backtest import factors, service  # noqa: E402
from trader.backtest.macro_factors import (  # noqa: E402
    cusum_vol_shift,
    dxy_chg,
    hash_ribbon_ratio,
    hyg_mom,
    macro_ffill,
    metcalfe_addr_chg,
    miner_rev_zscore,
    nvt_zscore,
    us10y_chg,
    vix_level_z,
)


def _series(values: list[float], start: str = "2024-01-01") -> pd.Series:
    return pd.Series(
        values, index=pd.date_range(start, periods=len(values), freq="D"), dtype=float
    )


def test_cusum_vol_shift_detects_variance_change() -> None:
    idx = pd.date_range("2024-01-01", periods=61, freq="D")
    rng = np.random.default_rng(0)
    base = rng.normal(0.0, 1.0, 61)
    base[0] = 0.0

    constant_ret = base * 0.01
    constant_close = pd.Series(100.0 * np.exp(np.cumsum(constant_ret)), index=idx)
    constant_stat = float(cusum_vol_shift(constant_close, window=60).iloc[-1])
    assert constant_stat < 1.5

    shifted_ret = base.copy()
    shifted_ret[:31] *= 0.01
    shifted_ret[31:] *= 0.03
    shifted_close = pd.Series(100.0 * np.exp(np.cumsum(shifted_ret)), index=idx)
    shifted_stat = float(cusum_vol_shift(shifted_close, window=60).iloc[-1])
    assert shifted_stat > 2.0
    assert np.isnan(cusum_vol_shift(shifted_close, window=60).iloc[-2])


def test_onchain_formula_exactness() -> None:
    active = _series([100.0, 110.0, 121.0, 133.1, 146.41])
    expected_active = (
        active.rolling(7, min_periods=1).mean().pct_change(2, fill_method=None)
    )
    pd.testing.assert_series_equal(
        metcalfe_addr_chg(active, window=2), expected_active, check_names=False
    )

    market_cap = _series([100.0 + i for i in range(35)])
    tx_vol = _series([10.0 + (i % 5) for i in range(35)])
    tx_sm = tx_vol.rolling(2, min_periods=1).mean()
    raw = np.log((market_cap / tx_sm.replace(0.0, np.nan)).where(lambda s: s > 0))
    expected_nvt = (raw - raw.rolling(30, min_periods=30).mean()) / raw.rolling(
        30, min_periods=30
    ).std().replace(0.0, np.nan)
    pd.testing.assert_series_equal(
        nvt_zscore(market_cap, tx_vol, smooth=2, lookback=30),
        expected_nvt,
        check_names=False,
    )

    hash_rate = _series([float(i) for i in range(1, 8)])
    expected_hash = (
        hash_rate.rolling(2, min_periods=2).mean()
        / hash_rate.rolling(3, min_periods=3).mean().replace(0.0, np.nan)
        - 1.0
    )
    pd.testing.assert_series_equal(
        hash_ribbon_ratio(hash_rate, short=2, long=3), expected_hash, check_names=False
    )

    revenue = _series([100.0 + (i % 7) for i in range(65)])
    ma = revenue.rolling(60, min_periods=60).mean()
    expected_miner = np.log((revenue / ma.replace(0.0, np.nan)).where(lambda s: s > 0))
    pd.testing.assert_series_equal(
        miner_rev_zscore(revenue, lookback=60), expected_miner, check_names=False
    )


def test_macro_formula_exactness() -> None:
    vix = _series([20.0 + (i % 6) for i in range(25)])
    expected_vix = (vix - vix.rolling(20, min_periods=20).mean()) / vix.rolling(
        20, min_periods=20
    ).std().replace(0.0, np.nan)
    pd.testing.assert_series_equal(
        vix_level_z(vix, lookback=20), expected_vix, check_names=False
    )

    rates = _series([2.0, 2.1, 2.25, 2.4, 2.35])
    pd.testing.assert_series_equal(
        us10y_chg(rates, window=2), rates - rates.shift(2), check_names=False
    )
    dxy = _series([100.0, 101.0, 102.0, 103.0, 104.0])
    pd.testing.assert_series_equal(
        dxy_chg(dxy, window=2), dxy.pct_change(2, fill_method=None), check_names=False
    )
    hyg = _series([80.0, 81.0, 82.0, 83.0, 84.0])
    pd.testing.assert_series_equal(
        hyg_mom(hyg, window=2), hyg.pct_change(2, fill_method=None), check_names=False
    )


def test_macro_ffill_weekend_and_gap_limit() -> None:
    source = pd.Series(
        [100.0, 101.0],
        index=pd.DatetimeIndex(["2024-01-05", "2024-01-16"]),
    )
    target = pd.date_range("2024-01-05", "2024-01-16", freq="D")
    out = macro_ffill(source, target, limit=3)
    assert out.loc["2024-01-06"] == pytest.approx(100.0)
    assert out.loc["2024-01-07"] == pytest.approx(100.0)
    assert out.loc["2024-01-08"] == pytest.approx(100.0)
    assert np.isnan(out.loc["2024-01-09"])
    assert np.isnan(out.loc["2024-01-15"])
    assert out.loc["2024-01-16"] == pytest.approx(101.0)


class _Resp:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = json.dumps(payload).encode()

    def read(self) -> bytes:
        return self._payload

    def __enter__(self) -> "_Resp":
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_fetch_blockchain_chart_mocked_http(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {
        "values": [
            {"x": 1704067200, "y": 10.0},
            {"x": 1704096000, "y": 11.0},
            {"x": 1704153600, "y": 12.0},
        ]
    }
    monkeypatch.setattr(fbd, "_open", lambda url: _Resp(payload))
    out = fbd.fetch_blockchain_chart("n-unique-addresses", sampled=False)
    assert out == {"2024-01-01": 11.0, "2024-01-02": 12.0}


def test_fetch_yahoo_close_mocked_http(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {
        "chart": {
            "result": [
                {
                    "timestamp": [1704067200, 1704153600, 1704240000, 1704096000],
                    "indicators": {
                        "quote": [{"close": [20.0, 21.0, 22.0, 21.5]}],
                    },
                }
            ],
            "error": None,
        }
    }
    urls: list[str] = []

    def fake_open(url: str) -> _Resp:
        urls.append(url)
        return _Resp(payload)

    monkeypatch.setattr(fbd, "_open", fake_open)
    out = fbd.fetch_yahoo_close("^VIX")
    assert "%5EVIX" in urls[0]
    assert out == {"2024-01-01": 21.5, "2024-01-02": 21.0, "2024-01-03": 22.0}

    payload["chart"]["result"][0]["indicators"]["quote"][0]["close"][3] = None
    out = fbd.fetch_yahoo_close("^VIX")
    assert out == {"2024-01-01": 20.0, "2024-01-02": 21.0, "2024-01-03": 22.0}


def test_market_cap_fixed_years_deterministic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    urls: list[str] = []

    def ts(year: int, month: int, day: int, hour: int = 0) -> int:
        return int(datetime(year, month, day, hour, tzinfo=UTC).timestamp())

    def fake_open(url: str) -> _Resp:
        urls.append(url)
        year = int(url.split("start=", 1)[1][:4]) if "start=" in url else 2024
        values = [
            {"x": ts(year, 1, 1), "y": 100.0 + year},
            {"x": ts(year, 1, 1, 12), "y": 101.0 + year},
            {"x": ts(year, 1, 2), "y": 102.0 + year},
        ]
        if year == 2024:
            values.extend(
                [
                    {"x": ts(2024, 6, 3), "y": 999.0},
                    {"x": ts(2024, 6, 4), "y": 1000.0},
                ]
            )
        return _Resp({"values": values})

    monkeypatch.setattr(fbd, "_open", fake_open)
    monkeypatch.setattr(fbd.time, "sleep", lambda seconds: None)

    class _FixedClock:
        def __init__(self, day: int) -> None:
            self._day = day

        def now(self) -> datetime:
            return datetime(2024, 6, self._day, tzinfo=UTC)

    first = fbd.fetch_market_cap_chart(clock=_FixedClock(3))  # type: ignore[arg-type]
    second = fbd.fetch_market_cap_chart(clock=_FixedClock(4))  # type: ignore[arg-type]
    expected_urls = [
        "https://api.blockchain.info/charts/market-cap"
        f"?start={year}-01-01&timespan=367days&format=json&sampled=true"
        for year in range(2017, 2025)
    ]
    assert urls[:8] == expected_urls
    assert urls[8:] == expected_urls
    assert "2024-06-03" not in first
    assert second["2024-06-03"] == pytest.approx(999.0)
    first_history = {d: v for d, v in first.items() if d < "2024-06-03"}
    second_history = {d: v for d, v in second.items() if d < "2024-06-03"}
    assert first_history == second_history

    urls.clear()
    fbd.fetch_blockchain_chart(
        "miners-revenue", fbd.BLOCKCHAIN_CHARTS["btc_miners_revenue_usd"][1]
    )
    assert "sampled=false" in urls[0]


EXTERNAL_FACTOR_NAMES = (
    "metcalfe_addr_chg",
    "nvt_zscore",
    "hash_ribbon_ratio",
    "miner_rev_zscore",
    "vix_level_z",
    "us10y_chg_20d",
    "dxy_chg_20d",
    "hyg_mom_20d",
)
ALL_MACRO_FACTOR_NAMES = (*EXTERNAL_FACTOR_NAMES, "cusum_vol_shift")


def test_run_board_missing_macro_onchain_csv(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(service, "MACRO_ONCHAIN_CSV", tmp_path / "absent.csv")
    rows = factors.run_board(assets=("BTC", "ETH"), horizons=(10,))
    for name in EXTERNAL_FACTOR_NAMES:
        matched = [r for r in rows if r["factor"] == name]
        assert matched, f"{name} rows missing from board"
        assert all(r["data_status"] == "missing" for r in matched)
    cusum_rows = [r for r in rows if r["factor"] == "cusum_vol_shift"]
    assert cusum_rows
    assert all(r["data_status"] == "ok" for r in cusum_rows)


def _write_macro_csv(path: Path) -> pd.DatetimeIndex:
    idx = pd.date_range("2022-01-01", periods=250, freq="D")
    rows = []
    for i, day in enumerate(idx):
        rows.append(
            {
                "date": day.strftime("%Y-%m-%d"),
                "btc_active_addresses": 700_000.0 + i * 100.0 + (i % 9) * 20.0,
                "btc_tx_vol_usd": 2_000_000_000.0 + i * 1_000_000.0,
                "btc_market_cap_usd": 500_000_000_000.0 + i * 200_000_000.0,
                "btc_hash_rate": 200.0 + i * 0.1 + (i % 7) * 0.02,
                "btc_miners_revenue_usd": 30_000_000.0 + i * 20_000.0,
                "vix_close": 18.0 + np.sin(i / 8.0) * 4.0,
                "us10y_close": 2.0 + i / 500.0,
                "dxy_close": 95.0 + np.cos(i / 10.0) * 2.0,
                "hyg_close": 80.0 + np.sin(i / 12.0) * 1.5,
            }
        )
    pd.DataFrame(rows).to_csv(path, index=False)
    return idx


def test_run_board_synthetic_macro_onchain(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    macro_path = tmp_path / "macro_onchain_daily.csv"
    idx = _write_macro_csv(macro_path)
    monkeypatch.setattr(service, "MACRO_ONCHAIN_CSV", macro_path)
    rows = factors.run_board(assets=("BTC", "ETH"), horizons=(10,))
    for name in ALL_MACRO_FACTOR_NAMES:
        matched = [
            r
            for r in rows
            if r["factor"] == name
            and r["data_status"] == "ok"
            and r["oos_p"] is not None
        ]
        assert matched, f"{name} never scored valid OOS rows"
        assert any(r["oos_q"] is not None for r in matched)

    frame = pd.read_csv(macro_path, parse_dates=["date"]).set_index("date")
    perturb_day = idx[100]
    frame.loc[perturb_day, "btc_active_addresses"] *= 10.0
    frame.loc[perturb_day, "vix_close"] *= 3.0
    frame.to_csv(macro_path)

    _, closes = factors.load_prices()
    funding = service.load_funding(service.FUNDING_CSV)
    before_path = tmp_path / "macro_before.csv"
    original = pd.DataFrame(
        [
            {
                "date": day.strftime("%Y-%m-%d"),
                "btc_active_addresses": 700_000.0 + i * 100.0 + (i % 9) * 20.0,
                "btc_tx_vol_usd": 2_000_000_000.0 + i * 1_000_000.0,
                "btc_market_cap_usd": 500_000_000_000.0 + i * 200_000_000.0,
                "btc_hash_rate": 200.0 + i * 0.1 + (i % 7) * 0.02,
                "btc_miners_revenue_usd": 30_000_000.0 + i * 20_000.0,
                "vix_close": 18.0 + np.sin(i / 8.0) * 4.0,
                "us10y_close": 2.0 + i / 500.0,
                "dxy_close": 95.0 + np.cos(i / 10.0) * 2.0,
                "hyg_close": 80.0 + np.sin(i / 12.0) * 1.5,
            }
            for i, day in enumerate(idx)
        ]
    )
    original.to_csv(before_path, index=False)
    monkeypatch.setattr(service, "MACRO_ONCHAIN_CSV", before_path)
    before = factors.compute_asset_factors(closes, funding, "BTC")
    monkeypatch.setattr(service, "MACRO_ONCHAIN_CSV", macro_path)
    after = factors.compute_asset_factors(closes, funding, "BTC")
    for name in EXTERNAL_FACTOR_NAMES:
        old = before[name].get(perturb_day, np.nan)
        new = after[name].get(perturb_day, np.nan)
        if np.isfinite(old):
            assert new == pytest.approx(old)


def test_cusum_vol_shift_zero_variance_window_stays_flat() -> None:
    idx = pd.date_range("2024-01-01", periods=10, freq="D")
    close = pd.Series(100.0, index=idx)

    out = cusum_vol_shift(close, window=5)

    assert out.isna().all()
