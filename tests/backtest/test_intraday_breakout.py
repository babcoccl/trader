"""P2.9: 4h volatility-expansion breakout CFM perp sleeve."""

import numpy as np
import pandas as pd
import pytest

from trader.api.schemas import BacktestParams
from trader.backtest import engine, service
from trader.backtest.costs import CostModel

COST = CostModel(maker_fee=0.00055, taker_fee=0.0007, slippage=0.0001)


def _flat_4h(periods: int = 30, price: float = 100.0) -> pd.DataFrame:
    """Flat 4h bars with steady 1.0 ATR (~100.5/99.5) so ATR is exact."""
    idx = pd.date_range("2024-01-01", periods=periods, freq="4h")
    return pd.DataFrame(
        {
            "open": price,
            "high": price + 0.5,
            "low": price - 0.5,
            "close": price,
        },
        index=idx,
    )


def test_worst_case_intrabar_stop_wins_on_entry_and_later_bars() -> None:
    """On entry bar touching trigger+stop+TP, stop wins; on later bar
    touching both stop and TP, stop wins."""
    # Case 1: entry bar touches trigger, TP, and stop -> exits at stop on entry bar.
    f1 = _flat_4h(25)
    t_entry = f1.index[20]
    f1.loc[t_entry, ["open", "high", "low", "close"]] = [100.0, 108.0, 95.0, 104.0]
    res1 = engine.run_intraday_vol_breakout_perp(
        {"BTC-USD": f1},
        COST,
        entry_mode="intrabar_stop",
        allow_short=False,
        entry_slippage_bps=0.0,
    )
    entry_trades = [t for t in res1.trades if t["date"] == t_entry]
    assert len(entry_trades) == 2  # BUY entry + SELL stop on same bar
    assert entry_trades[0]["closing"] is False
    assert entry_trades[1]["closing"] is True
    assert entry_trades[1]["pnl"] < 0.0

    # Case 2: clean entry on bar 20 (low > stop=101.5), then bar 21 touches
    # both stop and TP -> stop wins.
    f2 = _flat_4h(25)
    f2.loc[f2.index[20], ["open", "high", "low", "close"]] = [
        100.0,
        103.0,
        102.0,
        102.8,
    ]
    t_next = f2.index[21]
    f2.loc[t_next, ["open", "high", "low", "close"]] = [102.8, 110.0, 95.0, 103.0]
    res2 = engine.run_intraday_vol_breakout_perp(
        {"BTC-USD": f2},
        COST,
        entry_mode="intrabar_stop",
        allow_short=False,
        entry_slippage_bps=0.0,
    )
    exits2 = [t for t in res2.trades if t["closing"]]
    assert len(exits2) == 1
    assert exits2[0]["date"] == t_next
    assert exits2[0]["pnl"] < 0.0


def test_close_confirm_ignores_wick_and_waits_for_next_bar_exit() -> None:
    """close_confirm skips wick-only pierces, enters on close >= trigger,
    and never exits on the entry bar."""
    f = _flat_4h(25)
    # Bar 19: wick pierces 102.5+ but closes back at 100.0 -> no entry.
    f.loc[f.index[19], ["open", "high", "low", "close"]] = [100.0, 105.0, 100.0, 100.0]
    # Bar 20: closes above trigger (100 + 2.5*ATR) and also dips low -> enters
    # at close, no same-bar exit.
    t_confirm = f.index[20]
    f.loc[t_confirm, ["open", "high", "low", "close"]] = [100.0, 104.0, 95.0, 104.0]
    # Bar 21: hits TP without closing above the next breakout trigger.
    f.loc[f.index[21], ["open", "high", "low", "close"]] = [104.0, 110.0, 103.5, 105.0]

    res = engine.run_intraday_vol_breakout_perp(
        {"BTC-USD": f},
        COST,
        entry_mode="close_confirm",
        entry_slippage_bps=0.0,
    )
    entries = [t for t in res.trades if not t["closing"]]
    exits = [t for t in res.trades if t["closing"]]
    assert len(entries) == 1
    assert entries[0]["date"] == t_confirm
    assert entries[0]["price"] == pytest.approx(104.0)
    assert len(exits) == 1
    assert exits[0]["date"] == f.index[21]
    assert exits[0]["pnl"] > 0.0


