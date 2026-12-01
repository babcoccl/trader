"""P2.8: US session-flow / ETF-window CFM perp sleeve."""

import numpy as np
import pandas as pd
import pytest

from trader.api.schemas import BacktestParams
from trader.backtest import engine, service
from trader.backtest.costs import CostModel
from trader.backtest.sleeves import session_flow_signal

COST = CostModel(maker_fee=0.00055, taker_fee=0.0007, slippage=0.0001)


def _hourly_bars(start: str = "2024-01-01", days: int = 7) -> pd.DataFrame:
    """Flat 1h OHLC frame at 100.0 (Jan 1 2024 is a Monday)."""
    idx = pd.date_range(start, periods=days * 24, freq="h")
    c = pd.Series(100.0, index=idx)
    return pd.DataFrame(
        {"open": c, "high": c * 1.001, "low": c * 0.999, "close": c}, index=idx
    )


def _signal(days_index: pd.DatetimeIndex, v: float = 1.0) -> pd.DataFrame:
    return pd.DataFrame({"BTC-USD": v, "ETH-USD": v}, index=days_index)


def _run(
    bars: dict[str, pd.DataFrame],
    signal: pd.DataFrame,
    **kw,
) -> engine.BacktestResult:
    return engine.run_intraday_session_flow(bars, signal, COST, **kw)


def test_flat_overnight_and_weekends() -> None:
    """gross_exposure is 0 outside [13, 21) UTC and on Sat/Sun."""
    days = pd.date_range("2024-01-01", periods=7, freq="D")  # Mon..Sun
    res = _run({"BTC-USD": _hourly_bars(days=7)}, _signal(days))
    idx = res.gross_exposure.index
    outside = (idx.hour < 13) | (idx.hour >= 21) | (idx.day_of_week >= 5)
    assert (res.gross_exposure[outside] == 0.0).all()
    assert (res.exposure[outside] == 0.0).all()
    # And it does take exposure inside the weekday session.
    inside = (~outside) & (idx.hour >= 13) & (idx.day_of_week < 5)
    assert (res.gross_exposure[inside] > 0.0).any()
    # No trades on the weekend.
    assert [t for t in res.trades if t["date"].day_of_week >= 5] == []


def test_exact_pnl_long_and_short() -> None:
    """Known session prices give exact fee-adjusted P&L; winning short cover
    scores win_rate == 1.0 and avg_trade_bps > 0."""
    days = pd.date_range("2024-01-01", periods=5, freq="D")  # Mon..Fri
    frame = _hourly_bars(days=5)
    # Long sessions (Tue/Thu/Fri) rally 100 -> 105; Wednesday's short
    # falls 100 -> 95.
    for d in ("2024-01-02", "2024-01-04", "2024-01-05"):
        frame.loc[f"{d} 20:00", "close"] = 105.0
    frame.loc["2024-01-03 20:00", "close"] = 95.0
    sig = _signal(days)  # +1 every day
    sig.loc["2024-01-02"] = -1.0  # drives Wednesday's session via shift(1)

    res = _run({"BTC-USD": frame}, sig)
    rate = COST.taker_fee + COST.slippage

    entries = [t for t in res.trades if not t["closing"]]
    exits = [t for t in res.trades if t["closing"]]
    # Sessions on Tue..Fri (day D reads sig[D-1]).
    assert len(entries) == 4
    assert len(exits) == 4
    assert [t["side"] for t in entries] == ["BUY", "SELL", "BUY", "BUY"]

    # Tuesday long: notional = 0.5 * equity at entry (cash only, ~1.0 after
    # Monday produced no trades since sig[Sun] is absent).
    long_exit = exits[0]
    assert long_exit["date"] == pd.Timestamp("2024-01-02 20:00")
    e_tue = 1.0
    entry_fee = (0.5 * e_tue) * rate
    cash_after_entry = e_tue - 0.5 * e_tue - entry_fee
    units = (0.5 * e_tue) / 100.0
    exit_notional = units * 105.0
    exit_fee = exit_notional * rate
    assert long_exit["pnl"] == pytest.approx((105.0 - 100.0) * units)
    assert long_exit["fee"] == pytest.approx(exit_fee)
    equity_after_tue = cash_after_entry + exit_notional - exit_fee
    assert res.equity.loc[pd.Timestamp("2024-01-02 20:00")] == pytest.approx(
        equity_after_tue
    )

    # Wednesday short: SELL entry, BUY cover, positive pnl.
    short_exit = exits[1]
    assert short_exit["side"] == "BUY"
    assert short_exit["pnl"] > 0

    # All four sessions profitable -> closing-fill stats are exact.
    stats = service._split_stats(res, 1.0, None, None)
    assert stats["win_rate"] == 1.0
    assert stats["avg_trade_bps"] > 0


