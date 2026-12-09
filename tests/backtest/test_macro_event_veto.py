"""P5.0: Macro-event entry veto for IBIT VRP options presets."""

import csv
import subprocess
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from trader.api.schemas import BacktestParams
from trader.backtest import options_engine, service
from trader.backtest.surface_factors import apply_macro_entry_veto

REPO_ROOT = Path(__file__).resolve().parents[2]


def _events(days: list[str]) -> pd.DataFrame:
    return pd.DataFrame(
        {"date": pd.to_datetime(days), "event_type": ["FOMC"] * len(days)}
    )


def _daily_signal(start: str, end: str) -> pd.Series:
    return pd.Series(True, index=pd.date_range(start, end, freq="D"), dtype=bool)


def test_veto_clears_decision_days_before_fomc() -> None:
    """FOMC Wed 2024-06-12 with pre_days=1 clears decision days 06-10/06-11."""
    signal = _daily_signal("2024-06-08", "2024-06-15")
    events = _events(["2024-06-12"])
    vetoed = apply_macro_entry_veto(signal, events, pre_days=1, post_days=0)
    assert not vetoed.loc["2024-06-10"]
    assert not vetoed.loc["2024-06-11"]
    assert vetoed.loc["2024-06-09"]
    assert vetoed.loc["2024-06-12"]
    assert vetoed.loc["2024-06-13"]


def test_veto_entry_mask_after_engine_shift() -> None:
    """After run_defined_risk_options shifts +1, entry_mask is False on the
    Tuesday/Wednesday openings whose decision days were vetoed."""
    weekdays = pd.bdate_range("2024-06-03", "2024-06-21")
    spot = pd.Series(100.0, index=weekdays, dtype=float)
    didx = pd.date_range("2024-06-01", "2024-06-21", freq="D")
    dvol = pd.Series(0.60, index=didx, dtype=float)
    signal = _daily_signal("2024-06-08", "2024-06-15")
    events = _events(["2024-06-12"])
    vetoed = apply_macro_entry_veto(signal, events, pre_days=1, post_days=0)
    meta = options_engine.run_defined_risk_options(
        spot,
        dvol,
        vetoed,
        structure="iron_condor",
        dte_days=3,
        start="2024-06-03",
        end="2024-06-21",
    )
    assert not bool(meta.entry_mask.loc[pd.Timestamp("2024-06-11")])
    assert not bool(meta.entry_mask.loc[pd.Timestamp("2024-06-12")])
    assert bool(meta.entry_mask.loc[pd.Timestamp("2024-06-10")])


def test_veto_monday_event_pre0_blocks_monday_opening() -> None:
    """Monday 2024-06-10 event with pre_days=0 clears Sunday decision day
    2024-06-09, so the Monday opening is blocked."""
    signal = _daily_signal("2024-06-08", "2024-06-15")
    events = _events(["2024-06-10"])
    vetoed = apply_macro_entry_veto(signal, events, pre_days=0, post_days=0)
    assert not vetoed.loc["2024-06-09"]
    assert vetoed.loc["2024-06-08"]
    assert vetoed.loc["2024-06-10"]


def test_veto_negative_pre_days_raises() -> None:
    signal = _daily_signal("2024-06-08", "2024-06-15")
    events = _events(["2024-06-12"])
    with pytest.raises(ValueError):
        apply_macro_entry_veto(signal, events, pre_days=-1, post_days=0)


def test_missing_macro_events_csv_returns_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service, "MACRO_EVENTS_CSV", tmp_path / "does_not_exist.csv")
    result = service.execute_backtest(
        BacktestParams(
            strategy_sleeve="vol_vrp_regime_options",
            asset_universe=["BTC-USD"],
            start_date="2024-01-01",
            end_date="2024-06-30",
            params={"macro_veto_pre_days": 0},
            include_series=False,
        )
    )
    compact = result.compact_summary
    assert compact is not None
    assert compact["data_status"] == "missing"


def test_default_none_never_loads_macro_events(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _boom(*args: object, **kwargs: object) -> None:
        raise AssertionError("load_macro_events must not be called")

    monkeypatch.setattr(service, "load_macro_events", _boom)
    result = service.execute_backtest(
        BacktestParams(
            strategy_sleeve="vol_vrp_regime_options",
            asset_universe=["BTC-USD"],
            start_date="2024-01-01",
            end_date="2024-06-30",
            params={},
            include_series=False,
        )
    )
    compact = result.compact_summary
    assert compact is not None
    assert compact["data_status"] == "ok"


def test_generate_macro_events_csv(tmp_path: Path) -> None:
    out = tmp_path / "macro_events.csv"
    proc = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "generate_macro_events.py"),
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "wrote" in proc.stdout
    with out.open() as f:
        rows = list(csv.reader(f))
    assert rows[0] == ["date", "event_type"]
    body = rows[1:]
    counts = {"FOMC": 0, "CPI": 0, "NFP": 0}
    for _d, event_type in body:
        counts[event_type] += 1
    assert counts == {"FOMC": 48, "CPI": 71, "NFP": 71}
    assert len(body) == 190
    dates = [d for d, _ in body]
    assert dates == sorted(dates)
    for d in dates:
        assert date.fromisoformat(d).weekday() < 5
    pairs = set(zip(dates, [t for _, t in body], strict=True))
    for present in (
        ("2021-10-08", "NFP"),
        ("2025-08-12", "CPI"),
        ("2025-09-11", "CPI"),
        ("2025-11-20", "NFP"),
        ("2025-12-16", "NFP"),
    ):
        assert present in pairs
    for absent in (
        ("2021-10-01", "NFP"),
        ("2025-08-13", "CPI"),
        ("2025-09-10", "CPI"),
    ):
        assert absent not in pairs


def test_present_macro_events_csv_applies_veto(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the events CSV present the veto path runs and the backtest
    completes with data_status ok."""
    out = tmp_path / "macro_events.csv"
    with out.open("w") as f:
        f.write("date,event_type\n2024-03-20,FOMC\n")
    monkeypatch.setattr(service, "MACRO_EVENTS_CSV", out)
    result = service.execute_backtest(
        BacktestParams(
            strategy_sleeve="vol_vrp_regime_options",
            asset_universe=["BTC-USD"],
            start_date="2024-01-01",
            end_date="2024-06-30",
            params={"macro_veto_pre_days": 1, "macro_veto_post_days": 0},
            include_series=False,
        )
    )
    compact = result.compact_summary
    assert compact is not None
    assert compact["data_status"] == "ok"
