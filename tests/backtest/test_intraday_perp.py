"""P2.7: bidirectional intraday flush/squeeze perp sleeve."""

import pandas as pd
import pytest

from trader.api.schemas import BacktestParams
from trader.backtest import engine, service
from trader.backtest.costs import CostModel

COST = CostModel(maker_fee=0.00055, taker_fee=0.0007, slippage=0.0001)


def _flat_bars(n: int = 200, close: float = 100.0) -> pd.DataFrame:
    """Flat OHLC frame with tiny wicks: no fills by itself."""
    idx = pd.date_range("2024-01-01", periods=n, freq="4h")
    c = pd.Series(close, index=idx)
    return pd.DataFrame(
        {
            "open": c,
            "high": c * 1.001,
            "low": c * 0.999,
            "close": c,
        },
        index=idx,
    )


def _run(bars: dict[str, pd.DataFrame], **kw) -> engine.BacktestResult:
    defaults = dict(
        atr_period=5,
        entry_atr_mult=1.0,
        target_atr_mult=0.5,
        stop_atr_mult=1.0,
        max_hold_bars=6,
        crash_veto_24h=-0.99,
        pump_veto_24h=0.99,
        bars_per_day=6,
    )
    defaults.update(kw)
    return engine.run_intraday_flush_perp(bars, COST, **defaults)


def test_intrabar_stop_beats_tp() -> None:
    """A bar touching both stop and TP exits at the stop (taker)."""
    bars = {"BTC-USD": _flat_bars()}
    frame = bars["BTC-USD"]
    idx = frame.index
    # ATR warms up on flat bars (~0.002 * close). Drop the close so the
    # long limit sits just under it, then print one bar whose low crosses
    # the stop while its high also crosses the TP.
    entry_i = 30
    prev_close = frame["close"].iloc[entry_i - 1]
    atr = 0.002 * prev_close  # flat-bar ATR ~= 0.002 * close
    limit = prev_close - 1.0 * atr
    frame.loc[idx[entry_i], "low"] = limit * 0.90  # below limit and stop
    frame.loc[idx[entry_i], "high"] = limit + 1.5 * atr  # above TP too
    frame.loc[idx[entry_i], "close"] = limit

    res = _run(bars)
    sells = [t for t in res.trades if t["side"] == "SELL"]
    assert len(sells) == 1
    stop_price = limit - 1.0 * atr
    assert sells[0]["price"] == pytest.approx(stop_price)
    assert sells[0]["pnl"] < 0
    # Taker exit: fee = notional * (taker_fee + slippage).
    assert sells[0]["fee"] == pytest.approx(
        sells[0]["size"] * stop_price * (COST.taker_fee + COST.slippage)
    )


def test_short_squeeze_tp_and_funding() -> None:
    """Short squeeze fill + TP exit: positive PnL and funding credit."""
    n = 200
    frame = _flat_bars(n, close=100.0)
    idx = frame.index
    entry_i = 30
    atr = 0.002 * 100.0
    short_limit = 100.0 + 1.0 * atr
    tp = short_limit - 0.5 * atr
    # Bar prints a high that trades through the short limit but stays
    # under the stop (short_limit + 1.0 * ATR ~= 100.4).
    frame.loc[idx[entry_i], "high"] = short_limit + 0.5 * atr
    # Next bar dips through the TP (100.1*(1-tt) ~= 100.05) but stays
    # above the long limit (~99.8) and below the stop.
    frame.loc[idx[entry_i + 1], "low"] = 100.0
    frame.loc[idx[entry_i + 1], "high"] = 100.05
    frame.loc[idx[entry_i + 1], "close"] = 100.0

    # Positive funding: shorts receive it.
    fidx = pd.date_range("2023-12-01", periods=90, freq="D")
    funding = pd.DataFrame({"BTC-USD": 0.001}, index=fidx)

    res = _run({"BTC-USD": frame}, funding_daily=funding)
    buys = [t for t in res.trades if t["side"] == "BUY"]
    assert len(buys) == 1  # short cover at the TP
    assert buys[0]["pnl"] > 0
    assert buys[0]["price"] == pytest.approx(tp)
    # Maker exit fee on the cover.
    assert buys[0]["fee"] == pytest.approx(
        buys[0]["size"] * buys[0]["price"] * COST.maker_fee
    )
    # Funding credit check: same run without funding ends lower.
    res_no = _run({"BTC-USD": frame})
    assert res.equity.iloc[-1] > res_no.equity.iloc[-1]


def test_causality() -> None:
    """Mutating bars after t leaves equity[:t] and trades <= t identical."""
    base = _flat_bars(120, close=100.0)
    idx = base.index
    base.loc[idx[40], "low"] = 95.0  # a long flush
    base.loc[idx[42], "high"] = 101.0  # TP lift
    base.loc[idx[45], "high"] = 103.0  # a short squeeze
    base.loc[idx[48], "low"] = 97.0

    res1 = _run({"BTC-USD": base.copy()})
    t = 60
    mut = base.copy()
    mut.loc[idx[t + 1] :, :] *= 5.0
    res2 = _run({"BTC-USD": mut})

    pd.testing.assert_series_equal(res1.equity.iloc[: t + 1], res2.equity.iloc[: t + 1])
    tr1 = [x for x in res1.trades if x["date"] <= idx[t]]
    tr2 = [x for x in res2.trades if x["date"] <= idx[t]]
    assert tr1 == tr2