def _write_csvs(tmp_path, days: int = 45) -> None:
    """Synthetic daily + intraday + factors CSVs with declining premium."""
    didx = pd.date_range("2023-11-01", periods=days, freq="D")
    btc_close = 100.0 * 1.001 ** np.arange(days)
    daily = pd.DataFrame(
        {
            "date": didx,
            "BTC-USD_open": btc_close * 0.999,
            "BTC-USD_close": btc_close,
        }
    )
    daily.to_csv(tmp_path / "daily.csv", index=False)

    hidx = pd.date_range(didx[0], periods=days * 24, freq="h")
    px = 100.0
    intraday = pd.DataFrame(
        {
            "timestamp": hidx,
            "BTC-USD_open": px,
            "BTC-USD_high": px * 1.001,
            "BTC-USD_low": px * 0.999,
            "BTC-USD_close": px,
        }
    )
    intraday.to_csv(tmp_path / "intraday.csv", index=False)

    prem = -0.005 - np.arange(days) * 0.0004  # declining: premium z < -0.5
    factors = pd.DataFrame(
        {
            "date": didx,
            "cb_btc_close": btc_close * (1 + prem),
            "cb_eth_close": btc_close * (1 + prem),
            "stablecoin_mcap_usd": 1.0,
            "btc_etf_flow_musd": 0.0,
            "eth_etf_flow_musd": 0.0,
        }
    )
    factors.to_csv(tmp_path / "factors.csv", index=False)


@pytest.mark.parametrize("allow_short", ["true", "false"])
def test_allow_short_string_positive_control(tmp_path, monkeypatch, allow_short):
    """UI sends "true"/"false" strings: a negative-premium fixture opens a
    short with allow_short="true" and zero shorts with "false"."""
    _write_csvs(tmp_path)
    monkeypatch.setattr(service, "FIXTURE", tmp_path / "daily.csv")
    monkeypatch.setattr(service, "INTRADAY_CSV", tmp_path / "intraday.csv")
    monkeypatch.setattr(service, "FACTORS_CSV", tmp_path / "factors.csv")

    result = service.execute_backtest(
        BacktestParams(
            strategy_sleeve="intraday_session_flow",
            asset_universe=["BTC-USD"],
            start_date="2023-11-01",
            end_date="2023-12-15",
            fee_tier="adv2_fut",
            execution_mode="taker",
            params={"mode": "premium_cond", "allow_short": allow_short},
        )
    )
    short_entries = [t for t in result.trade_log if t.side == "SELL"]
    if allow_short == "true":
        assert len(short_entries) > 0
    else:
        assert short_entries == []


def test_causality() -> None:
    """Mutating external_factors on day D leaves day D's session trades
    unchanged (only D+1's)."""
    days = pd.date_range("2024-01-01", periods=40, freq="D")
    close = 100.0 * 1.001 ** np.arange(40)
    closes = pd.DataFrame({"BTC-USD": close}, index=days)
    prem = -0.005 - np.arange(40) * 0.0004
    external = pd.DataFrame({"cb_btc_close": close * (1 + prem)}, index=days)
    sig_a = session_flow_signal(closes, external, mode="premium_cond")

    bars = {"BTC-USD": _hourly_bars(start="2024-01-01", days=40).drop(columns=[])}
    res_a = _run(bars, sig_a)

    day_d = days[25]
    ext_mut = external.copy()
    ext_mut.loc[day_d, "cb_btc_close"] *= 5.0
    sig_b = session_flow_signal(closes, ext_mut, mode="premium_cond")
    res_b = _run(bars, sig_b)

    trades_a_d = [t for t in res_a.trades if t["date"].normalize() == day_d]
    trades_b_d = [t for t in res_b.trades if t["date"].normalize() == day_d]
    assert trades_a_d == trades_b_d


