"""Candidate strategies: fee tiers, causality, fills, presets, compact output."""

from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from trader.api.schemas import BacktestParams
from trader.backtest import engine, service
from trader.backtest.costs import FEE_TIERS, CostModel, tier_cost_model
from trader.backtest.sleeves import CANDIDATE_PRESETS
from trader.core.config import get_settings

PASSWORD = "test-dashboard-password"


def _params(**kw) -> BacktestParams:
    kw.setdefault("asset_universe", ["BTC-USD", "ETH-USD"])
    kw.setdefault("start_date", "2021-01-01")
    kw.setdefault("end_date", "2024-12-31")
    return BacktestParams(**kw)


def test_fee_tiers_math() -> None:
    assert FEE_TIERS["legacy_45"].maker_bps == 45.0
    assert FEE_TIERS["adv2_spot"].maker_bps == 15.0
    assert FEE_TIERS["adv2_spot"].taker_bps == 30.0
    assert FEE_TIERS["adv2_fut"].maker_bps == 5.5
    assert FEE_TIERS["adv2_fut"].taker_bps == 7.0

    maker = tier_cost_model("adv2_spot", "maker")
    assert maker.maker_fee == pytest.approx(0.0015)
    assert maker.slippage == 0.0

    taker = tier_cost_model("adv2_spot", "taker", slippage_bps=5.0)
    assert taker.taker_fee == pytest.approx(0.003)
    assert taker.slippage == pytest.approx(0.0005)

    mixed = tier_cost_model("adv2_spot", "mixed", slippage_bps=5.0)
    assert mixed.taker_fee == pytest.approx((0.0015 + 0.003) / 2)
    assert mixed.slippage == pytest.approx(0.0005)

    legacy = tier_cost_model("legacy_45", "taker", slippage_bps=0.0)
    assert legacy == CostModel(0.0045, 0.0045, 0.0)

    with pytest.raises(ValueError, match="unknown fee_tier"):
        tier_cost_model("not_a_tier", "maker")


def test_intraday_fill_trade_through() -> None:
    """Maker limit fills only when the bar trades through the limit."""
    idx = pd.date_range("2024-01-01", periods=200, freq="h")
    close = pd.Series(100.0, index=idx)
    frame = pd.DataFrame(
        {
            "open": close,
            "high": close * 1.001,
            "low": close * 0.999,
            "close": close,
        }
    )
    # ATR ~0.05: entry limit = prev_close - 2.5*ATR ≈ -0.13%: bar low -0.1% no fill.
    cost = CostModel(0.0, 0.0, 0.0)
    res = engine.run_intraday_flush_mr(
        {"AAA-USD": frame},
        cost,
        atr_period=14,
        entry_atr_mult=2.5,
        target_atr_mult=1.0,
        max_hold_bars=24,
        crash_veto_24h=-0.12,
        max_weight=0.25,
        trade_through_bps=5.0,
        bars_per_day=24,
    )
    assert not res.trades, "low 0.1% below close must not fill a 0.13% limit"

    # Deepen the low so the limit trades through.
    frame2 = frame.copy()
    frame2.loc[frame2.index[100], "low"] *= 0.99
    res2 = engine.run_intraday_flush_mr(
        {"AAA-USD": frame2},
        cost,
        atr_period=14,
        entry_atr_mult=2.5,
        target_atr_mult=1.0,
        max_hold_bars=24,
        crash_veto_24h=-0.12,
        max_weight=0.25,
        trade_through_bps=5.0,
        bars_per_day=24,
    )
    assert res2.trades
    assert res2.trades[0]["side"] == "BUY"
    assert res2.trades[0]["date"] >= frame2.index[100]


