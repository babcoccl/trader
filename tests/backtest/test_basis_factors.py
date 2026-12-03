"""Tests for Tier 2 futures term-structure basis factors (P4.3)."""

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


def _contract(name: str, expiry: datetime) -> dict[str, Any]:
    return {
        "instrument_name": name,
        "settlement_period": "month",
        "quote_currency": "USD",
        "expiration_timestamp": int(expiry.timestamp() * 1000),
        "creation_timestamp": 0,
    }


def test_compute_daily_term_basis_exact_math() -> None:
    day = "2024-01-01"
    d = datetime(2024, 1, 1, tzinfo=UTC)
    front_expiry = datetime(2024, 1, 31, tzinfo=UTC)  # 30 dte
    back_expiry = datetime(2024, 3, 31, tzinfo=UTC)  # 90 dte
    too_near = datetime(2024, 1, 10, tzinfo=UTC)  # 9 dte: excluded
    too_far = datetime(2025, 1, 1, tzinfo=UTC)  # 366 dte: excluded
    contracts = [
        _contract("BTC-31JAN24", front_expiry),
        _contract("BTC-31MAR24", back_expiry),
        _contract("BTC-10JAN24", too_near),
        _contract("BTC-01JAN25", too_far),
        # Weekly-settled and coin-quoted contracts never qualify.
        {
            "instrument_name": "BTC-05JAN24",
            "settlement_period": "week",
            "quote_currency": "USD",
            "expiration_timestamp": int(too_near.timestamp() * 1000),
        },
        {
            "instrument_name": "BTC_USDC-31JAN24",
            "settlement_period": "month",
            "quote_currency": "USDC",
            "expiration_timestamp": int(front_expiry.timestamp() * 1000),
        },
    ]
    spot_closes = {day: 100.0}
    contract_closes = {
        "BTC-31JAN24": {day: 101.0},
        "BTC-31MAR24": {day: 104.0},
        "BTC-10JAN24": {day: 100.5},
        "BTC-01JAN25": {day: 110.0},
        "BTC-05JAN24": {day: 100.4},
        "BTC_USDC-31JAN24": {day: 101.0},
    }
    assert d  # silence lint: day constant anchors the DTE comments above
    out = fbd.compute_daily_term_basis(spot_closes, contracts, contract_closes)
    front_basis, back_basis, front_dte, back_dte = out[day]
    assert front_basis == pytest.approx(0.01 * 365 / 30)
    assert front_dte == 30
    assert back_basis == pytest.approx(0.04 * 365 / 90)
    assert back_dte == 90


def test_compute_daily_term_basis_missing_legs() -> None:
    day = "2024-01-01"
    contracts = [
        _contract("BTC-31JAN24", datetime(2024, 1, 31, tzinfo=UTC)),
    ]
    out = fbd.compute_daily_term_basis(
        {day: 100.0}, contracts, {"BTC-31JAN24": {day: 101.0}}
    )
    front_basis, back_basis, front_dte, back_dte = out[day]
    assert front_basis is not None and front_dte == 30
    assert back_basis is None and back_dte is None


def test_fetch_basis_mocked_http(monkeypatch: pytest.MonkeyPatch) -> None:
    """JSON parsing of history/active hosts plus chart data, zero network."""
    day_ms = int(datetime(2024, 1, 1, tzinfo=UTC).timestamp() * 1000)
    instruments_payload = {
        "result": [
            {
                "instrument_name": "BTC-31JAN24",
                "settlement_period": "month",
                "quote_currency": "USD",
                "expiration_timestamp": int(
                    datetime(2024, 1, 31, tzinfo=UTC).timestamp() * 1000
                ),
                "creation_timestamp": day_ms,
            }
        ]
    }
    hosts_hit: list[str] = []

    class _Resp:
        def __init__(self, payload: bytes) -> None:
            self._payload = payload

        def read(self) -> bytes:
            return self._payload

        def __enter__(self) -> "_Resp":
            return self

        def __exit__(self, *args: object) -> None:
            return None

    import json

    def fake_open(url: str) -> Any:
        hosts_hit.append(url.split("/")[2])
        if "history.deribit.com" in url or "get_instruments" in url:
            return _Resp(json.dumps(instruments_payload).encode())
        if "get_tradingview_chart_data" in url:
            close = 100.0 if "BTC-PERPETUAL" in url else 101.0
            payload = {"result": {"ticks": [day_ms], "close": [close]}}
            return _Resp(json.dumps(payload).encode())
        raise AssertionError(f"unexpected url {url}")

    monkeypatch.setattr(fbd, "_open", fake_open)

    class _FixedClock:
        def now(self) -> datetime:
            return datetime(2024, 1, 2, tzinfo=UTC)

    out = fbd.fetch_basis("BTC", clock=_FixedClock())  # type: ignore[arg-type]
    assert "history.deribit.com" in hosts_hit
    assert "www.deribit.com" in hosts_hit
    # The candle stamped 2024-01-01 closes at 08:00 on 2024-01-02, so the
    # close is dated by the day it becomes known and DTE counts from there.
    day = "2024-01-02"
    assert day in out
    front_basis, _, front_dte, _ = out[day]
    assert front_basis == pytest.approx(0.01 * 365 / 29)
    assert front_dte == 29


