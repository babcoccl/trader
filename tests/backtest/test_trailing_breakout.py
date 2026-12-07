"""P2.12b: Causal ATR trailing-stop & vol-targeted breakout tests."""

import pandas as pd
import pytest

from trader.backtest import engine
from trader.backtest.costs import CostModel

COST = CostModel(maker_fee=0.00055, taker_fee=0.0007, slippage=0.0001)


def _flat_4h(
    periods: int = 35,
    price: float = 100.0,
    half_range: float = 0.5,
    start: str = "2024-01-01",
) -> pd.DataFrame:
    """Flat 4h bars with steady 2*half_range ATR."""
    idx = pd.date_range(start, periods=periods, freq="4h")
    return pd.DataFrame(
        {
            "open": price,
            "high": price + half_range,
            "low": price - half_range,
            "close": price,
        },
        index=idx,
    )


def test_trailing_stop_captures_rally_past_fixed_tp_and_exits_on_reversal() -> None:
    """Trailing-stop rides a +8 ATR rally past 2.0 ATR TP and exits on reversal."""
    df = _flat_4h(35, price=100.0, half_range=0.5)
    # Bar 20: close_confirm breakout above 100 + 2.5*1.0 = 102.5.
    df.iloc[20] = [100.0, 103.5, 100.0, 103.0]
    # Bars 21-23: strong rally well past fixed_tp=105.0, never hitting trailed stop.
    df.iloc[21] = [103.0, 106.0, 102.8, 105.5]
    df.iloc[22] = [105.5, 109.0, 105.0, 108.5]
    df.iloc[23] = [108.5, 112.0, 108.0, 111.5]
    # Bar 24: reversal drops to 105.0, crossing the stop ratcheted at bar 23.
    df.iloc[24] = [111.5, 111.6, 105.0, 106.0]

    res_fixed = engine.run_intraday_vol_breakout_perp(
        {"ETH-USD": df},
        COST,
        entry_mode="close_confirm",
        exit_mode="fixed_tp",
        allow_short=False,
        target_atr_mult=2.0,
        stop_atr_mult=1.0,
        max_hold_bars=12,
        entry_slippage_bps=0.0,
    )
    res_trail = engine.run_intraday_vol_breakout_perp(
        {"ETH-USD": df},
        COST,
        entry_mode="close_confirm",
        exit_mode="trailing_stop",
        allow_short=False,
        target_atr_mult=2.0,
        stop_atr_mult=1.0,
        trail_atr_mult=1.5,
        max_hold_bars=12,
        entry_slippage_bps=0.0,
    )

    fixed_exit = next(t for t in res_fixed.trades if t["closing"])
    trail_exit = next(t for t in res_trail.trades if t["closing"])

    assert fixed_exit["date"] == df.index[21]
    assert trail_exit["date"] == df.index[24]
    assert trail_exit["price"] > fixed_exit["price"]
    assert trail_exit["pnl"] > fixed_exit["pnl"]
    # Exact close-trailed stop: bar 23 close (111.5) - 1.5 * atr_23.
    atr_23 = float(engine._atr(df, 14).iloc[23])
    expected_stop = 111.5 - 1.5 * atr_23
    assert trail_exit["price"] == pytest.approx(expected_stop)


def test_trailing_stop_never_ratchets_backward_or_self_stops_on_high_bar() -> None:
    """Stop never moves down on a lower close and never self-stops on bar i."""
    df = _flat_4h(35, price=100.0, half_range=0.5)
    # Bar 20: close_confirm entry at 103.0 -> initial stop = 102.0.
    df.iloc[20] = [100.0, 103.5, 100.0, 103.0]
    # Bar 21: rallies to close 106.0 (low 102.5 > 102.0); end-of-bar ratchet raises
    # stop without retroactively stopping out bar 21's own low.
    df.iloc[21] = [103.0, 106.5, 102.5, 106.0]
    # Bar 22: lower close (104.5) with low staying above bar-21 trailed stop (~104.0).
    df.iloc[22] = [106.0, 106.1, 104.4, 104.5]
    # Bar 23: drops to 103.5 -> exits at bar-21 stop (not a lowered bar-22 stop).
    df.iloc[23] = [104.5, 104.6, 103.5, 103.6]

    res = engine.run_intraday_vol_breakout_perp(
        {"ETH-USD": df},
        COST,
        entry_mode="close_confirm",
        exit_mode="trailing_stop",
        allow_short=False,
        stop_atr_mult=1.0,
        trail_atr_mult=1.5,
        max_hold_bars=12,
        entry_slippage_bps=0.0,
    )
    atr_21 = float(engine._atr(df, 14).iloc[21])
    stop_after_21 = 106.0 - 1.5 * atr_21

    exits = [t for t in res.trades if t["closing"]]
    assert len(exits) >= 1
    assert exits[0]["date"] == df.index[23]
    assert exits[0]["price"] == pytest.approx(stop_after_21)