def test_intraday_causality() -> None:
    """Mutating bar t must not change signals taken before t."""
    rng = np.random.default_rng(7)
    idx = pd.date_range("2024-01-01", periods=400, freq="h")
    rets = rng.normal(0, 0.003, 400)
    close = pd.Series(100 * np.cumprod(1 + rets), index=idx)
    frame = pd.DataFrame(
        {
            "open": close.shift(1).fillna(close.iloc[0]),
            "high": close * 1.004,
            "low": close * 0.996,
            "close": close,
        }
    )
    cost = CostModel(0.0005, 0.001, 0.0005)
    kw = dict(
        atr_period=14,
        entry_atr_mult=2.5,
        target_atr_mult=1.0,
        max_hold_bars=24,
        crash_veto_24h=-0.12,
        max_weight=0.25,
        trade_through_bps=5.0,
        bars_per_day=24,
    )
    base = engine.run_intraday_flush_mr({"AAA-USD": frame}, cost, **kw)

    frame2 = frame.copy()
    frame2.iloc[300:] *= 1.4
    shocked = engine.run_intraday_flush_mr({"AAA-USD": frame2}, cost, **kw)

    cut = idx[299]
    np.testing.assert_array_equal(
        shocked.weights.loc[:cut].values, base.weights.loc[:cut].values
    )
    np.testing.assert_allclose(
        shocked.equity.loc[:cut].values, base.equity.loc[:cut].values
    )


@pytest.mark.parametrize("sleeve", sorted(CANDIDATE_PRESETS))
def test_each_candidate_preset_runs(sleeve: str) -> None:
    result = service.execute_backtest(_params(strategy_sleeve=sleeve, params={}))
    assert result.compact_summary is not None
    if sleeve == "intraday_flush_mr" and service.load_intraday() is None:
        assert result.compact_summary["data_status"] == "missing"
        return
    if sleeve == "coinbase_premium" and service.load_factors() is None:
        assert result.compact_summary["data_status"] == "missing"
        return
    assert result.compact_summary["data_status"] == "ok"
    assert result.compact_report
    full = result.compact_summary["splits"]["full"]
    for metric in ("cagr", "sharpe", "max_dd", "calmar", "fee_drag_yr"):
        assert metric in full
    assert set(result.compact_summary["gates"]) == {
        "G1_OOS_SHARPE",
        "G2_NON_UPTREND",
        "G3_DD_LIMIT",
        "G4_ADV1_SURVIVAL",
        "G5_CADENCE",
        "G6_PLACEBO",
        "G7_DSR",
    }


def _coinbase_frames(days: int = 400):
    """Synthetic closes + factors where the premium z-score is stably high.

    ``prem`` ramps gently (0.005 -> ~0.025, under the 3% de-peg mask), so
    its smoothed value sits ~1.7 std above its trailing mean: z stays at
    or above ``z_entry`` on every defined day and never drops below
    ``z_exit``. BTC-USD rises for the first 250 days (uptrend) then falls
    (downtrend), which exercises the regime gate.
    """
    from trader.backtest.sleeves import coinbase_premium_weights

    idx = pd.date_range("2023-01-01", periods=days, freq="D")
    up = int(days * 0.625)  # 250 of 400: uptrend first, then downtrend
    btc = np.concatenate(
        [100 * 1.003 ** np.arange(up), 100 * 1.003**up * 0.995 ** np.arange(days - up)]
    )
    closes = pd.DataFrame({"BTC-USD": btc, "ETH-USD": btc * 0.5}, index=idx)
    prem = 0.005 + np.arange(days) * 0.00005
    external = pd.DataFrame(
        {
            "cb_btc_close": closes["BTC-USD"] * (1 + prem),
            "cb_eth_close": closes["ETH-USD"] * (1 + prem),
        },
        index=idx,
    )
    return coinbase_premium_weights, closes, external


def test_coinbase_premium_causality() -> None:
    """Mutating cb_btc_close or BTC-USD at index t leaves earlier weights
    and all held weights at <= t unchanged."""
    from trader.backtest.costs import CostModel

    fn, closes, external = _coinbase_frames()
    base_w = fn(closes, external)
    t = 300
    closes_shock = closes.copy()
    closes_shock.loc[closes_shock.index[t] :, "BTC-USD"] *= 1.5
    external_shock = external.copy()
    external_shock.iloc[t:] *= 1.5
    for closes2, external2 in (
        (closes_shock, external),
        (closes, external_shock),
    ):
        shocked_w = fn(closes2, external2)
        np.testing.assert_array_equal(shocked_w.iloc[:t].values, base_w.iloc[:t].values)
        cost = CostModel(0.0, 0.0, 0.0)
        kw = {"band": 0.0, "start": "2023-01-01", "end": "2023-12-31"}
        base = engine.run_weights(closes, closes, base_w, cost, **kw)
        shocked = engine.run_weights(closes2, closes2, shocked_w, cost, **kw)
        cut = closes.index[min(t, len(closes) - 1)]
        np.testing.assert_allclose(
            shocked.held_weights.loc[:cut].fillna(0).values,
            base.held_weights.loc[:cut].fillna(0).values,
        )


