"""Hypothesis V1 vol-VRP condor preset and options gates."""

from types import SimpleNamespace
from typing import Any

import numpy as np
import pandas as pd
import pytest

from trader.api.routes.backtest import _run_sweep
from trader.api.schemas import BacktestParams, BacktestSweepParams
from trader.backtest import engine, service
from trader.backtest.sleeves import (
    regime_anchor,
    rules_on,
    vol_vrp_entry_signal,
)
from trader.strategy import regime

EXPECTED_GATES = {
    "G1_OOS_SHARPE",
    "G2_NON_UPTREND",
    "G3_DD_LIMIT",
    "G4_ADV1_SURVIVAL",
    "G5_CADENCE",
    "G6_PLACEBO",
    "G7_DSR",
}


def test_vol_vrp_entry_signal_causal_and_percentile_gate() -> None:
    _, closes = engine.load_fixture(str(service.FIXTURE))
    vol = service.load_vol_index()
    assert vol is not None
    closes = closes[["BTC-USD"]]
    signal = vol_vrp_entry_signal(closes, vol)

    cutoff = pd.Timestamp("2024-06-28")
    shocked_closes = closes.copy()
    shocked_vol = vol.copy()
    shocked_closes.loc[shocked_closes.index > cutoff] *= 2.0
    shocked_vol.loc[shocked_vol.index > cutoff, "BTC-USD_dvol_close"] = 2.0
    shocked = vol_vrp_entry_signal(shocked_closes, shocked_vol)
    pd.testing.assert_series_equal(signal.loc[:cutoff], shocked.loc[:cutoff])

    dvol_col = vol["BTC-USD_dvol_close"].reindex(closes.index).astype(float)
    pct = dvol_col.rolling(252, min_periods=30).rank(pct=True)
    labels = rules_on(regime_anchor(closes)).map(regime.trend)
    expected = ((labels == "mixed") & (dvol_col >= 0.45) & (pct >= 0.50)).fillna(False)
    pd.testing.assert_series_equal(signal, expected.astype(bool))
    assert signal.loc["2021-04-01":].any()


def test_vol_vrp_term_ratio_filter_disabled_by_default() -> None:
    _, closes = engine.load_fixture(str(service.FIXTURE))
    vol = service.load_vol_index()
    assert vol is not None
    closes = closes[["BTC-USD"]]
    unfiltered = vol_vrp_entry_signal(closes, vol, max_vol_term_ratio=None)
    filtered = vol_vrp_entry_signal(closes, vol, max_vol_term_ratio=0.90)
    assert int(filtered.sum()) <= int(unfiltered.sum())


@pytest.fixture(scope="module")
def vol_vrp_result() -> SimpleNamespace:
    return service.execute_backtest(
        BacktestParams(
            strategy_sleeve="vol_vrp_condor",
            start_date="2021-04-01",
            end_date="2026-11-28",
            params={},
            combine_core=True,
            include_series=False,
        )
    )


def test_vol_vrp_condor_execute_full_gate2(vol_vrp_result: SimpleNamespace) -> None:
    compact = vol_vrp_result.compact_summary
    assert compact is not None
    assert compact["data_status"] == "ok"
    assert set(compact["gates"]) == EXPECTED_GATES
    assert "options_metrics" in compact
    assert "combined_core" in compact
    for key in (
        "sortino",
        "skewness",
        "cvar_99",
        "assignments",
        "stress_2x_oos_cagr",
        "unconditional_oos_calmar",
        "unconditional_oos_max_dd",
        "p_gate",
    ):
        assert key in compact["options_metrics"]
    for split in (
        "is_2021_2023",
        "oos_2024_plus",
        "full",
        "oos_2022_plus",
        "is_2018_2021",
    ):
        assert split in compact["splits"]
    assert compact["splits"]["oos_2022_plus"] == compact["splits"]["oos_2024_plus"]
    assert compact["splits"]["is_2018_2021"] == compact["splits"]["is_2021_2023"]


def test_vol_vrp_spread_stress_not_better(vol_vrp_result: SimpleNamespace) -> None:
    compact = vol_vrp_result.compact_summary
    assert compact is not None
    assert (
        compact["options_metrics"]["stress_2x_oos_cagr"]
        <= compact["splits"]["oos_2024_plus"]["cagr"]
    )


def test_options_placebo_spacing_counts_next_weekday_cycle() -> None:
    idx = pd.bdate_range("2024-01-01", periods=10)
    cycles = pd.Series(0.01, index=idx)
    cycles.iloc[5] = 0.02
    mask = pd.Series(False, index=idx)
    mask.iloc[[0, 5]] = True
    assert service._cycle_mask_score(cycles, mask, 7) > 0.0