def test_short_breakout_stats_and_allow_short_toggle(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Winning short breakout scores win_rate == 1.0 and avg_trade_bps > 0;
    allow_short="true" opens a short while "false" opens zero shorts."""
    f = _flat_4h(25)
    # Bar 20: drops below short trigger (97.5) without bouncing back to stop (98.5).
    f.loc[f.index[20], ["open", "high", "low", "close"]] = [97.6, 97.8, 96.5, 96.8]
    # Bar 21: continues down to TP.
    f.loc[f.index[21], ["open", "high", "low", "close"]] = [96.8, 97.0, 92.0, 92.5]

    res = engine.run_intraday_vol_breakout_perp(
        {"BTC-USD": f},
        COST,
        entry_mode="intrabar_stop",
        allow_short=True,
        entry_slippage_bps=0.0,
    )
    stats = service._split_stats(res, 1.0, None, None)
    assert stats["win_rate"] == 1.0
    assert stats["avg_trade_bps"] > 0.0

    # Wide bar touching both triggers fills long when allow_short=False.
    f_wide = _flat_4h(25)
    f_wide.loc[f_wide.index[20], ["open", "high", "low", "close"]] = [
        100.0,
        104.0,
        96.0,
        103.5,
    ]
    res_long = engine.run_intraday_vol_breakout_perp(
        {"BTC-USD": f_wide},
        COST,
        entry_mode="intrabar_stop",
        allow_short=False,
        stop_atr_mult=5.0,
        entry_slippage_bps=0.0,
    )
    assert [t["side"] for t in res_long.trades if not t["closing"]] == ["BUY"]

    # Positive-control string-bool test through service.execute_backtest.
    hidx = pd.date_range("2024-01-01", periods=100, freq="h")
    hourly = pd.DataFrame(
        {
            "timestamp": hidx,
            "BTC-USD_open": 100.0,
            "BTC-USD_high": 100.5,
            "BTC-USD_low": 99.5,
            "BTC-USD_close": 100.0,
        }
    )
    # 4h bar at 2024-01-04 08:00..11:00 drops to 94.0 -> triggers short breakout.
    mask = (hidx >= "2024-01-04 08:00") & (hidx <= "2024-01-04 11:00")
    hourly.loc[mask, ["BTC-USD_low", "BTC-USD_close"]] = 94.0
    hourly.to_csv(tmp_path / "intraday.csv", index=False)

    didx = pd.date_range("2024-01-01", periods=10, freq="D")
    pd.DataFrame({"date": didx, "BTC-USD_open": 100.0, "BTC-USD_close": 100.0}).to_csv(
        tmp_path / "daily.csv", index=False
    )
    pd.DataFrame({"date": didx, "BTC-USD": 0.0}).to_csv(
        tmp_path / "funding.csv", index=False
    )

    monkeypatch.setattr(service, "FIXTURE", tmp_path / "daily.csv")
    monkeypatch.setattr(service, "INTRADAY_CSV", tmp_path / "intraday.csv")
    monkeypatch.setattr(service, "FUNDING_CSV", tmp_path / "funding.csv")

    res_true = service.execute_backtest(
        BacktestParams(
            strategy_sleeve="intraday_vol_breakout_perp",
            asset_universe=["BTC-USD"],
            start_date="2024-01-01",
            end_date="2024-01-05",
            params={"allow_short": "true"},
        )
    )
    res_false = service.execute_backtest(
        BacktestParams(
            strategy_sleeve="intraday_vol_breakout_perp",
            asset_universe=["BTC-USD"],
            start_date="2024-01-01",
            end_date="2024-01-05",
            params={"allow_short": "false"},
        )
    )
    assert any(t.side == "SELL" for t in res_true.trade_log)
    assert [t for t in res_false.trade_log if t.side == "SELL"] == []


def test_causality() -> None:
    """Mutating bars after t leaves equity[:t] and trades <= t identical."""
    rng = np.random.default_rng(11)
    idx = pd.date_range("2024-01-01", periods=120, freq="4h")
    close = 100.0 * np.cumprod(1.0 + rng.normal(0.0, 0.015, len(idx)))
    base_df = pd.DataFrame(
        {
            "open": np.roll(close, 1),
            "high": close * (1.0 + rng.uniform(0.002, 0.025, len(idx))),
            "low": close * (1.0 - rng.uniform(0.002, 0.025, len(idx))),
            "close": close,
        },
        index=idx,
    )
    base_df.iloc[0, 0] = close[0]
    res_a = engine.run_intraday_vol_breakout_perp({"BTC-USD": base_df}, COST)

    cut = idx[70]
    mut_df = base_df.copy()
    mut_df.loc[mut_df.index > cut] *= 1.5
    res_b = engine.run_intraday_vol_breakout_perp({"BTC-USD": mut_df}, COST)

    pd.testing.assert_series_equal(res_a.equity.loc[:cut], res_b.equity.loc[:cut])
    assert [t for t in res_a.trades if t["date"] <= cut] == [
        t for t in res_b.trades if t["date"] <= cut
    ]


def test_end_to_end() -> None:
    if service.load_intraday() is None or service.load_funding() is None:
        pytest.skip("intraday/funding CSVs absent")
    result = service.execute_backtest(
        BacktestParams(
            strategy_sleeve="intraday_vol_breakout_perp",
            asset_universe=["BTC-USD", "ETH-USD"],
            start_date="2020-01-01",
            end_date="2026-11-19",
            fee_tier="adv2_fut",
            execution_mode="taker",
            combine_core=True,
            include_series=False,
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


def test_flush_mr_entries_stop_when_cash_is_exhausted() -> None:
    """Uncapped max_weight: the first maker fill drains cash and the rest
    of the same-bar resting orders never fill."""

    def triggered() -> pd.DataFrame:
        df = _flat_4h(30, price=100.0)
        # ATR on flat bars is 1.0; the resting buy sits at 100 - 2.5*1.0 =
        # 97.5, filled when the low trades through 97.5*(1-5bps).
        df.loc[df.index[20], "low"] = 96.0
        return df

    bars = {f"A{i}-USD": triggered() for i in range(4)}
    res = engine.run_intraday_flush_mr(bars, COST, max_weight=4.0)
    entries = [t for t in res.trades if t["side"] == "BUY"]
    assert len(entries) == 1