def test_coinbase_premium_outlier_guard() -> None:
    """A 10% de-peg spike (> max_abs_premium) is masked: 0.0 that day,
    and no entry fires off the phantom premium."""
    fn, closes, _ = _coinbase_frames(120)
    external = pd.DataFrame(
        {"cb_btc_close": closes["BTC-USD"] * 1.01}, index=closes.index
    )
    external.iloc[60] = closes["BTC-USD"].iloc[60] * 1.10  # de-peg spike
    w = fn(closes, external, lookback=30, assets=["BTC"])
    assert w["BTC-USD"].iloc[60] == 0.0

    # Unmasked (limit at 15%), the same spike enters a position.
    w_unmasked = fn(closes, external, lookback=30, max_abs_premium=0.15, assets=["BTC"])
    assert w_unmasked["BTC-USD"].iloc[60:].max() == 0.25


def test_coinbase_premium_hold_cooldown_and_regime() -> None:
    """hold_days timeout exits once, cooldown blocks fee-churn re-entry,
    and regime_filter="non_uptrend" emits 0.0 during uptrends."""
    from trader.backtest.sleeves import rules_on
    from trader.strategy import regime

    fn, closes, external = _coinbase_frames()
    w = fn(closes, external, regime_filter="non_uptrend", hold_days=10)

    labels = rules_on(closes["BTC-USD"]).map(regime.trend)
    assert labels.isin(("uptrend", "mixed", "downtrend")).all()
    assert w["BTC-USD"].loc[labels == "uptrend"].max() == 0.0

    # Exactly one 10-day position after the trend breaks, then cooldown
    # keeps it flat (z never falls back below z_entry).
    series = w["BTC-USD"]
    assert (series > 0).sum() == 10
    first = series.ne(0).idxmax()
    assert (series.loc[first:].iloc[:10] == 0.25).all()
    assert series.loc[first:].iloc[10:].max() == 0.0

    # regime_filter="all" enters during the uptrend too; hold_days=0
    # disables the timeout so the position runs to the end of the data.
    w_all = fn(closes, external, regime_filter="all", hold_days=0)
    assert w_all["BTC-USD"].loc[labels == "uptrend"].max() == 0.25
    series = w_all["BTC-USD"]
    first = series.ne(0).idxmax()
    assert (series.loc[first:] == 0.25).all()


def test_g2_regime_anchored_to_btc() -> None:
    """Asset order must not change regime attribution: BTC anchors the
    oos_regimes split whenever it is in the universe."""
    a = service.execute_backtest(
        _params(
            strategy_sleeve="coinbase_premium",
            asset_universe=["BTC-USD", "ETH-USD"],
            params={},
        )
    ).compact_summary
    b = service.execute_backtest(
        _params(
            strategy_sleeve="coinbase_premium",
            asset_universe=["ETH-USD", "BTC-USD"],
            params={},
        )
    ).compact_summary
    assert a["oos_regimes"] == b["oos_regimes"]
    assert a["gates"]["G2_NON_UPTREND"] == b["gates"]["G2_NON_UPTREND"]


def test_trend_long_short_fut_asset_order_invariant() -> None:
    """Regime anchor is BTC-USD whenever present: [ETH, BTC] gives the
    same signal, metrics and G2 as [BTC, ETH]."""
    a = service.execute_backtest(
        _params(
            strategy_sleeve="trend_long_short_fut",
            asset_universe=["BTC-USD", "ETH-USD"],
            params={},
        )
    )
    b = service.execute_backtest(
        _params(
            strategy_sleeve="trend_long_short_fut",
            asset_universe=["ETH-USD", "BTC-USD"],
            params={},
        )
    )
    assert a.summary_metrics == b.summary_metrics
    assert a.compact_summary["oos_regimes"] == b.compact_summary["oos_regimes"]
    assert (
        a.compact_summary["gates"]["G2_NON_UPTREND"]
        == b.compact_summary["gates"]["G2_NON_UPTREND"]
    )


