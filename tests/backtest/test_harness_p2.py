"""P2.1: gross exposure, funding cashflow scale, intraday gates, core blend."""

import numpy as np
import pandas as pd
import pytest

from trader.api.schemas import BacktestParams
from trader.backtest import engine, service
from trader.backtest.costs import CostModel
from trader.backtest.sleeves import CANDIDATE_PRESETS, FUNDING_INTERVALS_PER_DAY


def _params(**kw) -> BacktestParams:
    kw.setdefault("asset_universe", ["BTC-USD", "ETH-USD"])
    kw.setdefault("start_date", "2021-01-01")
    kw.setdefault("end_date", "2024-12-31")
    return BacktestParams(**kw)


def _flat_fixture(days: int = 30) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Flat-price BTC/ETH frame: hedged books hold exact weights."""
    idx = pd.date_range("2024-01-01", periods=days, freq="D")
    closes = pd.DataFrame({"BTC-USD": 100.0, "ETH-USD": 50.0}, index=idx)
    return closes.copy(), closes


def _patch_flat_fixture(monkeypatch: pytest.MonkeyPatch) -> None:
    opens, closes = _flat_fixture()
    monkeypatch.setattr(engine, "load_fixture", lambda *a, **k: (opens, closes))


def test_execute_backtest_rejects_empty_price_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_flat_fixture(monkeypatch)
    with pytest.raises(ValueError, match="no price data between"):
        service.execute_backtest(
            _params(start_date="2020-01-01", end_date="2020-02-01")
        )


def test_execute_backtest_rejects_invalid_candidate_overrides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_flat_fixture(monkeypatch)
    base = {"start_date": "2024-01-01", "end_date": "2024-01-30"}

    with pytest.raises(ValueError, match="invalid extra_params override"):
        service.execute_backtest(
            _params(
                **base,
                strategy_sleeve="cross_sectional_momentum",
                extra_params={"lookback_days": "bad"},
            )
        )

    with pytest.raises(ValueError, match="invalid extra_params override"):
        service.execute_backtest(
            _params(
                **base,
                strategy_sleeve="ping_pong_subsidy",
                extra_params={"band": "bad"},
            )
        )


def test_execute_backtest_rejects_unknown_ping_pong_alpha(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opens, closes = _flat_fixture()
    monkeypatch.setattr(engine, "load_fixture", lambda *a, **k: (opens, closes))
    monkeypatch.setattr(
        service,
        "_load_fixture_ohlc",
        lambda *a, **k: (opens, opens, opens, closes),
    )

    with pytest.raises(ValueError, match="unknown alpha_sleeve"):
        service.execute_backtest(
            _params(
                start_date="2024-01-01",
                end_date="2024-01-30",
                strategy_sleeve="ping_pong_subsidy",
                extra_params={"alpha_sleeve": "unknown"},
            )
        )


def test_data_availability_marks_missing_inputs(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for attr in (
        "FIXTURE",
        "FUNDING_CSV",
        "INTRADAY_CSV",
        "ALT_INTRADAY_CSV",
        "FACTORS_CSV",
        "VOL_INDEX_CSV",
        "BASIS_CSV",
        "MACRO_ONCHAIN_CSV",
        "CME_COT_CSV",
    ):
        monkeypatch.setattr(service, attr, tmp_path / f"{attr.lower()}.csv")

    availability = service.data_availability()
    assert availability
    assert all(v["status"] == "missing" for v in availability.values())


def test_load_funding_missing_returns_none(tmp_path) -> None:
    assert service.load_funding(tmp_path / "missing.csv") is None


def test_gross_exposure_hedged_book() -> None:
    """+0.5/-0.5 book at flat prices: net exposure 0, gross 1."""
    opens, closes = _flat_fixture()
    w = pd.DataFrame({"BTC-USD": 0.5, "ETH-USD": -0.5}, index=closes.index)
    res = engine.run_weights(
        opens,
        closes,
        w,
        CostModel(0.0, 0.0, 0.0),
        band=0.0,
        start="2024-01-01",
        end="2024-01-30",
    )
    assert res.gross_exposure is not None
    # Day 1 holds nothing (targets shift by a day); the book is exact after.
    assert res.exposure.iloc[1:].abs().max() == pytest.approx(0.0, abs=1e-9)
    assert res.gross_exposure.iloc[1:].min() == pytest.approx(1.0, abs=1e-9)


def test_idle_cash_apy_zero_on_hedged_book(monkeypatch: pytest.MonkeyPatch) -> None:
    """idle_cash_apy adds exactly 0 yield when gross exposure is 1."""
    opens, closes = _flat_fixture()
    w = pd.DataFrame({"BTC-USD": 0.5, "ETH-USD": -0.5}, index=closes.index)

    monkeypatch.setattr(engine, "load_fixture", lambda *a, **k: (opens, closes))
    monkeypatch.setattr(service, "_candidate_weights", lambda *a, **k: (w, None))
    base = dict(
        strategy_sleeve="trend_long_short_fut",
        start_date="2024-01-01",
        end_date="2024-01-30",
        params={"include_funding_pnl": False},
    )
    a = service.execute_backtest(_params(**base, extra_params={"idle_cash_apy": 0.04}))
    b = service.execute_backtest(_params(**base))
    eq_a = pd.Series({p.timestamp: float(p.equity) for p in a.timeseries_data})
    eq_b = pd.Series({p.timestamp: float(p.equity) for p in b.timeseries_data})
    # Gross is exactly 1.0 once the book is held (day 2+): the idle-cash
    # multiplier adds nothing after day 1's genuinely idle cash.
    ratio = eq_a / eq_b
    assert (ratio.iloc[1:] - ratio.iloc[1]).abs().max() == pytest.approx(0.0, abs=1e-7)


def test_funding_cashflow_held_short_times_three(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Realized daily funding = |held_short| * rate * 3, post-band."""
    opens, closes = engine.load_fixture(str(service.FIXTURE))
    closes = closes[["BTC-USD", "ETH-USD"]].dropna()
    idx = closes.index
    rate = 0.001

    # Constant target short: -0.30 BTC only.
    w = pd.DataFrame(0.0, index=idx, columns=closes.columns)
    w["BTC-USD"] = -0.30
    funding = pd.DataFrame(0.0, index=idx, columns=closes.columns)
    funding["BTC-USD"] = rate

    # The cashflow is recomputed from held weights in service.py; the
    # sleeve's own funding_pnl only marks the preset as funding-aware.
    funding_pnl = pd.Series(0.0, index=idx)
    monkeypatch.setattr(service, "_candidate_weights", lambda *a, **k: (w, funding_pnl))
    monkeypatch.setattr(service, "load_funding", lambda *a, **k: funding)

    kw = dict(
        strategy_sleeve="trend_long_short_fut",
        start_date=str(idx[10].date()),
        end_date=str(idx[20].date()),
        params={"rebalance_band": 0.0, "veto_neg_funding": False},
    )
    funded = service.execute_backtest(
        _params(**kw, extra_params={"include_funding_pnl": True})
    )
    plain = service.execute_backtest(
        _params(**kw, extra_params={"include_funding_pnl": False})
    )
    eq_f = pd.Series({p.timestamp: float(p.equity) for p in funded.timeseries_data})
    eq_p = pd.Series({p.timestamp: float(p.equity) for p in plain.timeseries_data})
    eq_f.index = pd.to_datetime(eq_f.index)
    eq_p.index = pd.to_datetime(eq_p.index)
    realized_cf = (1.0 + eq_f.pct_change()) / (1.0 + eq_p.pct_change()) - 1.0

    # Held weights the engine actually held each day, same run inputs.
    res = engine.run_weights(
        opens.reindex(idx),
        closes,
        w,
        CostModel(0.0, 0.0, 0.0),
        band=0.0,
        start=str(idx[10].date()),
        end=str(idx[20].date()),
    )
    held_short = res.held_weights["BTC-USD"].clip(upper=0.0)
    expected_cf = -held_short * rate * FUNDING_INTERVALS_PER_DAY
    aligned = realized_cf.reindex(expected_cf.index).fillna(0.0)
    # Day one has no previous bar for a realized return; skip it.
    aligned = aligned.iloc[1:]
    expected_cf = expected_cf.iloc[1:]
    # Tolerance is the timeseries' 2-decimal equity rounding (~1e-6), not
    # float noise: the underlying relation is exact.
    np.testing.assert_allclose(
        aligned.to_numpy() - expected_cf.to_numpy(), 0.0, atol=5e-6
    )