def test_flat_split_has_finite_zero_sharpe() -> None:
    idx = pd.bdate_range("2024-01-01", periods=20)
    flat = pd.Series(1.0, index=idx)
    result = engine.BacktestResult(
        equity=flat,
        weights=pd.DataFrame(index=idx),
        turnover=pd.Series(0.0, index=idx),
        exposure=pd.Series(0.0, index=idx),
    )
    stats = service._split_stats(result, 1.0, None, None)
    assert stats["sharpe"] == 0.0
    assert np.isfinite(stats["sharpe"])


def test_core_blend_keeps_weekend_core_return(monkeypatch: pytest.MonkeyPatch) -> None:
    mark_days = pd.DatetimeIndex(["2024-01-05", "2024-01-08"])
    daily = pd.date_range("2024-01-05", "2024-01-08")
    closes = pd.DataFrame(
        {"BTC-USD": [100.0, 120.0, 120.0, 120.0], "ETH-USD": 1.0}, index=daily
    )
    opens = closes.copy()
    monkeypatch.setattr(service.engine, "load_fixture", lambda path: (opens, closes))
    monkeypatch.setattr(
        service, "_candidate_weights", lambda *args: (pd.DataFrame(), None)
    )
    core_eq = pd.Series([1.0, 1.2, 1.2, 1.2], index=daily)

    def fake_run_weights(*args: object, **kwargs: object) -> engine.BacktestResult:
        zero = pd.Series(0.0, index=daily)
        return engine.BacktestResult(
            equity=core_eq,
            weights=pd.DataFrame({"BTC-USD": zero, "ETH-USD": zero}, index=daily),
            turnover=zero,
            exposure=zero,
            gross_exposure=zero,
        )

    monkeypatch.setattr(service.engine, "run_weights", fake_run_weights)
    candidate_eq = pd.Series(1.0, index=mark_days)
    candidate = engine.BacktestResult(
        equity=candidate_eq,
        weights=pd.DataFrame({"BTC-USD": pd.Series(0.0, index=mark_days)}),
        turnover=pd.Series(0.0, index=mark_days),
        exposure=pd.Series(0.0, index=mark_days),
    )
    out = service._combine_core(
        BacktestParams(combine_core=True), candidate, oos_start="2024-01-01"
    )
    assert out is not None
    assert out["oos_cagr"] > 0.0

    extended_days = pd.DatetimeIndex(
        ["2024-01-05", "2024-01-08", "2024-01-09", "2024-01-10"]
    )
    extended_eq = pd.Series([1.0, 1.0, 0.5, 0.5], index=extended_days)
    extended = engine.BacktestResult(
        equity=extended_eq,
        weights=pd.DataFrame({"BTC-USD": pd.Series(0.0, index=extended_days)}),
        turnover=pd.Series(0.0, index=extended_days),
        exposure=pd.Series(0.0, index=extended_days),
    )
    out = service._combine_core(
        BacktestParams(combine_core=True), extended, oos_start="2024-01-01"
    )
    assert out is not None
    assert out["oos_max_dd"] == pytest.approx(0.0)


def test_options_gate_placebo_crash_skip_and_random_mask() -> None:
    idx = pd.bdate_range("2024-01-01", periods=160)
    rng = np.random.default_rng(3)
    cycles = pd.Series(rng.normal(0.008, 0.002, len(idx)), index=idx)
    crashes = idx[::40]
    cycles.loc[crashes] = -0.05

    skip_crashes = pd.Series(True, index=idx)
    skip_crashes.loc[crashes] = False
    assert service.options_gate_placebo(cycles, skip_crashes, 1) <= 0.05

    random_mask = pd.Series(rng.random(len(idx)) < 0.15, index=idx)
    assert service.options_gate_placebo(cycles, random_mask, 1) > 0.20


def test_vol_vrp_missing_vol_index(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "load_vol_index", lambda *args: None)
    result = service.execute_backtest(
        BacktestParams(
            strategy_sleeve="vol_vrp_condor",
            start_date="2021-04-01",
            end_date="2021-05-01",
            params={},
            include_series=False,
        )
    )
    assert result.compact_summary is not None
    assert result.compact_summary["data_status"] == "missing"
    assert set(result.compact_summary["gates"]) == EXPECTED_GATES


