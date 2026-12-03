"""P2.1: gross exposure, funding cashflow scale, intraday gates, core blend."""

import numpy as np
import pandas as pd
import pytest

from trader.api.schemas import BacktestParams
from trader.backtest import engine, service
from trader.backtest.costs import CostModel
from trader.backtest.sleeves import FUNDING_INTERVALS_PER_DAY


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
