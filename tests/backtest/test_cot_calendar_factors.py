import sys
import urllib.parse
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import fetch_backtest_data as fbd  # noqa: E402

from trader.backtest import factors, service  # noqa: E402
from trader.backtest.cot_calendar_factors import (  # noqa: E402
    cot_rolling_index,
    tom_window_flag,
)


def test_cot_rolling_index_monotone_midpoint_and_constant() -> None:
    weekly = pd.Series([10.0 * i for i in range(31)])
    indexed = cot_rolling_index(weekly)
    assert indexed.iloc[25] == pytest.approx(100.0)
    assert indexed.iloc[-1] == pytest.approx(100.0)

    midpoint = pd.Series([0.0, *([250.0] * 24), 125.0])
    midpoint_indexed = cot_rolling_index(midpoint)
    assert midpoint_indexed.iloc[-1] == pytest.approx(50.0)

    constant = pd.Series([7.0] * 26)
    constant_indexed = cot_rolling_index(constant)
    assert pd.isna(constant_indexed.iloc[-1])


def test_cot_release_is_point_in_time_inside_compute_asset_factors(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    report_dates = pd.date_range(end="2024-06-04", periods=27, freq="7D")
    nets = np.full(len(report_dates), 10.0)
    nets[-1] = 100.0
    cot = pd.DataFrame(
        {
            "report_date": report_dates,
            "release_date": report_dates + pd.Timedelta(days=3),
            "BTC_asset_mgr_net": nets,
        }
    )
    monkeypatch.setattr(service, "load_cme_cot", lambda path: cot)
    monkeypatch.setattr(service, "load_intraday", lambda path: None)
    monkeypatch.setattr(service, "FIXTURE", tmp_path / "missing_fixture.csv")
    closes = pd.DataFrame(
        {"BTC-USD": np.linspace(100.0, 110.0, 10)},
        index=pd.date_range("2024-06-01", "2024-06-10", freq="D"),
    )

    out = factors.compute_asset_factors(
        closes,
        None,
        "BTC",
        factor_names=("cme_cot_asset_mgr_idx",),
    )
    series = out["cme_cot_asset_mgr_idx"]

    for day in ("2024-06-04", "2024-06-05", "2024-06-06", "2024-06-07"):
        value = series.loc[pd.Timestamp(day)]
        assert pd.isna(value) or value != pytest.approx(100.0)
    assert series.loc[pd.Timestamp("2024-06-08")] == pytest.approx(100.0)


def test_tom_window_flag_classic_and_modern() -> None:
    dates = pd.date_range("2024-01-25", "2024-02-06", freq="D")

    classic = tom_window_flag(dates, pre_month_end_days=2, post_month_start_days=4)
    classic_expected = pd.to_datetime(
        [
            "2024-01-30",
            "2024-01-31",
            "2024-02-01",
            "2024-02-02",
            "2024-02-03",
            "2024-02-04",
        ]
    )
    assert classic.loc[classic_expected].eq(1.0).all()
    assert classic.drop(index=classic_expected).eq(0.0).all()

    modern = tom_window_flag(dates, pre_month_end_days=4, post_month_start_days=1)
    modern_expected = pd.to_datetime(
        ["2024-01-28", "2024-01-29", "2024-01-30", "2024-01-31", "2024-02-01"]
    )
    assert modern.loc[modern_expected].eq(1.0).all()
    assert modern.drop(index=modern_expected).eq(0.0).all()


def _tff_row(report_date: str) -> dict[str, str]:
    return {
        "report_date_as_yyyy_mm_dd": report_date,
        "open_interest_all": "1000",
        "asset_mgr_positions_long": "150",
        "asset_mgr_positions_short": "50",
        "lev_money_positions_long": "70",
        "lev_money_positions_short": "100",
        "dealer_positions_long_all": "40",
        "dealer_positions_short_all": "10",
        "nonrept_positions_long_all": "5",
        "nonrept_positions_short_all": "15",
    }


def test_fetch_and_parse_cftc_tff_rows_without_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    urls: list[str] = []

    def fake_get(url: str) -> list[dict[str, str]]:
        urls.append(url)
        return [_tff_row("2024-06-04")]

    monkeypatch.setattr(fbd, "_get", fake_get)
    rows = fbd.fetch_cme_cot("133741")
    query = urllib.parse.parse_qs(urllib.parse.urlparse(urls[0]).query)
    assert query["$where"] == ["cftc_contract_market_code='133741'"]
    assert query["$order"] == ["report_date_as_yyyy_mm_dd ASC"]
    assert query["$limit"] == ["5000"]

    parsed = fbd.parse_cftc_tff_rows(rows)
    row = parsed["2024-06-04"]
    assert row["oi"] == pytest.approx(1000.0)
    assert row["asset_mgr_net"] == pytest.approx(100.0)
    assert row["lev_money_net"] == pytest.approx(-30.0)
    assert row["dealer_net"] == pytest.approx(30.0)
    assert row["nonrept_net"] == pytest.approx(-10.0)


def test_write_cme_cot_release_date_and_schema_without_network(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(fbd, "fetch_cme_cot", lambda code: [_tff_row("2024-06-04")])
    out_path = tmp_path / "cme_cot_weekly.csv"
    monkeypatch.setattr(fbd, "CME_COT_OUT", out_path)

    fbd.write_cme_cot()
    written = pd.read_csv(out_path)

    assert list(written.columns) == [
        "report_date",
        "release_date",
        "BTC_oi",
        "BTC_asset_mgr_net",
        "BTC_lev_money_net",
        "BTC_dealer_net",
        "BTC_nonrept_net",
        "ETH_oi",
        "ETH_asset_mgr_net",
        "ETH_lev_money_net",
        "ETH_dealer_net",
        "ETH_nonrept_net",
    ]
    assert written.loc[0, "report_date"] == "2024-06-04"
    assert written.loc[0, "release_date"] == "2024-06-07"
    assert written.loc[0, "BTC_asset_mgr_net"] == pytest.approx(100.0)
    assert written.loc[0, "ETH_asset_mgr_net"] == pytest.approx(100.0)


def test_load_cme_cot_sorts_newest_first_input(tmp_path: Path) -> None:
    path = tmp_path / "cme_cot_weekly.csv"
    pd.DataFrame(
        {
            "report_date": ["2024-06-11", "2024-06-04"],
            "release_date": ["2024-06-14", "2024-06-07"],
            "BTC_asset_mgr_net": [100.0, 0.0],
        }
    ).to_csv(path, index=False)

    loaded = service.load_cme_cot(path)

    assert loaded is not None
    assert loaded["report_date"].tolist() == list(
        pd.to_datetime(["2024-06-04", "2024-06-11"])
    )


def test_factor_board_missing_cme_but_calendar_ok(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(service, "CME_COT_CSV", tmp_path / "missing.csv")
    monkeypatch.setattr(service, "load_intraday", lambda path: None)
    names = (
        "cme_cot_asset_mgr_idx",
        "cme_cot_lev_money_idx",
        "cme_cot_nonrept_idx",
        "cme_cot_smart_minus_small",
        "tom_window_classic",
        "tom_window_modern",
    )

    rows = factors.run_board(assets=("BTC",), horizons=(10,), factor_names=names)
    statuses = {row["factor"]: row["data_status"] for row in rows}

    assert len(rows) == len(names)
    for name in names[:4]:
        assert statuses[name] == "missing"
    assert statuses["tom_window_classic"] == "ok"
    assert statuses["tom_window_modern"] == "ok"


def _write_synthetic_cot(path: Path) -> None:
    close_end = pd.Timestamp(factors.load_prices()[1].index.max()).normalize()
    days_since_tuesday = (close_end.weekday() - 1) % 7
    end_report = close_end - pd.Timedelta(days=days_since_tuesday + 7)
    report_dates = pd.date_range(end=end_report, periods=200, freq="7D")
    x = np.arange(len(report_dates), dtype=float)
    frame = pd.DataFrame(
        {
            "report_date": report_dates,
            "release_date": report_dates + pd.Timedelta(days=3),
            "BTC_oi": 1000.0 + x,
            "BTC_asset_mgr_net": 100.0 * np.sin(x / 5.0),
            "BTC_lev_money_net": 100.0 * np.cos(x / 7.0),
            "BTC_dealer_net": 50.0 * np.sin(x / 11.0),
            "BTC_nonrept_net": 75.0 * np.cos(x / 9.0),
            "ETH_oi": 500.0 + x,
            "ETH_asset_mgr_net": 80.0 * np.sin(x / 6.0),
            "ETH_lev_money_net": 80.0 * np.cos(x / 8.0),
            "ETH_dealer_net": 40.0 * np.sin(x / 10.0),
            "ETH_nonrept_net": 60.0 * np.cos(x / 12.0),
        }
    )
    frame.to_csv(path, index=False)


def test_factor_board_scoped_factors_and_bh_fdr(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cot_path = tmp_path / "cme_cot_weekly.csv"
    _write_synthetic_cot(cot_path)
    monkeypatch.setattr(service, "CME_COT_CSV", cot_path)
    monkeypatch.setattr(service, "load_intraday", lambda path: None)
    captured: list[list[float | None]] = []
    original_fdr = factors.bt_stats.benjamini_hochberg_fdr

    def wrapped_fdr(p_values: list[float | None]) -> list[float | None]:
        captured.append(list(p_values))
        return original_fdr(p_values)

    monkeypatch.setattr(factors.bt_stats, "benjamini_hochberg_fdr", wrapped_fdr)
    names = ("cme_cot_asset_mgr_idx", "tom_window_classic")
    rows = factors.run_board(assets=("BTC",), horizons=(10,), factor_names=names)

    assert [row["factor"] for row in rows] == list(names)
    assert len(rows) == 2
    assert captured == [[rows[0]["oos_p"], rows[1]["oos_p"]]]
    assert all(row["oos_q"] is not None for row in rows)

    with pytest.raises(ValueError, match="unknown factor"):
        factors.run_board(factor_names=("not_a_factor",))