def test_stop_fill_never_beats_bar_open_on_gap_through() -> None:
    """Gap-through stop fills execute at bar['open'], never better."""
    # Long case: gap down below trailed stop.
    df_long = _flat_4h(35, price=100.0, half_range=0.5)
    df_long.iloc[20] = [100.0, 103.5, 100.0, 103.0]
    df_long.iloc[21] = [103.0, 108.5, 102.8, 108.0]  # ratchets stop to ~105.9
    df_long.iloc[22] = [100.0, 100.5, 99.0, 99.5]  # gaps down to open=100.0
    res_long = engine.run_intraday_vol_breakout_perp(
        {"ETH-USD": df_long},
        COST,
        entry_mode="close_confirm",
        exit_mode="trailing_stop",
        allow_short=False,
        stop_atr_mult=1.0,
        trail_atr_mult=1.5,
        max_hold_bars=12,
        entry_slippage_bps=0.0,
    )
    long_exit = next(t for t in res_long.trades if t["closing"])
    assert long_exit["date"] == df_long.index[22]
    assert long_exit["price"] == pytest.approx(100.0)

    # Short case: gap up above trailed stop.
    df_short = _flat_4h(35, price=100.0, half_range=0.5)
    df_short.iloc[20] = [100.0, 100.0, 96.5, 97.0]
    df_short.iloc[21] = [97.0, 97.2, 91.5, 92.0]  # ratchets stop to ~94.1
    df_short.iloc[22] = [100.0, 101.0, 99.5, 100.5]  # gaps up to open=100.0
    res_short = engine.run_intraday_vol_breakout_perp(
        {"ETH-USD": df_short},
        COST,
        entry_mode="close_confirm",
        exit_mode="trailing_stop",
        allow_short=True,
        stop_atr_mult=1.0,
        trail_atr_mult=1.5,
        max_hold_bars=12,
        entry_slippage_bps=0.0,
    )
    short_exit = next(t for t in res_short.trades if t["closing"])
    assert short_exit["date"] == df_short.index[22]
    assert short_exit["price"] == pytest.approx(100.0)


def test_close_confirm_entry_bar_ignores_pre_entry_wick() -> None:
    """close_confirm entry bar must not ratchet stop using pre-entry wick."""
    df = _flat_4h(35, price=100.0, half_range=0.5)
    # Bar 20: short close_confirm entry at 95.0 with huge pre-entry lower wick 80.0.
    # Initial stop must stay 95.0 + 1.0*1.0 = 96.0 (not ratcheted below 95.0).
    df.iloc[20] = [100.0, 100.5, 80.0, 95.0]
    df.iloc[21] = [95.0, 96.5, 94.5, 96.2]

    res = engine.run_intraday_vol_breakout_perp(
        {"ETH-USD": df},
        COST,
        entry_mode="close_confirm",
        exit_mode="trailing_stop",
        allow_short=True,
        stop_atr_mult=1.0,
        trail_atr_mult=1.5,
        max_hold_bars=12,
        entry_slippage_bps=0.0,
    )
    exit_trade = next(t for t in res.trades if t["closing"])
    assert exit_trade["date"] == df.index[21]
    assert exit_trade["price"] == pytest.approx(96.0)


def test_risk_per_trade_scales_notional_inversely_with_atr() -> None:
    """Higher-ATR asset opens smaller notional, bounded by max_weight."""
    low_atr = _flat_4h(30, price=100.0, half_range=0.5)  # ATR = 1.0 (1%)
    low_atr.iloc[20] = [100.0, 103.5, 100.0, 103.0]

    high_atr = _flat_4h(30, price=100.0, half_range=2.0)  # ATR = 4.0 (4%)
    high_atr.iloc[20] = [100.0, 112.0, 100.0, 111.0]

    res_low = engine.run_intraday_vol_breakout_perp(
        {"ETH-USD": low_atr},
        COST,
        entry_mode="close_confirm",
        allow_short=False,
        stop_atr_mult=1.0,
        max_weight=0.50,
        risk_per_trade=0.01,
        entry_slippage_bps=0.0,
    )
    res_high = engine.run_intraday_vol_breakout_perp(
        {"ETH-USD": high_atr},
        COST,
        entry_mode="close_confirm",
        allow_short=False,
        stop_atr_mult=1.0,
        max_weight=0.50,
        risk_per_trade=0.01,
        entry_slippage_bps=0.0,
    )

    entry_low = next(t for t in res_low.trades if not t["closing"])
    entry_high = next(t for t in res_high.trades if not t["closing"])
    notional_low = entry_low["size"] * entry_low["price"]
    notional_high = entry_high["size"] * entry_high["price"]
    assert notional_low <= 0.50 + 1e-9
    assert notional_high < notional_low