def test_options_sweep_defaults_to_single_tier(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str | None] = []

    def fake_execute(
        params: BacktestParams, weights_cache: object = None
    ) -> SimpleNamespace:
        calls.append(params.fee_tier)
        return SimpleNamespace(compact_summary={"gates": {}})

    monkeypatch.setattr("trader.api.routes.backtest.execute_backtest", fake_execute)
    result = _run_sweep(
        BacktestSweepParams(
            strategies=["vol_vrp_condor"], base=BacktestParams(include_series=False)
        )
    )
    assert len(result.rows) == 1
    assert calls == ["adv2_spot"]


def test_vol_vrp_asset_contrib_uses_option_pnl(vol_vrp_result: SimpleNamespace) -> None:
    compact = vol_vrp_result.compact_summary
    assert compact is not None
    # Single-asset BTC options run attributes 100% of trading P&L to BTC.
    assert compact["asset_contrib"]["BTC"] == pytest.approx(1.0, abs=1e-4)


def test_options_sortino_handles_equal_sized_losses() -> None:
    idx = pd.bdate_range("2024-01-01", periods=10)
    rets = [0.0, 0.04, -0.02, 0.04, -0.02, 0.04, -0.02, 0.04, -0.02, 0.04]
    nav = pd.Series(np.cumprod([1.0 + r for r in rets]), index=idx)
    metrics = service._options_tail_metrics(nav)
    assert metrics["sortino"] > 0.0
    assert np.isfinite(metrics["sortino"])


def test_single_cycle_table_bounds_replay_horizon(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    idx = pd.bdate_range("2024-01-02", periods=40)
    spot = pd.Series(100.0, index=idx)
    dvol = pd.Series(0.60, index=pd.date_range("2024-01-01", "2024-03-01", freq="D"))
    seen_ends: list[tuple[pd.Timestamp, str]] = []
    real_run = service._run_options_meta

    def spy_run(
        spot_us: pd.Series,
        dvol_s: pd.Series,
        sig: pd.Series,
        p: dict[str, Any],
        *,
        start: str,
        end: str,
        symbol: str,
        spread_multiplier: float = 1.0,
        collateral_apy: float | None = None,
    ):
        seen_ends.append((pd.Timestamp(start), end))
        return real_run(
            spot_us,
            dvol_s,
            sig,
            p,
            start=start,
            end=end,
            symbol=symbol,
            spread_multiplier=spread_multiplier,
            collateral_apy=collateral_apy,
        )

    monkeypatch.setattr(service, "_run_options_meta", spy_run)
    p = {
        "structure": "iron_condor",
        "dte_days": 7,
        "short_delta": 0.20,
        "wing_delta": 0.10,
        "max_loss_pct": 0.02,
        "take_profit_pct": 0.50,
        "spread_pct": 0.06,
        "collateral_apy": 0.0,
    }
    table = service._single_cycle_table(
        spot, dvol, p, end="2024-02-26", symbol="BTC-USD"
    )
    assert len(table) == len(idx)
    assert seen_ends
    # Every early cycle replay stops well before the full backtest end date.
    assert (pd.Timestamp(seen_ends[0][1]) - seen_ends[0][0]).days <= 15


def test_options_benchmark_starts_equal_weight_at_window_start() -> None:
    res = service.execute_backtest(
        BacktestParams(
            strategy_sleeve="vol_vrp_condor",
            asset_universe=["BTC-USD", "ETH-USD"],
            start_date="2024-01-01",
            end_date="2024-02-15",
            starting_capital=10_000,
            params={},
            include_series=True,
        )
    )
    assert res.timeseries_data
    _, closes = engine.load_fixture(str(service.FIXTURE))
    window = closes[["BTC-USD", "ETH-USD"]].loc["2024-01-01":"2024-02-15"]
    expected_last = float((window.iloc[-1] / window.iloc[0]).mean() * 10_000)
    last_ts = pd.Timestamp(res.timeseries_data[-1].timestamp)
    expected_at_last = float((window.loc[last_ts] / window.iloc[0]).mean() * 10_000)
    assert float(res.timeseries_data[-1].benchmark_equity) == pytest.approx(
        expected_at_last, rel=1e-4
    )
    assert expected_last > 0.0


def test_options_combine_trend_populates_combined() -> None:
    res = service.execute_backtest(
        BacktestParams(
            strategy_sleeve="vol_vrp_condor",
            start_date="2024-01-01",
            end_date="2024-06-30",
            params={},
            combine_trend=True,
            include_series=False,
        )
    )
    assert res.compact_summary is not None
    comb = res.compact_summary.get("combined")
    assert comb is not None
    assert np.isfinite(comb["cagr"])
    assert np.isfinite(comb["max_dd"])
    assert np.isfinite(comb["calmar"])
