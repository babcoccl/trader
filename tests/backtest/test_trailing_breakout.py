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
    # Exact trailed stop: bar 23 high (112.0) - 1.5 * atr_23.
    atr_23 = float(engine._atr(df, 14).iloc[23])
    expected_stop = 112.0 - 1.5 * atr_23
    assert trail_exit["price"] == pytest.approx(expected_stop)


def test_trailing_stop_never_ratchets_backward_or_self_stops_on_high_bar() -> None:
    """Stop never moves down on a lower high and never self-stops on bar i."""
    df = _flat_4h(35, price=100.0, half_range=0.5)
    # Bar 20: close_confirm entry at 103.0, high 106.0 -> ratchet raises stop.
    # Bar 20's own low (100.0) must NOT be stopped out by bar 20's high (106.0).
    df.iloc[20] = [100.0, 106.0, 100.0, 103.0]
    # Bar 21: lower high (104.0) with low staying above bar-20 trailed stop (~103.9).
    df.iloc[21] = [103.0, 104.0, 103.95, 104.0]
    # Bar 22: drops to 103.5 -> exits at bar-20 stop (not a lowered bar-21 stop).
    df.iloc[22] = [104.0, 104.1, 103.5, 103.6]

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
    atr_20 = float(engine._atr(df, 14).iloc[20])
    stop_after_20 = 106.0 - 1.5 * atr_20

    exits = [t for t in res.trades if t["closing"]]
    assert len(exits) >= 1
    assert exits[0]["date"] == df.index[22]
    assert exits[0]["price"] == pytest.approx(stop_after_20)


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