def test_intraday_regimes_and_gates() -> None:
    """intraday_flush_mr: regime days sum to ~1, G2/G6 populated."""
    if service.load_intraday() is None:
        pytest.skip("intraday CSV not fetched")
    res = service.execute_backtest(
        _params(
            strategy_sleeve="intraday_flush_mr",
            start_date="2022-01-01",
            end_date="2026-11-19",
            params={},
        )
    )
    compact = res.compact_summary
    assert compact["data_status"] == "ok"
    total = sum(r["days_pct"] for r in compact["oos_regimes"].values())
    assert total == pytest.approx(1.0, abs=0.02)
    assert compact["gates"]["G2_NON_UPTREND"] in ("PASS", "FAIL")
    assert compact["gates"]["G6_PLACEBO"] in ("PASS", "FAIL")


def test_combine_core_blend() -> None:
    """combine_core populates combined_core with finite corr and delta."""
    res = service.execute_backtest(
        _params(
            strategy_sleeve="funding_downtrend",
            params={},
            combine_core=True,
            core_weight=0.8,
        )
    )
    cc = res.compact_summary["combined_core"]
    assert -1.0 <= cc["oos_corr"] <= 1.0
    assert cc["core_weight"] == pytest.approx(0.8)
    assert cc["calmar_delta"] == pytest.approx(cc["oos_calmar"] - cc["core_oos_calmar"])