def test_mixed_listing_date_union_index_no_keyerror_or_prelisting_trades() -> None:
    """ETH starting Jan 2020 + SOL starting Aug 2020 runs cleanly on union index."""
    eth = _flat_4h(30, price=100.0, half_range=0.5, start="2020-01-01")
    eth.iloc[20] = [100.0, 103.5, 100.0, 103.0]

    sol = _flat_4h(30, price=50.0, half_range=0.25, start="2020-08-11")
    sol.iloc[20] = [50.0, 52.0, 50.0, 51.8]

    res = engine.run_intraday_vol_breakout_perp(
        {"ETH-USD": eth, "SOL-USD": sol},
        COST,
        entry_mode="close_confirm",
        exit_mode="trailing_stop",
        allow_short=False,
        entry_slippage_bps=0.0,
    )

    assert len(res.equity) == len(eth) + len(sol)
    assert res.equity.notna().all()
    sol_trades = [t for t in res.trades if t["symbol"] == "SOL-USD"]
    assert all(t["date"] >= sol.index[0] for t in sol_trades)
    assert len(sol_trades) >= 1


def test_invalid_exit_mode_raises() -> None:
    df = _flat_4h(25)
    with pytest.raises(ValueError, match="unknown exit_mode"):
        engine.run_intraday_vol_breakout_perp(
            {"ETH-USD": df},
            COST,
            exit_mode="bogus",  # type: ignore[arg-type]
        )


def test_invalid_entry_mode_raises() -> None:
    df = _flat_4h(25)
    with pytest.raises(ValueError, match="unknown entry_mode"):
        engine.run_intraday_vol_breakout_perp(
            {"ETH-USD": df},
            COST,
            entry_mode="bogus",  # type: ignore[arg-type]
        )


def _timeout_breakout_frame() -> pd.DataFrame:
    df = _flat_4h(35, price=100.0, half_range=0.5)
    df.iloc[20] = [100.0, 103.5, 100.0, 103.0]
    for i in range(21, 27):
        df.iloc[i] = [103.0, 103.1, 102.9, 103.0]
    return df


def test_max_hold_exit_uses_close_and_taker_fee() -> None:
    df = _timeout_breakout_frame()

    res = engine.run_intraday_vol_breakout_perp(
        {"ETH-USD": df},
        COST,
        entry_mode="close_confirm",
        exit_mode="fixed_tp",
        allow_short=False,
        stop_atr_mult=1.0,
        max_hold_bars=2,
        entry_slippage_bps=0.0,
    )

    exit_trade = next(t for t in res.trades if t["closing"])
    assert exit_trade["date"] == df.index[22]
    assert exit_trade["price"] == pytest.approx(103.0)
    assert exit_trade["fee"] == pytest.approx(
        exit_trade["size"] * 103.0 * (COST.taker_fee + COST.slippage)
    )


def test_breakout_funding_missing_date_is_flat_and_positive_rate_costs_long() -> None:
    df = _timeout_breakout_frame()
    kwargs = dict(
        entry_mode="close_confirm",
        exit_mode="fixed_tp",
        allow_short=False,
        stop_atr_mult=1.0,
        max_hold_bars=4,
        entry_slippage_bps=0.0,
    )

    unfunded = engine.run_intraday_vol_breakout_perp({"ETH-USD": df}, COST, **kwargs)
    missing_dates = pd.DataFrame(
        {"ETH-USD": [0.001]}, index=pd.DatetimeIndex(["1999-01-01"])
    )
    missing = engine.run_intraday_vol_breakout_perp(
        {"ETH-USD": df}, COST, funding_daily=missing_dates, **kwargs
    )
    funding_idx = pd.date_range("2024-01-01", periods=10, freq="D")
    funded = engine.run_intraday_vol_breakout_perp(
        {"ETH-USD": df},
        COST,
        funding_daily=pd.DataFrame({"ETH-USD": 0.001}, index=funding_idx),
        **kwargs,
    )

    pd.testing.assert_series_equal(missing.equity, unfunded.equity)
    assert funded.equity.iloc[-1] < unfunded.equity.iloc[-1]