def test_coinbase_premium_missing_factors(monkeypatch) -> None:
    monkeypatch.setattr(service, "load_factors", lambda *a: None)
    result = service.execute_backtest(
        _params(strategy_sleeve="coinbase_premium", params={})
    )
    assert result.compact_summary["data_status"] == "missing"
    assert result.summary_metrics.total_trades == 0
    assert "missing" in result.compact_report


def test_placebo_pvalue_predictive_vs_noise() -> None:
    """Predictive timing beats >95% of re-timed runs; noise does not."""
    idx = pd.date_range("2024-01-01", periods=500, freq="D")
    rng = np.random.default_rng(0)
    w = pd.DataFrame({"AAA-USD": rng.choice([-0.5, 0.0, 0.5], size=500)}, index=idx)
    # Returns driven by the same day's applied weight: timing is real.
    r_pred = pd.DataFrame(
        {"AAA-USD": 0.01 * w["AAA-USD"] + rng.normal(0, 0.003, 500)},
        index=idx,
    )
    p_pred = service.placebo_pvalue(r_pred, w)
    assert p_pred < 0.05
    # Same weights against independent noise: re-timing is equivalent.
    r_noise = pd.DataFrame({"AAA-USD": rng.normal(0, 0.01, 500)}, index=idx)
    p_noise = service.placebo_pvalue(r_noise, w)
    assert p_noise > 0.20


def test_placebo_pvalue_exact_on_short_window() -> None:
    """n-1 <= n_runs: every circular shift is enumerated exactly."""
    idx = pd.date_range("2024-01-01", periods=3, freq="D")
    w = pd.DataFrame({"AAA-USD": [1.0, 0.0, 0.0]}, index=idx)
    r = pd.DataFrame({"AAA-USD": [0.1, -0.1, 0.0]}, index=idx)
    # Neither of the 2 shifts beats the real 0.1: exact p = (1+0)/3.
    assert service.placebo_pvalue(r, w) == pytest.approx(1 / 3)


def test_g6_placebo_in_candidate_gates() -> None:
    result = service.execute_backtest(
        _params(strategy_sleeve="regime_composite", params={})
    )
    assert result.compact_summary["data_status"] == "ok"
    assert result.compact_summary["gates"]["G6_PLACEBO"] in (
        "PASS",
        "FAIL",
    )
    p = result.compact_summary["placebo_p"]
    assert p is None or 0.0 <= p <= 1.0


def test_run_board_rejects_out_of_bounds_override() -> None:
    from trader.backtest import factors

    with pytest.raises(ValueError, match="outside"):
        factors.run_board(
            assets=("BTC",),
            param_overrides={"stablecoin_supply_chg": {"window": -30}},
        )
    with pytest.raises(ValueError, match="unknown factor"):
        factors.run_board(
            assets=("BTC",),
            param_overrides={"not_a_factor": {"window": 5}},
        )


def test_placebo_scores_realized_held_weights(monkeypatch) -> None:
    """Two runs differing only in rebalance_band pass different realized
    weight series into placebo_pvalue (held positions, not targets)."""
    seen: list[pd.DataFrame] = []
    real = service.placebo_pvalue

    def spy(returns: pd.DataFrame, weights: pd.DataFrame, **kw) -> float:
        seen.append(weights)
        return real(returns, weights, **kw)

    monkeypatch.setattr(service, "placebo_pvalue", spy)
    for band in (0.05, 0.30):
        service.execute_backtest(
            _params(
                strategy_sleeve="regime_composite",
                params={"rebalance_band": band},
            )
        )
    assert len(seen) == 2
    assert not seen[0].equals(seen[1])