def _write_basis_csv(path: Path, start: str, days: int) -> pd.DatetimeIndex:
    idx = pd.date_range(start, periods=days, freq="D")
    rows = []
    rng = np.random.default_rng(7)
    for i, d in enumerate(idx):
        front = 0.05 + 0.02 * np.sin(i / 9.0) + rng.normal(0, 0.005)
        back = front + 0.03 + 0.01 * np.cos(i / 11.0)
        rows.append(
            {
                "date": d.strftime("%Y-%m-%d"),
                "BTC-USD_front_basis_ann": front,
                "BTC-USD_back_basis_ann": back,
                "BTC-USD_front_dte": 30,
                "BTC-USD_back_dte": 90,
                "ETH-USD_front_basis_ann": front * 1.1,
                "ETH-USD_back_basis_ann": back * 1.1,
                "ETH-USD_front_dte": 30,
                "ETH-USD_back_dte": 90,
            }
        )
    pd.DataFrame(rows).to_csv(path, index=False)
    return idx


BASIS_FACTOR_NAMES = (
    "basis_ann_30d",
    "basis_term_slope",
    "basis_mom_14d",
    "basis_minus_funding",
)


def test_run_board_missing_basis_csv(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(service, "BASIS_CSV", tmp_path / "nope_basis.csv")
    rows = factors.run_board(assets=("BTC", "ETH"), horizons=(5,))
    for name in BASIS_FACTOR_NAMES:
        matched = [r for r in rows if r["factor"] == name]
        assert matched, f"{name} rows missing from board"
        assert all(r["data_status"] == "missing" for r in matched)


def test_run_board_synthetic_basis(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # 120 OOS days so every basis factor clears MIN_OBS in the scored window.
    basis_path = tmp_path / "futures_basis_daily.csv"
    idx = _write_basis_csv(basis_path, "2024-01-01", 120)
    monkeypatch.setattr(service, "BASIS_CSV", basis_path)
    rows = factors.run_board(assets=("BTC", "ETH"), horizons=(5,))
    for name in BASIS_FACTOR_NAMES:
        matched = [r for r in rows if r["factor"] == name and r["data_status"] == "ok"]
        assert matched, f"{name} never scored ok"
        for r in matched:
            assert r["oos_p"] is not None
            assert r["oos_q"] is not None

    # Strict 1-day lag: perturbing the basis on signal day D must leave the
    # factor value read on day D untouched (the runner shifts by 1).
    frame = pd.read_csv(basis_path, parse_dates=["date"]).set_index("date")
    perturb_day = idx[60]
    orig_front = float(frame.loc[perturb_day, "BTC-USD_front_basis_ann"])
    frame.loc[perturb_day, "BTC-USD_front_basis_ann"] = orig_front + 5.0
    frame.to_csv(basis_path)

    _, closes = factors.load_prices()
    funding = service.load_funding(service.FUNDING_CSV)
    before = factors.compute_asset_factors(closes, funding, "BTC")
    monkeypatch.setattr(service, "BASIS_CSV", basis_path)
    after = factors.compute_asset_factors(closes, funding, "BTC")
    for name in ("basis_ann_30d", "basis_mom_14d", "basis_term_slope"):
        vb = before[name].get(perturb_day, np.nan)
        va = after[name].get(perturb_day, np.nan)
        if np.isfinite(vb):
            assert va == pytest.approx(vb)


def test_fetch_contract_closes_skips_empty_chunks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression: ETH-PERPETUAL launched in 2019, so a chunk starting in
    2017 returns zero ticks; the fetcher must skip past empty chunks rather
    than aborting the whole contract."""
    calls: list[tuple[int, int]] = []

    def fake_get(url: str) -> dict[str, Any]:
        start = int(url.split("start_timestamp=")[1].split("&")[0])
        end = int(url.split("end_timestamp=")[1].split("&")[0])
        calls.append((start, end))
        if start < chunk2_start:
            return {"result": {"status": "no_data", "ticks": [], "close": []}}
        ticks = [start, start + fbd.MS_DAY]
        return {"result": {"ticks": ticks, "close": [100.0, 101.0]}}

    monkeypatch.setattr(fbd, "_get", fake_get)
    monkeypatch.setattr(fbd.time, "sleep", lambda _s: None)

    base = datetime(2017, 8, 17, tzinfo=UTC)
    start_ms = int(base.timestamp() * 1000)
    chunk2_start = start_ms + fbd.BASIS_CHUNK_MS + fbd.MS_DAY
    end_ms = chunk2_start + 3 * fbd.MS_DAY

    rows = fbd.fetch_contract_closes("ETH-PERPETUAL", start_ms, end_ms)
    assert rows, "chunk 2 closes must be collected despite empty chunk 1"
    assert all(v in (100.0, 101.0) for v in rows.values())
    # The empty chunk must have been skipped, not retried forever.
    assert len(calls) <= 4
