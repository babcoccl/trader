"""P2.12a: Multi-asset 1h intraday fetcher & service merge tests."""

from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pytest

from trader.api.schemas import BacktestParams
from trader.backtest import service
from trader.core.clock import FrozenClock


def test_write_intraday_alts_mocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys

    scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import fetch_backtest_data as fbd

    out_path = tmp_path / "cfm_alt_intraday_1h.csv"
    monkeypatch.setattr(fbd, "ALT_INTRADAY_OUT", out_path)
    monkeypatch.setattr(fbd, "INTRADAY_START", datetime(2024, 1, 1, tzinfo=UTC))

    # Clock at 02:30 UTC: 00:00 and 01:00 bars are closed; 02:00 is still open.
    clock = FrozenClock(datetime(2024, 1, 1, 2, 30, tzinfo=UTC))
    t0 = int(datetime(2024, 1, 1, 0, 0, tzinfo=UTC).timestamp() * 1000)
    t1 = t0 + 3_600_000
    t2 = t1 + 3_600_000

    def fake_get(url: str) -> list[list[object]]:
        px = 100.0 if "SOLUSDT" in url else 0.60
        return [
            [t0, px, px + 1.0, px - 1.0, px + 0.5],
            [t1, px + 0.5, px + 1.5, px - 0.5, px + 1.0],
            [t2, px + 1.0, px + 2.0, px, px + 1.5],  # still open
        ]

    monkeypatch.setattr(fbd, "_get", fake_get)
    fbd.write_intraday_alts(clock=clock)

    assert out_path.exists()
    df = pd.read_csv(out_path)
    assert list(df["timestamp"]) == ["2024-01-01 00:00:00", "2024-01-01 01:00:00"]
    for sym in ("SOL-USD", "XRP-USD"):
        for field in ("open", "high", "low", "close"):
            col = f"{sym}_{field}"
            assert col in df.columns
            assert df[col].notna().all()


def test_load_intraday_merges_alts_and_isolates_custom_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ts = ["2024-01-01 00:00:00", "2024-01-01 01:00:00"]
    main_csv = tmp_path / "btc_eth_intraday_1h.csv"
    alt_csv = tmp_path / "cfm_alt_intraday_1h.csv"
    custom_csv = tmp_path / "custom_intraday_1h.csv"

    pd.DataFrame(
        {
            "timestamp": ts,
            "BTC-USD_open": [42000.0, 42100.0],
            "BTC-USD_high": [42200.0, 42300.0],
            "BTC-USD_low": [41900.0, 42000.0],
            "BTC-USD_close": [42100.0, 42200.0],
            "ETH-USD_open": [2200.0, 2210.0],
            "ETH-USD_high": [2220.0, 2230.0],
            "ETH-USD_low": [2190.0, 2200.0],
            "ETH-USD_close": [2210.0, 2220.0],
        }
    ).to_csv(main_csv, index=False)

    pd.DataFrame(
        {
            "timestamp": ts,
            "SOL-USD_open": [100.0, 101.0],
            "SOL-USD_high": [102.0, 103.0],
            "SOL-USD_low": [99.0, 100.0],
            "SOL-USD_close": [101.0, 102.0],
            "XRP-USD_open": [0.60, 0.61],
            "XRP-USD_high": [0.62, 0.63],
            "XRP-USD_low": [0.59, 0.60],
            "XRP-USD_close": [0.61, 0.62],
        }
    ).to_csv(alt_csv, index=False)

    pd.DataFrame(
        {
            "timestamp": ts,
            "DOGE-USD_open": [0.09, 0.091],
            "DOGE-USD_high": [0.092, 0.093],
            "DOGE-USD_low": [0.089, 0.090],
            "DOGE-USD_close": [0.091, 0.092],
        }
    ).to_csv(custom_csv, index=False)

    monkeypatch.setattr(service, "INTRADAY_CSV", main_csv)
    monkeypatch.setattr(service, "ALT_INTRADAY_CSV", alt_csv)

    merged = service.load_intraday(service.INTRADAY_CSV)
    assert merged is not None
    assert set(merged.keys()) == {"BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD"}

    isolated = service.load_intraday(custom_csv)
    assert isolated is not None
    assert set(isolated.keys()) == {"DOGE-USD"}


def test_load_intraday_falls_back_to_alts_only_for_default_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing_main = tmp_path / "btc_eth_intraday_1h.csv"
    alt_csv = tmp_path / "cfm_alt_intraday_1h.csv"
    pd.DataFrame(
        {
            "timestamp": ["2024-01-01 00:00:00"],
            "SOL-USD_open": [100.0],
            "SOL-USD_high": [101.0],
            "SOL-USD_low": [99.0],
            "SOL-USD_close": [100.5],
        }
    ).to_csv(alt_csv, index=False)
    monkeypatch.setattr(service, "INTRADAY_CSV", missing_main)
    monkeypatch.setattr(service, "ALT_INTRADAY_CSV", alt_csv)

    fallback = service.load_intraday(service.INTRADAY_CSV)
    assert fallback is not None
    assert set(fallback.keys()) == {"SOL-USD"}

    assert service.load_intraday(tmp_path / "other_missing.csv") is None


def test_execute_backtest_sol_usd_not_missing() -> None:
    intraday = service.load_intraday()
    if intraday is None or "SOL-USD" not in intraday or service.load_funding() is None:
        pytest.skip("intraday alts or funding CSVs absent")
    result = service.execute_backtest(
        BacktestParams(
            strategy_sleeve="intraday_vol_breakout_perp",
            asset_universe=["SOL-USD"],
            start_date="2020-08-11",
            end_date="2026-11-28",
            fee_tier="adv2_fut",
            execution_mode="taker",
            include_series=False,
        )
    )
    c = result.compact_summary
    assert c is not None
    assert c["data_status"] == "ok"