def test_intraday_asset_contrib_same_day_trade() -> None:
    """A round trip inside one day contributes via realized net PnL."""
    idx = pd.date_range("2024-01-01", periods=48, freq="h")
    equity = pd.Series(1.0, index=idx)
    equity.iloc[-1] = 1.02  # total return 2%
    res = engine.BacktestResult(
        equity=equity,
        weights=pd.DataFrame(0.0, index=idx, columns=["BTC-USD", "ETH-USD"]),
        turnover=pd.Series(0.0, index=idx),
        exposure=pd.Series(0.0, index=idx),
        trades=[
            {
                "date": pd.Timestamp("2024-01-02 04:00"),
                "symbol": "BTC-USD",
                "side": "BUY",
                "size": 0.01,
                "price": 100.0,
                "pnl": 0.0,
                "fee": 0.0005,
            },
            {
                "date": pd.Timestamp("2024-01-02 12:00"),
                "symbol": "BTC-USD",
                "side": "SELL",
                "size": 0.01,
                "price": 101.0,
                "pnl": 0.01,
                "fee": 0.0005,
            },
        ],
    )
    _, dcloses = engine.load_fixture(str(service.FIXTURE))
    compact = service._compact(
        _params(strategy_sleeve="intraday_flush_mr", params={}),
        res,
        opens=None,
        closes=dcloses[["BTC-USD", "ETH-USD"]].dropna(),
        combined=None,
        tier="adv2_spot",
        data_status="ok",
    )
    # Net PnL 0.009 on a 2% total return -> 45% attribution; the trade is
    # flat at every midnight weight so the daily formula would give 0.
    assert compact["asset_contrib"] == {"BTC": pytest.approx(0.45)}


def test_intraday_asset_contrib_open_position() -> None:
    """A profitable position still open at the end attributes positive."""
    idx = pd.date_range("2024-01-01", periods=48, freq="h")
    equity = pd.Series(1.0, index=idx)
    equity.iloc[-1] = 1.02
    weights = pd.DataFrame(0.0, index=idx, columns=["BTC-USD", "ETH-USD"])
    weights.loc[idx[-1], "BTC-USD"] = 0.99  # still holding ~99% of equity
    res = engine.BacktestResult(
        equity=equity,
        weights=weights,
        turnover=pd.Series(0.0, index=idx),
        exposure=weights["BTC-USD"],
        trades=[
            {
                "date": pd.Timestamp("2024-01-02 04:00"),
                "symbol": "BTC-USD",
                "side": "BUY",
                "size": 0.01,
                "price": 100.0,
                "pnl": 0.0,
                "fee": 0.0005,
            },
        ],
    )
    _, dcloses = engine.load_fixture(str(service.FIXTURE))
    compact = service._compact(
        _params(strategy_sleeve="intraday_flush_mr", params={}),
        res,
        opens=None,
        closes=dcloses[["BTC-USD", "ETH-USD"]].dropna(),
        combined=None,
        tier="adv2_spot",
        data_status="ok",
    )
    # final_mv 0.99*1.02 - cost 1.0005 = +0.0093 -> positive attribution;
    # the realized-PnL-only formula reported -0.025 for the same book.
    assert compact["asset_contrib"]["BTC"] == pytest.approx(0.465)
    assert compact["asset_contrib"]["BTC"] > 0