def test_candidate_missing_data_graceful(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(service, "load_funding", lambda *a: None)
    result = service.execute_backtest(
        _params(strategy_sleeve="funding_downtrend", params={})
    )
    assert result.compact_summary["data_status"] == "missing"
    assert result.summary_metrics.total_trades == 0
    assert "missing" in result.compact_report


def test_combine_trend_reports_combined() -> None:
    result = service.execute_backtest(
        _params(
            strategy_sleeve="regime_composite",
            params={"mixed_mode": "dip"},
            combine_trend=True,
        ),
    )
    assert result.compact_summary["combined"] is not None
    comb = result.compact_summary["combined"]
    for k in ("cagr", "max_dd", "calmar", "avg_30d_vol", "est_subsidy_saved_yr"):
        assert k in comb


def test_include_series_false() -> None:
    result = service.execute_backtest(
        _params(
            strategy_sleeve="funding_downtrend",
            params={},
            include_series=False,
        ),
    )
    assert result.timeseries_data == []
    assert result.trade_log == []
    # Metrics and compact summary still populated.
    assert result.summary_metrics.total_trades >= 0
    assert result.compact_summary["data_status"] in ("ok", "missing")


def test_funding_zscore_entries() -> None:
    """funding_window_days=1 + zscore=-1.5 fires on a negative funding spike."""
    from trader.backtest.sleeves import funding_downtrend_weights

    idx = pd.date_range("2024-01-01", periods=400, freq="D")
    close = pd.Series(100 * np.cumprod(1 + np.full(400, -0.002)), index=idx)
    closes = pd.DataFrame({"BTC-USD": close, "ETH-USD": close * 0.5})
    funding = pd.Series(0.001, index=idx)
    funding.iloc[350] = -0.05  # deep negative spike
    funding_df = pd.DataFrame({"BTC-USD": funding, "ETH-USD": funding})

    w = funding_downtrend_weights(
        closes,
        funding_df,
        max_rules=9,  # gate always on
        funding_window_days=1,
        funding_zscore=-1.5,
        max_weight=0.25,
        assets=["BTC", "ETH"],
    )
    # z = (roll - mean) / std: spike day must be caught
    assert float(w["BTC-USD"].iloc[350]) == 0.25


def test_intraday_stats_share_daily_clock() -> None:
    """4h-bar equity stats match the elapsed-time clock (no 6x distortion)."""
    idx = pd.date_range("2024-01-01", periods=2190, freq="4h")  # 1 year of 4h
    equity = pd.Series(1.0 * 1.0002 ** np.arange(2190), index=idx)
    res = engine.BacktestResult(
        equity=equity,
        weights=pd.DataFrame(index=idx),
        turnover=pd.Series(0.0, index=idx),
        exposure=pd.Series(0.0, index=idx),
    )
    stats = res.stats()
    assert stats["cagr"] == pytest.approx(1.0002**2190 - 1, rel=0.01)
    # Net CAGR card, full split and blend all use the same elapsed clock.
    full = service._split_stats(res, 1.0, None, None)
    assert full["cagr"] == pytest.approx(stats["cagr"], rel=1e-9)


def test_gapped_hourly_sharpe_clock() -> None:
    """Gapped 1h series: Sharpe uses n_returns/elapsed, not 8760/yr."""
    a = pd.date_range("2024-01-01", periods=1000, freq="1h")
    b = pd.date_range("2024-03-01", periods=1000, freq="1h")  # ~7-week gap
    idx = a.append(b)
    rng = np.random.default_rng(0)
    equity = pd.Series(np.exp(np.cumsum(rng.normal(0.0004, 0.01, 2000))), index=idx)
    res = engine.BacktestResult(
        equity=equity,
        weights=pd.DataFrame(index=idx),
        turnover=pd.Series(0.0, index=idx),
        exposure=pd.Series(0.0, index=idx),
    )
    stats = res.stats()
    ret = equity.pct_change().dropna()
    elapsed_years = (idx[-1] - idx[0]).total_seconds() / (365.0 * 86400.0)
    ppy = len(ret) / elapsed_years
    assert stats["sharpe"] == pytest.approx(
        ret.mean() / ret.std() * np.sqrt(ppy), rel=1e-9
    )
    # Observation rate (~82% of 8760) must show up, not the calendar rate.
    assert ppy < 8760.0 * 0.9


def test_no_stale_weights_across_calls(monkeypatch) -> None:
    """Mutated funding data must change the next run — no cross-call cache."""
    funding_a = service.load_funding(service.FUNDING_CSV)
    if funding_a is None:
        pytest.skip("funding CSV not present")

    def run() -> dict:
        return service.execute_backtest(
            _params(
                strategy_sleeve="trend_long_short_fut",
                params={"include_funding_pnl": True},
            )
        ).compact_summary

    first = run()
    funding_b = -funding_a * 100.0
    monkeypatch.setattr(service, "load_funding", lambda *_a, **_k: funding_b)
    second = run()
    assert first["splits"]["full"]["cagr"] != second["splits"]["full"]["cagr"]


def test_combine_trend_intraday() -> None:
    result = service.execute_backtest(
        _params(
            strategy_sleeve="intraday_flush_mr",
            start_date="2023-06-01",
            end_date="2024-06-01",
            params={},
            combine_trend=True,
        )
    )
    if result.compact_summary["data_status"] != "ok":
        pytest.skip("intraday CSV not present")
    comb = result.compact_summary["combined"]
    assert comb is not None
    # Combined CAGR is a blend of two ~1-year legs, not a 6x-bar artifact.
    assert -1.0 < comb["cagr"] < 2.0


def test_fetch_clock_freezes_window_end() -> None:
    """FrozenClock fixes the fetch window's end timestamp."""
    import importlib.util

    from trader.core.clock import FrozenClock

    spec = importlib.util.spec_from_file_location(
        "fetch_backtest_data",
        Path(__file__).resolve().parents[2] / "scripts/fetch_backtest_data.py",
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    requested_ends: list[int] = []

    def fake_get(url: str):
        start = int(url.split("start_timestamp=")[1].split("&")[0])
        requested_ends.append(int(url.split("end_timestamp=")[1]))
        # A full page of 8h rows keeps the pagination loop advancing.
        return {
            "result": [
                {"timestamp": start + i * 3_600_000, "interest_8h": "0.0001"}
                for i in range(90)
            ]
        }

    mod._get = fake_get
    mod.time.sleep = lambda *_a, **_k: None
    frozen = pd.Timestamp("2025-06-01T00:00:00Z")
    clock = FrozenClock(frozen.to_pydatetime())
    mod.fetch_funding("BTC-PERPETUAL", clock=clock)
    # The loop must page all the way to the frozen end, not wall time.
    assert requested_ends[-1] == int(frozen.timestamp() * 1000)


@pytest.fixture()
def client(monkeypatch) -> Iterator[TestClient]:
    monkeypatch.setenv("TRADER_DASHBOARD_PASSWORD", PASSWORD)
    get_settings.cache_clear()
    from trader.api.app import app

    yield TestClient(app)
    get_settings.cache_clear()


def _login(client: TestClient) -> None:
    assert client.post("/api/login", json={"password": PASSWORD}).status_code == 200


def test_presets_endpoint(client: TestClient) -> None:
    _login(client)
    r = client.get("/api/backtests/presets")
    assert r.status_code == 200
    body = r.json()
    assert "adv2_spot" in body["fee_tiers"]
    for sleeve in CANDIDATE_PRESETS:
        assert sleeve in body["candidate_presets"]
        assert "defaults" in body["candidate_presets"][sleeve]
    assert "daily" in body["data_availability"]


def test_sweep_endpoint(client: TestClient) -> None:
    _login(client)
    r = client.post(
        "/api/backtests/sweep",
        json={
            "strategies": ["funding_downtrend"],
            "fee_tiers": ["adv1_spot"],
            "base": {
                "start_date": "2022-01-01",
                "end_date": "2023-12-31",
                "include_series": False,
            },
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert len(body["rows"]) == 1
    assert body["rows"][0]["strategy"] == "funding_downtrend"
    assert body["rows"][0]["fee_tier"] == "adv1_spot"
    assert body["combined_markdown"]
    row = body["rows"][0]
    assert row["data_status"] in ("ok", "missing")
    assert "splits" in row or row["data_status"] == "missing"


def test_fee_drag_normalized_by_nav() -> None:
    """fee_drag_yr is per-NAV, not raw equity units: a compounded run stays
    bounded near turnover_yr * fee_rate instead of inflating with equity."""
    params = _params(
        strategy_sleeve="regime_composite", params={"downtrend_mode": "cash"}
    )
    result = service.execute_backtest(params)
    assert result.compact_summary["data_status"] == "ok"
    full = result.compact_summary["splits"]["full"]
    # Default tier adv2_spot in maker mode: 15 bps, no slippage.
    fee_rate = tier_cost_model("adv2_spot", "maker").taker_fee
    bound = full["turnover_yr"] * fee_rate
    # NAV at each fill ≈ open equity, so drag tracks turnover * rate closely.
    assert full["fee_drag_yr"] == pytest.approx(bound, rel=0.15)
    # Raw-unit accounting would report a much larger number on a run whose
    # equity compounds well above 1.
    assert full["fee_drag_yr"] < 0.05


def test_coinbase_premium_not_downtrend_and_mixed_filters() -> None:
    """regime_filter="not_downtrend" blocks only downtrends; "mixed" fires
    exclusively on mixed days (0.0 in both uptrend and downtrend)."""
    from trader.backtest.sleeves import rules_on
    from trader.strategy import regime

    fn, closes, external = _coinbase_frames()
    labels = rules_on(closes["BTC-USD"]).map(regime.trend)

    s = fn(closes, external, regime_filter="not_downtrend", hold_days=0)["BTC-USD"]
    assert s.loc[labels == "downtrend"].max() == 0.0
    assert s.loc[labels == "uptrend"].max() == 0.25

    s = fn(closes, external, regime_filter="mixed")["BTC-USD"]
    assert s.loc[labels != "mixed"].max() == 0.0


def test_coinbase_premium_min_premium() -> None:
    """min_premium=0.0 blocks entries while Coinbase trades below local
    (negative smoothed premium) even when z >= z_entry; a positive premium
    with z >= 1.0 still enters."""
    fn, closes, _ = _coinbase_frames()
    prem = -0.025 + np.arange(len(closes)) * 0.00005  # -2.5% -> -0.5%, rising
    external = pd.DataFrame(
        {
            "cb_btc_close": closes["BTC-USD"] * (1 + prem),
            "cb_eth_close": closes["ETH-USD"] * (1 + prem),
        },
        index=closes.index,
    )
    # Rising but negative premium: z fires, sm stays below 0.
    w = fn(closes, external, regime_filter="all", hold_days=0)
    assert w["BTC-USD"].max() == 0.25
    w = fn(closes, external, regime_filter="all", hold_days=0, min_premium=0.0)
    assert w["BTC-USD"].max() == 0.0

    _, closes_pos, external_pos = _coinbase_frames()
    w = fn(closes_pos, external_pos, regime_filter="all", hold_days=0, min_premium=0.0)
    assert w["BTC-USD"].max() == 0.25


def test_regime_composite_premium_mixed_mode() -> None:
    if service.load_factors() is None:
        pytest.skip("factors CSV not present")

    def run(mode: str):
        return service.execute_backtest(
            _params(
                strategy_sleeve="regime_composite",
                params={"mixed_mode": mode, "downtrend_mode": "cash"},
            )
        )

    premium = run("premium")
    assert premium.compact_summary["data_status"] == "ok"
    mixed = premium.compact_summary["oos_regimes"]["mixed"]
    assert mixed["trades"] > 0

    cash = run("cash")
    cash_mixed = cash.compact_summary["oos_regimes"]["mixed"]
    assert (
        mixed["net_pnl_pct"],
        mixed["trades"],
    ) != (
        cash_mixed["net_pnl_pct"],
        cash_mixed["trades"],
    )


def test_premium_window_without_coverage_is_missing() -> None:
    """A backtest window before the Coinbase history starts (April 2018)
    reports missing, not a zero-trade success."""
    if service.load_factors() is None:
        pytest.skip("factors CSV not present")
    result = service.execute_backtest(
        _params(
            strategy_sleeve="coinbase_premium",
            start_date="2017-09-01",
            end_date="2018-03-01",
            params={},
        )
    )
    assert result.compact_summary["data_status"] == "missing"
    assert "coverage" in result.compact_summary["message"]


def test_regime_composite_premium_missing_factors(monkeypatch) -> None:
    """mixed_mode="premium" reports data_status="missing" without
    factors_daily.csv; mixed_mode="dip" still runs without it."""
    monkeypatch.setattr(service, "load_factors", lambda *a: None)
    res = service.execute_backtest(
        _params(
            strategy_sleeve="regime_composite",
            params={"mixed_mode": "premium", "downtrend_mode": "cash"},
        )
    )
    assert res.compact_summary["data_status"] == "missing"
    assert "external_factors" in res.compact_summary["message"]

    res = service.execute_backtest(
        _params(strategy_sleeve="regime_composite", params={"mixed_mode": "dip"})
    )
    assert res.compact_summary["data_status"] == "ok"