def test_false_daily_gate_blocks_breakout_entries() -> None:
    df = _timeout_breakout_frame()
    kwargs = dict(
        entry_mode="close_confirm",
        allow_short=False,
        entry_slippage_bps=0.0,
    )
    ungated = engine.run_intraday_vol_breakout_perp({"ETH-USD": df}, COST, **kwargs)
    gate = pd.Series(False, index=pd.date_range("2023-12-01", periods=90, freq="D"))
    gated = engine.run_intraday_vol_breakout_perp(
        {"ETH-USD": df}, COST, daily_gate=gate, **kwargs
    )

    assert ungated.trades
    assert gated.trades == []


def test_simultaneous_long_entries_stop_when_cash_is_exhausted() -> None:
    def triggered(symbol: str) -> pd.DataFrame:
        df = _flat_4h(25, price=100.0, half_range=0.5)
        df.iloc[20] = [100.0, 103.5, 100.0, 103.0]
        return df

    bars = {f"A{i}-USD": triggered(f"A{i}-USD") for i in range(5)}
    res = engine.run_intraday_vol_breakout_perp(
        bars,
        COST,
        entry_mode="close_confirm",
        allow_short=False,
        max_weight=0.25,
        entry_slippage_bps=0.0,
    )

    entries = [t for t in res.trades if not t["closing"]]
    assert len(entries) == 4
    assert len({t["symbol"] for t in entries}) == 4


def test_position_survives_symbol_frame_end_without_keyerror() -> None:
    eth = _flat_4h(23, price=100.0, half_range=0.5, start="2024-01-01")
    eth.iloc[20] = [100.0, 103.5, 100.0, 103.0]
    eth.iloc[21] = [103.0, 103.1, 102.9, 103.0]
    eth.iloc[22] = [103.0, 103.1, 102.9, 103.0]
    sol = _flat_4h(10, price=50.0, half_range=0.25, start="2024-01-10")

    res = engine.run_intraday_vol_breakout_perp(
        {"ETH-USD": eth, "SOL-USD": sol},
        COST,
        entry_mode="close_confirm",
        exit_mode="fixed_tp",
        allow_short=False,
        entry_slippage_bps=0.0,
        max_hold_bars=20,
    )

    assert len(res.equity) == len(eth.index.union(sol.index))
    assert res.equity.notna().all()
    assert any(t["symbol"] == "ETH-USD" and not t["closing"] for t in res.trades)


def test_close_mode_zero_atr_bar_touches_both_triggers_and_skips() -> None:
    """Perfectly flat bars give a zero ATR: both triggers sit at the prior
    close, so a flat close touches both and the entry is skipped."""
    df = _flat_4h(30, price=100.0, half_range=0.0)
    res = engine.run_intraday_vol_breakout_perp(
        {"ETH-USD": df},
        COST,
        entry_mode="close_confirm",
        allow_short=True,
        entry_slippage_bps=0.0,
    )
    assert res.trades == []


def test_intrabar_entry_with_trailing_stop_ratchets_same_bar() -> None:
    """The intrabar_stop + trailing_stop combination ratchets the stop on
    the entry bar itself."""
    df = _flat_4h(35, price=100.0, half_range=0.5)
    # Entry bar low stays above the stop so the position survives to be
    # ratcheted on the entry bar itself.
    df.iloc[20] = [100.0, 103.5, 102.0, 103.0]
    df.iloc[21] = [103.0, 106.0, 102.8, 105.5]
    df.iloc[22] = [105.5, 109.0, 105.0, 108.5]
    df.iloc[23] = [108.5, 112.0, 108.0, 111.5]
    df.iloc[24] = [111.5, 111.6, 105.0, 106.0]
    res = engine.run_intraday_vol_breakout_perp(
        {"ETH-USD": df},
        COST,
        entry_mode="intrabar_stop",
        exit_mode="trailing_stop",
        allow_short=False,
        target_atr_mult=2.0,
        stop_atr_mult=1.0,
        trail_atr_mult=1.5,
        max_hold_bars=12,
        entry_slippage_bps=0.0,
    )
    entries = [t for t in res.trades if not t["closing"]]
    exits = [t for t in res.trades if t["closing"]]
    assert len(entries) == 1
    assert exits, "expected the trailed stop to fire"