def test_etf_flow_mode_shorts_on_declining_flow() -> None:
    """etf_flow_cond runs on external data that starts after closes and
    opens shorts when the flow streak is strongly negative."""
    days = pd.date_range("2024-01-01", periods=60, freq="D")
    close = 100.0 * 1.0005 ** np.arange(60)
    closes = pd.DataFrame({"BTC-USD": close}, index=days)
    # ETF column only exists for the last 40 days (post-"launch").
    flow = np.concatenate([np.full(20, np.nan), -np.arange(1, 41) * 2.0])
    external = pd.DataFrame({"btc_etf_flow_musd": flow}, index=days)

    sig = session_flow_signal(closes, external, mode="etf_flow_cond", z_threshold=0.5)
    assert sig["BTC-USD"].min() == -1.0
    # Pre-"launch" days (no flow observations) stay flat.
    assert (sig["BTC-USD"].iloc[:20] == 0.0).all()


def test_one_bar_window_closes_same_bar() -> None:
    """entry_hour_utc == exit_hour_utc - 1 trades and closes in one bar."""
    days = pd.date_range("2024-01-01", periods=3, freq="D")
    res = _run(
        {"BTC-USD": _hourly_bars(days=3)},
        _signal(days),
        entry_hour_utc=20,
        exit_hour_utc=21,
    )
    entries = [t for t in res.trades if not t["closing"]]
    exits = [t for t in res.trades if t["closing"]]
    assert len(entries) == 2
    assert len(exits) == 2
    for e, x in zip(entries, exits, strict=True):
        assert e["date"] == x["date"]
    # No position is ever marked past the 20:00 bar.
    idx = res.gross_exposure.index
    assert (res.gross_exposure[idx.hour >= 21] == 0.0).all()


def test_gap_closes_at_first_bar_past_deadline() -> None:
    """A missing 20:00 exit bar does not hold the position overnight:
    the position closes at the first available bar at/past the deadline."""
    days = pd.date_range("2024-01-01", periods=3, freq="D")
    frame = _hourly_bars(days=3).drop(pd.Timestamp("2024-01-02 20:00"))
    res = _run({"BTC-USD": frame}, _signal(days))
    exits = [
        t
        for t in res.trades
        if t["closing"] and t["date"].normalize() == pd.Timestamp("2024-01-02")
    ]
    assert len(exits) == 1
    assert exits[0]["date"] == pd.Timestamp("2024-01-02 21:00")
    # Nothing marked between Tuesday's close and Wednesday's open.
    overnight = res.gross_exposure["2024-01-02 21:00":"2024-01-03 12:00"]
    assert (overnight == 0.0).all()


def test_partial_final_session_force_closes() -> None:
    """Data ending mid-session still books the closing fill on the last bar."""
    days = pd.date_range("2024-01-01", periods=3, freq="D")
    frame = _hourly_bars(days=3)
    frame = frame[frame.index <= "2024-01-03 15:00"]  # last day stops mid-session
    res = _run({"BTC-USD": frame}, _signal(days))
    entries = [t for t in res.trades if not t["closing"]]
    exits = [t for t in res.trades if t["closing"]]
    assert len(entries) == len(exits) == 2
    assert exits[-1]["date"] == frame.index[-1]
    assert res.gross_exposure.iloc[-1] == 0.0


def test_end_to_end() -> None:
    if service.load_intraday() is None or service.load_factors() is None:
        pytest.skip("intraday/factors CSVs absent")
    result = service.execute_backtest(
        BacktestParams(
            strategy_sleeve="intraday_session_flow",
            asset_universe=["BTC-USD", "ETH-USD"],
            start_date="2021-01-01",
            end_date="2024-12-31",
            fee_tier="adv2_fut",
            execution_mode="taker",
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
    }
    assert "combined_core" in c