def test_combine_core_reuses_cache_and_propagates_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_combine_core caches core weights and lets ValueErrors through."""
    idx = pd.date_range("2024-06-01", periods=40, freq="D")
    equity = pd.Series(np.linspace(1.0, 1.1, len(idx)), index=idx)
    res = engine.BacktestResult(
        equity=equity,
        weights=pd.DataFrame(0.0, index=idx, columns=["BTC-USD"]),
        turnover=pd.Series(0.0, index=idx),
        exposure=pd.Series(0.0, index=idx),
        trades=[],
    )

    calls = 0
    real_weights = service._candidate_weights

    def counting(*a, **k):
        nonlocal calls
        calls += 1
        return real_weights(*a, **k)

    monkeypatch.setattr(service, "_candidate_weights", counting)
    cache: service._WeightsCache = {}
    p = _params()
    first = service._combine_core(p, res, cache)
    second = service._combine_core(p, res, cache)
    assert calls == 1
    assert first is not None and second == first

    def boom(*a, **k):
        raise ValueError("unexpected validation failure")

    monkeypatch.setattr(engine, "run_weights", boom)
    with pytest.raises(ValueError, match="unexpected validation failure"):
        service._combine_core(p, res, {})


def test_regime_composite_baseline_unchanged() -> None:
    """Locked-in baseline keeps its pre-PR OOS metrics."""
    res = service.execute_backtest(
        _params(
            strategy_sleeve="regime_composite",
            start_date="2018-04-01",
            end_date="2026-11-19",
            params={
                "rule_set": "50_200",
                "vol_target": 0.40,
                "rebalance_band": 0.20,
                "mixed_mode": "dip",
                "downtrend_mode": "cash",
                "idle_cash_apy": 0.0,
            },
        )
    )
    oos = res.compact_summary["splits"]["oos_2022_plus"]
    # Values measured on main before this PR (2026-11-30).
    assert oos["cagr"] == pytest.approx(0.212116, abs=1e-4)
    assert oos["sharpe"] == pytest.approx(1.089334, abs=1e-3)
    assert oos["max_dd"] == pytest.approx(-0.221872, abs=1e-4)


def test_candidate_rejects_unknown_or_empty_asset_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opens, closes = _flat_fixture()
    monkeypatch.setattr(engine, "load_fixture", lambda *a, **k: (opens, closes))
    monkeypatch.setattr(service, "load_funding", lambda *a, **k: pd.DataFrame())

    with pytest.raises(ValueError, match="none of the requested assets"):
        service.execute_backtest(
            _params(
                strategy_sleeve="regime_composite",
                asset_universe=["SOL-USD"],
                start_date="2024-01-01",
                end_date="2024-01-30",
            )
        )

    with pytest.raises(ValueError, match="no price data between"):
        service.execute_backtest(
            _params(
                strategy_sleeve="regime_composite",
                start_date="2025-01-01",
                end_date="2025-01-30",
            )
        )


def _hourly_bars(
    start: str = "2024-01-01", periods: int = 96, price: float = 100.0
) -> pd.DataFrame:
    idx = pd.date_range(start, periods=periods, freq="h")
    close = pd.Series(price, index=idx)
    return pd.DataFrame(
        {"open": close, "high": close * 1.001, "low": close * 0.999, "close": close},
        index=idx,
    )


def _patch_intraday_inputs(
    monkeypatch: pytest.MonkeyPatch, intraday: dict[str, pd.DataFrame]
) -> None:
    opens, closes = _flat_fixture()
    monkeypatch.setattr(engine, "load_fixture", lambda *a, **k: (opens, closes))
    monkeypatch.setattr(service, "load_intraday", lambda *a, **k: intraday)
    monkeypatch.setattr(service, "load_funding", lambda *a, **k: pd.DataFrame())
    monkeypatch.setattr(service, "load_factors", lambda *a, **k: pd.DataFrame())


def test_candidate_reports_empty_intraday_bars(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    empty = _hourly_bars().iloc[0:0]
    _patch_intraday_inputs(monkeypatch, {"BTC-USD": empty})
    missing = service.execute_backtest(
        _params(
            strategy_sleeve="intraday_flush_mr",
            start_date="2024-01-01",
            end_date="2024-01-04",
        )
    )
    assert missing.compact_summary["data_status"] == "missing"
    assert "no intraday bars between" in missing.compact_summary["message"]


def test_candidate_intraday_regime_filter_validation_and_gate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_intraday_inputs(monkeypatch, {"BTC-USD": _hourly_bars(periods=240)})
    base = dict(
        strategy_sleeve="intraday_flush_perp",
        asset_universe=["BTC-USD"],
        start_date="2024-01-01",
        end_date="2024-01-10",
    )

    with pytest.raises(ValueError, match="unknown regime_filter"):
        service.execute_backtest(
            _params(**base, extra_params={"regime_filter": "euphoria"})
        )

    gated = service.execute_backtest(
        _params(**base, extra_params={"regime_filter": "mixed"})
    )
    assert gated.compact_summary["data_status"] == "ok"


def test_coinbase_premium_requires_coinbase_columns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opens, closes = _flat_fixture()
    monkeypatch.setattr(engine, "load_fixture", lambda *a, **k: (opens, closes))
    monkeypatch.setattr(service, "load_factors", lambda *a, **k: None)

    missing = service.execute_backtest(
        _params(
            strategy_sleeve="coinbase_premium",
            start_date="2024-01-01",
            end_date="2024-01-30",
        )
    )
    assert missing.compact_summary["data_status"] == "missing"
    assert "external_factors" in missing.compact_summary["message"]

    monkeypatch.setattr(service, "load_factors", lambda *a, **k: pd.DataFrame())
    missing = service.execute_backtest(
        _params(
            strategy_sleeve="coinbase_premium",
            start_date="2024-01-01",
            end_date="2024-01-30",
        )
    )
    assert missing.compact_summary["data_status"] == "missing"
    assert "has no Coinbase closes" in missing.compact_summary["message"]


def test_primary_asset_must_have_prices_inside_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    idx = pd.date_range("2024-01-01", periods=45, freq="D")
    opens = pd.DataFrame(
        {
            "BTC-USD": [float("nan")] * 40 + [100.0] * 5,
            "ETH-USD": 50.0,
        },
        index=idx,
    )
    closes = opens.copy()
    monkeypatch.setattr(engine, "load_fixture", lambda *a, **k: (opens, closes))
    with pytest.raises(ValueError, match="no price data for BTC-USD"):
        service.execute_backtest(
            _params(start_date="2024-01-01", end_date="2024-01-30")
        )


def test_ping_pong_accepts_trend_alpha(monkeypatch: pytest.MonkeyPatch) -> None:
    opens, closes = _flat_fixture(days=60)
    monkeypatch.setattr(
        service,
        "_load_fixture_ohlc",
        lambda *a, **k: (opens, opens, opens, closes),
    )

    res = service.execute_backtest(
        _params(
            start_date="2024-01-10",
            end_date="2024-02-20",
            strategy_sleeve="ping_pong_subsidy",
            extra_params={"alpha_sleeve": "trend_momentum"},
        )
    )
    assert res.timeseries_data
    assert res.summary_metrics is not None


def test_service_small_input_parsers_and_degenerate_helpers() -> None:
    idx = pd.date_range("2024-01-01", periods=30, freq="h")
    close = pd.Series(100.0, index=idx)
    one_hour = pd.DataFrame(
        {"open": close, "high": close, "low": close, "close": close}
    )
    four_hour = service._resample({"BTC-USD": one_hour}, "4h")["BTC-USD"]
    assert len(four_hour) == 8
    assert service._resample({"BTC-USD": one_hour}, "1h")["BTC-USD"].equals(one_hour)

    assert service._regime_tuple(["mixed", "downtrend"]) == ("mixed", "downtrend")
    with pytest.raises(ValueError, match="unknown candidate sleeve"):
        service._candidate_weights(
            "not_a_candidate", {}, pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
        )

    empty = pd.Series(dtype=float)
    assert service._single_cycle_table(
        empty, empty, {}, end="2024-01-31", symbol="BTC-USD"
    ).empty
    tiny = pd.Series([1.0], index=pd.date_range("2024-01-01", periods=1, freq="D"))
    assert service.options_gate_placebo(tiny, tiny.astype(bool), 7) == 1.0
    assert service.placebo_pvalue(pd.Series(dtype=float), pd.DataFrame()) == 1.0

    result = engine.BacktestResult(
        equity=tiny,
        weights=pd.DataFrame(),
        turnover=pd.Series(dtype=float),
        exposure=pd.Series(dtype=float),
        trades=[],
    )
    assert service._nav_only(result) is result
    assert service._options_tail_metrics(tiny) == {
        "sortino": 0.0,
        "skewness": 0.0,
        "cvar_99": 0.0,
    }


def test_net_of_fee_trade_returns_handles_zero_unmatched_and_first_fill() -> None:
    day1 = pd.Timestamp("2024-01-01")
    day2 = pd.Timestamp("2024-01-02")
    trades = [
        {
            "date": day1,
            "symbol": "BTC-USD",
            "side": "SELL",
            "size": 0.0,
            "price": 100.0,
            "pnl": 1.0,
            "fee": 0.1,
            "closing": True,
        },
        {
            "date": day1,
            "symbol": "BTC-USD",
            "side": "BUY",
            "size": 1.0,
            "price": 100.0,
            "pnl": 0.0,
            "fee": 0.01,
            "closing": False,
        },
        {
            "date": day1,
            "symbol": "ETH-USD",
            "side": "SELL",
            "size": 0.5,
            "price": 50.0,
            "pnl": 0.03,
            "fee": 0.01,
            "closing": True,
        },
    ]
    nav = pd.Series([1.0, 2.0], index=[day1, day2])

    out = service._net_of_fee_trade_returns(trades, nav.shift(1), nav, "2024-01-01")

    assert out == pytest.approx([0.02])


def _options_candidate_inputs(
    sleeve: str = "vol_vrp_condor",
) -> tuple[
    BacktestParams,
    dict[str, object],
    pd.DataFrame,
    dict[str, pd.DataFrame] | None,
    pd.DataFrame | None,
    pd.DataFrame | None,
    list[str],
    str,
    CostModel,
    service._WeightsCache | None,
]:
    idx = pd.date_range("2021-01-01", periods=150, freq="D")
    closes = pd.DataFrame({"BTC-USD": 100.0}, index=idx)
    hidx = pd.date_range("2021-03-01", periods=24, freq="h")
    close = pd.Series(100.0, index=hidx)
    intraday = {
        "BTC-USD": pd.DataFrame(
            {"open": close, "high": close, "low": close, "close": close}
        )
    }
    vol_index = pd.DataFrame(
        {"BTC-USD_dvol_close": 0.5, "BTC-USD_dvol_30d": 0.5, "BTC-USD_dvol_7d": 0.5},
        index=idx,
    )
    params = _params(
        strategy_sleeve=sleeve,
        asset_universe=["BTC-USD"],
        start_date="2021-04-01",
        end_date="2021-05-01",
    )
    return (
        params,
        CANDIDATE_PRESETS[sleeve]["defaults"].copy(),
        closes,
        intraday,
        vol_index,
        pd.DataFrame(),
        ["BTC-USD"],
        "adv2_spot",
        CostModel(0.0, 0.0, 0.0),
        None,
    )


def test_options_candidate_missing_input_guards() -> None:
    args = list(_options_candidate_inputs())
    args[3] = None
    args[4] = None
    missing = service._execute_options_candidate(*args)
    assert "intraday or vol_index data is missing" in missing.compact_summary["message"]

    args = list(_options_candidate_inputs())
    args[3] = {"ETH-USD": _hourly_bars()}
    missing = service._execute_options_candidate(*args)
    assert "intraday has no bars for BTC-USD" in missing.compact_summary["message"]

    args = list(_options_candidate_inputs())
    args[4] = pd.DataFrame(index=args[2].index)
    missing = service._execute_options_candidate(*args)
    assert "vol_index has no BTC-USD_dvol_close" in missing.compact_summary["message"]

    args = list(_options_candidate_inputs())
    args[0] = _params(
        strategy_sleeve="vol_vrp_condor",
        asset_universe=["BTC-USD"],
        start_date="2021-01-01",
        end_date="2021-03-01",
    )
    with pytest.raises(ValueError, match="no options data between"):
        service._execute_options_candidate(*args)

    funding_args = list(_options_candidate_inputs("vol_funding_call_debit"))
    missing = service._execute_options_candidate(*funding_args)
    assert "funding has no BTC-USD column" in missing.compact_summary["message"]

    missing = service._execute_options_candidate(*_options_candidate_inputs())
    assert "no US-session marks" in missing.compact_summary["message"]


def test_combine_core_degenerate_inputs_return_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    empty_index = pd.DatetimeIndex([], freq="D")
    empty_result = engine.BacktestResult(
        equity=pd.Series(dtype=float, index=empty_index),
        weights=pd.DataFrame(),
        turnover=pd.Series(dtype=float),
        exposure=pd.Series(dtype=float),
        trades=[],
    )
    assert service._combine_core(_params(), empty_result, {}) is None

    idx = pd.date_range("2024-01-01", periods=5, freq="D")
    result = engine.BacktestResult(
        equity=pd.Series(1.0, index=idx),
        weights=pd.DataFrame(index=idx),
        turnover=pd.Series(0.0, index=idx),
        exposure=pd.Series(0.0, index=idx),
        trades=[],
    )

    no_core = pd.DataFrame({"SOL-USD": 10.0}, index=idx)
    monkeypatch.setattr(engine, "load_fixture", lambda *a, **k: (no_core, no_core))
    assert service._combine_core(_params(), result, {}) is None

    nan_core = pd.DataFrame(
        {"BTC-USD": float("nan"), "ETH-USD": float("nan")}, index=idx
    )
    monkeypatch.setattr(engine, "load_fixture", lambda *a, **k: (nan_core, nan_core))
    assert service._combine_core(_params(), result, {}) is None

    later_idx = pd.date_range("2025-01-01", periods=5, freq="D")
    later = pd.DataFrame({"BTC-USD": 100.0, "ETH-USD": 50.0}, index=later_idx)
    monkeypatch.setattr(engine, "load_fixture", lambda *a, **k: (later, later))
    assert service._combine_core(_params(), result, {}) is None


def test_candidate_reports_missing_intraday_input(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(service, "load_intraday", lambda *a, **k: None)
    missing = service.execute_backtest(
        _params(
            strategy_sleeve="intraday_session_flow",
            start_date="2024-01-01",
            end_date="2024-01-30",
        )
    )
    assert missing.compact_summary["data_status"] == "missing"
    assert "intraday" in missing.compact_summary["message"]


def test_compact_skips_price_column_absent_from_result_weights() -> None:
    idx = pd.date_range("2022-01-01", periods=60, freq="D")
    closes = pd.DataFrame({"BTC-USD": 100.0, "ETH-USD": 50.0}, index=idx)
    result = engine.BacktestResult(
        equity=pd.Series(1.0, index=idx),
        weights=pd.DataFrame({"BTC-USD": 0.0}, index=idx),
        turnover=pd.Series(0.0, index=idx),
        exposure=pd.Series(0.0, index=idx),
        trades=[],
    )

    compact = service._compact(
        _params(strategy_sleeve="regime_composite"),
        result,
        opens=closes,
        closes=closes,
        combined=None,
        tier="adv2_spot",
        data_status="ok",
    )

    assert compact["asset_contrib"] == {"BTC": 0.0}


def test_session_flow_placebo_is_info_with_insufficient_oos_bars() -> None:
    idx = pd.date_range("2022-01-03 13:00", periods=10, freq="h")
    close = pd.Series(100.0, index=idx)
    frame = pd.DataFrame({"open": close, "high": close, "low": close, "close": close})
    weights = pd.DataFrame({"BTC-USD": 0.5}, index=idx)
    result = engine.BacktestResult(
        equity=pd.Series(1.0, index=idx),
        weights=weights,
        turnover=pd.Series(0.0, index=idx),
        exposure=weights["BTC-USD"],
        trades=[],
        held_weights=weights,
    )

    compact = service._compact(
        _params(strategy_sleeve="intraday_session_flow"),
        result,
        opens=None,
        closes=None,
        combined=None,
        tier="adv2_spot",
        data_status="ok",
        intraday_bars={"BTC-USD": frame},
    )

    assert compact["gates"]["G6_PLACEBO"] == "INFO"


def _core_blend_inputs(
    idx: pd.DatetimeIndex, equity_values: float = 1.0
) -> engine.BacktestResult:
    return engine.BacktestResult(
        equity=pd.Series(equity_values, index=idx),
        weights=pd.DataFrame({"BTC-USD": 0.0}, index=idx),
        turnover=pd.Series(0.0, index=idx),
        exposure=pd.Series(0.0, index=idx),
        trades=[],
    )


def test_combine_core_empty_or_unaligned_curves_return_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    idx = pd.date_range("2021-01-01", periods=10, freq="D")
    opens = pd.DataFrame({"BTC-USD": 100.0, "ETH-USD": 50.0}, index=idx)
    closes = opens.copy()
    monkeypatch.setattr(engine, "load_fixture", lambda *a, **k: (opens, closes))
    monkeypatch.setattr(
        service,
        "_candidate_weights",
        lambda *a, **k: (pd.DataFrame(0.0, index=idx, columns=closes.columns), None),
    )

    pre_oos = service._combine_core(_params(), _core_blend_inputs(idx), {})
    assert pre_oos is None

    idx_oos = pd.date_range("2021-12-20", periods=30, freq="D")
    opens_oos = pd.DataFrame({"BTC-USD": 100.0, "ETH-USD": 50.0}, index=idx_oos)
    monkeypatch.setattr(
        engine, "load_fixture", lambda *a, **k: (opens_oos, opens_oos.copy())
    )
    monkeypatch.setattr(
        service,
        "_candidate_weights",
        lambda *a, **k: (
            pd.DataFrame(0.0, index=idx_oos, columns=opens_oos.columns),
            None,
        ),
    )
    nan_result = _core_blend_inputs(idx_oos, float("nan"))
    assert service._combine_core(_params(), nan_result, {}) is None

    empty_idx = pd.DatetimeIndex([], freq="D")
    empty_core = engine.BacktestResult(
        equity=pd.Series(dtype=float, index=empty_idx),
        weights=pd.DataFrame(),
        turnover=pd.Series(dtype=float),
        exposure=pd.Series(dtype=float),
        trades=[],
    )
    monkeypatch.setattr(engine, "run_weights", lambda *a, **k: empty_core)
    assert service._combine_core(_params(), _core_blend_inputs(idx_oos), {}) is None


def test_options_compact_allocates_residual_and_flags_high_is_sharpe() -> None:
    idx = pd.date_range("2024-01-01", periods=40, freq="D")
    equity = pd.Series([1.0 + 0.1 * i / 39 for i in range(40)], index=idx)
    weights = pd.DataFrame({"BTC-USD": 0.0, "ETH-USD": 0.0}, index=idx)
    weights.iloc[-1] = [0.5, 0.0]
    trades = [
        {
            "date": idx[0],
            "symbol": "BTC-USD",
            "side": "SELL",
            "size": 1.0,
            "price": 100.0,
            "pnl": 0.02,
            "fee": 0.0,
            "closing": True,
        },
        {
            "date": idx[0],
            "symbol": "ETH-USD",
            "side": "SELL",
            "size": 1.0,
            "price": 50.0,
            "pnl": -0.02,
            "fee": 0.0,
            "closing": True,
        },
    ]
    result = engine.BacktestResult(
        equity=equity,
        weights=weights,
        turnover=pd.Series(0.0, index=idx),
        exposure=pd.Series(0.0, index=idx),
        trades=trades,
        nav_equity=equity,
    )
    split = {
        "cagr": 0.0,
        "sharpe": 4.0,
        "max_dd": 0.0,
        "top5_pnl_share": 0.0,
        "trades_per_mo": 0.0,
    }
    payload = {
        "splits": {
            "is_2021_2023": split.copy(),
            "oos_2024_plus": split.copy(),
            "full": split.copy(),
        },
        "metrics": {
            "stress_2x_oos_cagr": 0.0,
            "p_gate": 1.0,
            "unconditional_oos_calmar": 0.0,
        },
        "gated_oos_calmar": 0.0,
    }

    compact = service._compact(
        _params(strategy_sleeve="vol_vrp_condor"),
        result,
        opens=None,
        closes=None,
        combined=None,
        tier="adv2_spot",
        data_status="ok",
        options_payload=payload,
    )

    assert compact["asset_contrib"] == {"BTC": 1.2, "ETH": -0.2}
    assert "IS_SHARPE_GT_3" in compact["overfit_warnings"]


def test_load_intraday_primary_wins_over_alt_duplicate(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    primary = tmp_path / "primary.csv"
    alt = tmp_path / "alt.csv"
    primary.write_text(
        "timestamp,BTC-USD_open,BTC-USD_high,BTC-USD_low,BTC-USD_close\n"
        "2024-01-01 00:00:00,100,101,99,100\n"
    )
    alt.write_text(
        "timestamp,BTC-USD_open,BTC-USD_high,BTC-USD_low,BTC-USD_close,"
        "ETH-USD_open,ETH-USD_high,ETH-USD_low,ETH-USD_close\n"
        "2024-01-01 00:00:00,200,201,199,200,50,51,49,50\n"
    )
    monkeypatch.setattr(service, "INTRADAY_CSV", primary)
    monkeypatch.setattr(service, "ALT_INTRADAY_CSV", alt)

    out = service.load_intraday(primary)

    assert out is not None
    assert out["BTC-USD"]["close"].iloc[0] == 100.0
    assert out["ETH-USD"]["close"].iloc[0] == 50.0


def test_net_of_fee_trade_returns_skips_nonpositive_nav() -> None:
    day = pd.Timestamp("2024-01-02")
    trades = [
        {
            "date": day,
            "symbol": "BTC-USD",
            "side": "SELL",
            "size": 1.0,
            "price": 100.0,
            "pnl": 1.0,
            "fee": 0.0,
            "closing": True,
        }
    ]
    zero_nav = pd.Series([0.0], index=[day])

    assert (
        service._net_of_fee_trade_returns(trades, zero_nav, zero_nav, "2024-01-01")
        == []
    )


def test_compact_single_bar_equity_has_no_asset_attribution() -> None:
    idx = pd.date_range("2024-01-01", periods=1, freq="D")
    result = engine.BacktestResult(
        equity=pd.Series([1.0], index=idx),
        weights=pd.DataFrame({"BTC-USD": [0.0]}, index=idx),
        turnover=pd.Series([0.0], index=idx),
        exposure=pd.Series([0.0], index=idx),
        trades=[],
    )

    compact = service._compact(
        _params(strategy_sleeve="regime_composite"),
        result,
        opens=None,
        closes=None,
        combined=None,
        tier="adv2_spot",
        data_status="ok",
    )

    assert compact["asset_contrib"] == {}


def test_funding_cashflow_ignores_short_symbol_missing_funding_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opens, closes = _flat_fixture()
    idx = closes.index
    weights = pd.DataFrame({"BTC-USD": -0.2, "ETH-USD": -0.2}, index=idx)
    funding = pd.DataFrame({"BTC-USD": 0.001}, index=idx)
    funding_pnl = pd.Series(0.0, index=idx)
    monkeypatch.setattr(engine, "load_fixture", lambda *a, **k: (opens, closes))
    monkeypatch.setattr(
        service, "_candidate_weights", lambda *a, **k: (weights, funding_pnl)
    )
    monkeypatch.setattr(service, "load_funding", lambda *a, **k: funding)

    result = service.execute_backtest(
        _params(
            strategy_sleeve="trend_long_short_fut",
            start_date="2024-01-01",
            end_date="2024-01-30",
            params={
                "rebalance_band": 0.0,
                "veto_neg_funding": False,
                "include_funding_pnl": True,
            },
        )
    )

    assert result.compact_summary["data_status"] == "ok"