def test_end_to_end() -> None:
    if service.load_intraday() is None or service.load_funding() is None:
        pytest.skip("intraday/funding CSVs absent")
    result = service.execute_backtest(
        BacktestParams(
            strategy_sleeve="intraday_flush_perp",
            asset_universe=["BTC-USD", "ETH-USD"],
            start_date="2021-01-01",
            end_date="2024-12-31",
            fee_tier="adv2_fut",
            execution_mode="mixed",
            combine_core=True,
        )
    )
    c = result.compact_summary
    assert c is not None
    assert c["data_status"] == "ok"
    assert set(c["gates"]) == {
        "G1_OOS_SHARPE",
        "G2_NON_UPTREND",
        "G3_DD_LIMIT",
        "G4_ADV1_SURVIVAL",
        "G5_CADENCE",
        "G6_PLACEBO",
        "G7_DSR",
    }
    assert "combined_core" in c


def test_winning_short_counts_in_stats() -> None:
    """A winning short cover scores win_rate and avg_trade_bps, not 0."""
    frame = _flat_bars(200, close=100.0)
    idx = frame.index
    entry_i = 30
    atr = 0.002 * 100.0
    short_limit = 100.0 + 1.0 * atr
    frame.loc[idx[entry_i], "high"] = short_limit + 0.5 * atr
    frame.loc[idx[entry_i + 1], "low"] = 100.0
    frame.loc[idx[entry_i + 1], "high"] = 100.05
    frame.loc[idx[entry_i + 1], "close"] = 100.0

    res = _run({"BTC-USD": frame})
    stats = service._split_stats(res, 1.0, None, None)
    assert stats["win_rate"] == 1.0
    assert stats["avg_trade_bps"] > 0


def test_allow_short_string_false() -> None:
    """The UI sends "false" as a string; it must disable shorts."""
    if service.load_intraday() is None or service.load_funding() is None:
        pytest.skip("intraday/funding CSVs absent")
    result = service.execute_backtest(
        BacktestParams(
            strategy_sleeve="intraday_flush_perp",
            asset_universe=["BTC-USD"],
            start_date="2021-01-01",
            end_date="2024-12-31",
            include_series=True,
            params={"allow_short": "false"},
        )
    )
    # Short entries are the only SELL fills that open a position (pnl 0).
    short_entries = [t for t in result.trade_log if t.side == "SELL" and t.pnl == 0]
    assert short_entries == []


def test_dual_touch_fills_long_when_short_disabled() -> None:
    """A disabled short order cannot block the long on a dual-touch bar."""
    frame = _flat_bars(120, close=100.0)
    idx = frame.index
    entry_i = 30
    atr = 0.002 * 100.0
    # Wide bar: crosses both the long limit (99.8) and the short limit
    # (100.2), plus the long stop (99.6).
    frame.loc[idx[entry_i], "low"] = 100.0 - 3 * atr
    frame.loc[idx[entry_i], "high"] = 100.0 + 3 * atr

    res = _run({"BTC-USD": frame}, allow_short=False)
    entries = [t for t in res.trades if t["side"] == "BUY"]
    assert len(entries) == 1
    assert entries[0]["side"] == "BUY"

    # Same bar with shorts enabled: both eligible orders touch, skip.
    res_both = _run({"BTC-USD": frame})
    assert [t for t in res_both.trades if t["date"] == idx[entry_i]] == []


def test_funding_present_but_missing_dates_is_flat() -> None:
    """Funding frame without the bar's date contributes zero, not a crash."""
    frame = _flat_bars(200, close=100.0)
    idx = frame.index
    entry_i = 30
    atr = 0.002 * 100.0
    short_limit = 100.0 + 1.0 * atr
    frame.loc[idx[entry_i], "high"] = short_limit + 0.5 * atr
    frame.loc[idx[entry_i + 1], "low"] = 100.0
    frame.loc[idx[entry_i + 1], "high"] = 100.05
    frame.loc[idx[entry_i + 1], "close"] = 100.0

    # A funding frame whose only row is nowhere near the bar dates.
    funding = pd.DataFrame({"BTC-USD": [0.001]}, index=pd.DatetimeIndex(["1999-01-01"]))
    res = _run({"BTC-USD": frame}, funding_daily=funding)
    res_no = _run({"BTC-USD": frame})
    pd.testing.assert_series_equal(res.equity, res_no.equity)


def test_simultaneous_long_entries_stop_when_cash_is_exhausted() -> None:
    """With max_weight uncapped the first flush fill drains cash; the rest
    of the same-bar entries are skipped instead of going negative."""

    def triggered() -> pd.DataFrame:
        frame = _flat_bars(120, close=100.0)
        # Long flush that fills the resting limit (99.8*(1-tt) ~= 99.75)
        # but stays above the stop (99.6), so positions survive the bar.
        frame.loc[frame.index[30], "low"] = 99.7
        return frame

    bars = {f"A{i}-USD": triggered() for i in range(4)}
    res = _run(bars, max_weight=4.0)
    entries = [t for t in res.trades if t["side"] == "BUY"]
    assert len(entries) == 1
    assert len({t["symbol"] for t in entries}) == 1
