"""Tests for the Deribit DVOL fetcher and load_vol_index()."""

import importlib.util
import math
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pytest

from trader.backtest import service
from trader.core.clock import FrozenClock


def _load_fetch_mod(monkeypatch: pytest.MonkeyPatch):
    spec = importlib.util.spec_from_file_location(
        "fetch_backtest_data",
        Path(__file__).resolve().parents[2] / "scripts/fetch_backtest_data.py",
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod.time, "sleep", lambda *_a, **_k: None)
    return mod


def _ms(day: str) -> int:
    return int(datetime.fromisoformat(day).replace(tzinfo=UTC).timestamp() * 1000)


def test_fetch_dvol_percent_to_decimal_and_open_day_excluded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """DVOL percent rows convert to decimals; the still-open day is dropped."""
    mod = _load_fetch_mod(monkeypatch)
    urls: list[str] = []

    def fake_get(url: str):
        urls.append(url)
        return {
            "result": {
                "data": [
                    [_ms("2021-03-24"), 65.0, 68.0, 62.0, 64.5],
                    [_ms("2021-03-25"), 50.0, 55.0, 45.0, 52.0],
                ]
            }
        }

    monkeypatch.setattr(mod, "_get", fake_get)
    frozen = datetime(2021, 3, 25, 12, 0, tzinfo=UTC)
    rows = mod.fetch_dvol("BTC", clock=FrozenClock(frozen))
    assert rows == {"2021-03-24": (0.65, 0.68, 0.62, 0.645)}
    assert urls[0].startswith(
        "https://www.deribit.com/api/v2/public/get_volatility_index_data?currency=BTC"
    )


def test_fetch_dvol_paginates_until_today(monkeypatch: pytest.MonkeyPatch) -> None:
    """Chunks advance from VOL_START and stop once next_start >= today_ms."""
    mod = _load_fetch_mod(monkeypatch)
    calls: list[tuple[int, int]] = []

    def fake_get(url: str):
        start = int(url.split("start_timestamp=")[1].split("&")[0])
        end = int(url.split("end_timestamp=")[1].split("&")[0])
        calls.append((start, end))
        if start == int(mod.VOL_START.timestamp() * 1000):
            last = start + mod.VOL_CHUNK_MS - 86_400_000
            return {
                "result": {
                    "data": [
                        [start, 50.0, 50.0, 50.0, 50.0],
                        [last, 60.0, 60.0, 60.0, 60.0],
                    ]
                }
            }
        return {"result": {"data": [[start, 70.0, 70.0, 70.0, 70.0]]}}

    monkeypatch.setattr(mod, "_get", fake_get)
    frozen = datetime.fromtimestamp(
        (int(mod.VOL_START.timestamp() * 1000) + mod.VOL_CHUNK_MS + 86_400_000) / 1000,
        tz=UTC,
    )
    rows = mod.fetch_dvol("BTC", clock=FrozenClock(frozen))
    assert len(calls) == 2
    assert calls[1][0] == calls[0][0] + mod.VOL_CHUNK_MS
    assert len(rows) == 3


def test_load_vol_index_missing_returns_none(tmp_path: Path) -> None:
    assert service.load_vol_index(tmp_path / "missing.csv") is None


def test_bundled_vol_index_csv_loads() -> None:
    d = service.load_vol_index()
    assert d is not None
    assert d.index[0] <= pd.Timestamp("2021-03-24") + pd.Timedelta(days=7)
    assert d.index.is_monotonic_increasing
    assert d.index[-1] >= pd.Timestamp("2026-11-01")
    for col in d.columns:
        vals = d[col].dropna()
        assert vals.apply(math.isfinite).all()
        assert ((vals > 0.10) & (vals < 3.00)).all()
    assert service.data_availability()["vol_index"]["status"] == "ok"
