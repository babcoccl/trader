"""Deterministic tests for the defined-risk options engine."""

import pandas as pd
import pytest

from trader.backtest import options_engine
from trader.backtest.costs import OptionsCostModel


def _inputs(
    start: str = "2024-01-01",
    end: str = "2024-03-29",
    spot: float = 100.0,
    dvol: float = 0.60,
    signal: bool = True,
) -> tuple[pd.Series, pd.Series, pd.Series]:
    days = pd.bdate_range(start, end)
    daily = pd.date_range(start, end)
    spot_us = pd.Series(spot, index=days)
    dvol_daily = pd.Series(dvol, index=daily)
    entry_signal = pd.Series(signal, index=daily)
    return spot_us, dvol_daily, entry_signal


def test_flat_spot_profitable_all_winners() -> None:
    spot_us, dvol, sig = _inputs()
    meta = options_engine.run_defined_risk_options(
        spot_us, dvol, sig, start="2024-01-01", end="2024-03-29"
    )
    assert meta.result.nav_equity is not None
    assert meta.result.nav_equity.iloc[-1] > 1.0
    sells = [t for t in meta.result.trades if t["side"] == "SELL"]
    assert len(sells) > 5
    assert all(t["pnl"] > 0.0 for t in sells)


def test_weekend_gap_loss_bounded_by_defined_risk() -> None:
    spot_us, dvol, sig = _inputs(spot=100.0)
    # -40% gap over the weekend while a condor is open
    spot_us.loc["2024-01-22":] = 60.0
    meta = options_engine.run_defined_risk_options(
        spot_us, dvol, sig, max_loss_pct=0.02, start="2024-01-01", end="2024-03-29"
    )
    assert meta.result.nav_equity is not None
    prev_nav = meta.result.nav_equity.shift(1)
    buys = [t for t in meta.result.trades if t["side"] == "BUY"]
    assert buys, "expected at least one opened cycle"
    losses = [
        (t, buys[i])
        for i, t in enumerate(x for x in meta.result.trades if x["side"] == "SELL")
        if t["pnl"] < 0.0
    ]
    assert losses, "expected a losing cycle from the weekend gap"
    for sell, buy in losses:
        entry_equity = float(prev_nav.loc[buy["date"]] or 1.0)
        if not pd.notna(prev_nav.loc[buy["date"]]):
            entry_equity = 1.0
        bound = -(0.02 * entry_equity + sell["fee"]) - 1e-6
        assert sell["pnl"] >= bound


def test_causality_mutation_after_t_identical() -> None:
    spot_us, dvol, sig = _inputs()
    cutoff = pd.Timestamp("2024-02-15")
    meta_a = options_engine.run_defined_risk_options(
        spot_us, dvol, sig, start="2024-01-01", end="2024-03-29"
    )
    spot_b = spot_us.copy()
    dvol_b = dvol.copy()
    sig_b = sig.copy()
    spot_b.loc[spot_b.index > cutoff] = 250.0
    dvol_b.loc[dvol_b.index > cutoff] = 1.50
    sig_b.loc[sig_b.index > cutoff] = False
    meta_b = options_engine.run_defined_risk_options(
        spot_b, dvol_b, sig_b, start="2024-01-01", end="2024-03-29"
    )
    assert meta_a.result.nav_equity is not None
    assert meta_b.result.nav_equity is not None
    before = meta_a.result.nav_equity.loc[:cutoff]
    pd.testing.assert_series_equal(
        before, meta_b.result.nav_equity.loc[:cutoff], check_names=False
    )
    trades_a = [
        (t["date"], t["side"], t["pnl"], t["fee"])
        for t in meta_a.result.trades
        if t["date"] <= cutoff
    ]
    trades_b = [
        (t["date"], t["side"], t["pnl"], t["fee"])
        for t in meta_b.result.trades
        if t["date"] <= cutoff
    ]
    assert trades_a == trades_b


def test_early_assignment_deep_itm() -> None:
    spot_us, dvol, sig = _inputs(spot=100.0)
    # Crash deep ITM on the last weekday before expiry
    spot_us.loc["2024-01-12":] = 40.0
    meta = options_engine.run_defined_risk_options(
        spot_us,
        dvol,
        sig,
        structure="put_credit",
        dte_days=7,
        take_profit_pct=0.0,
        start="2024-01-01",
        end="2024-01-31",
    )
    assert meta.assignments >= 1
    buys = [t for t in meta.result.trades if t["side"] == "BUY"]
    sells = [t for t in meta.result.trades if t["side"] == "SELL"]
    # at least one assigned cycle closed before its 7d expiry
    assert any(
        s["date"] - b["date"] < pd.Timedelta(days=7)
        for b, s in zip(buys, sells, strict=False)
    )


def test_flat_book_collateral_apy() -> None:
    spot_us, dvol, sig = _inputs(signal=False)
    meta = options_engine.run_defined_risk_options(
        spot_us,
        dvol,
        sig,
        collateral_apy=0.04,
        start="2024-01-01",
        end="2024-03-29",
    )
    assert meta.result.trades == []
    assert meta.result.nav_equity is not None
    assert (meta.result.nav_equity == 1.0).all()
    n = len(meta.result.equity)
    expected = (1.0 + 0.04 / 252.0) ** (n - 1)
    assert meta.result.equity.iloc[-1] == pytest.approx(expected, rel=1e-9)
    assert meta.result.equity.iloc[-1] > 1.0


def test_us_session_close_prices_weekday_only() -> None:
    hours = pd.date_range("2024-01-05", "2024-01-09 23:00", freq="1h")
    # drop Monday's 20:00 bar to force a daily-close fill
    hours = hours[hours != pd.Timestamp("2024-01-08 20:00")]
    intraday = pd.DataFrame({"close": range(len(hours))}, index=hours)
    daily = pd.Series(999.0, index=pd.date_range("2024-01-05", "2024-01-09"))
    out = options_engine.us_session_close_prices(intraday, daily)
    assert (out.index.day_of_week < 5).all()
    # 2024-01-06/07 are weekend; never present
    assert pd.Timestamp("2024-01-06") not in out.index
    assert pd.Timestamp("2024-01-07") not in out.index
    # Hour-20 value on Friday Jan 5 (hour index 20)
    assert out.loc[pd.Timestamp("2024-01-05")] == 20.0
    # Monday Jan 8 20:00 bar missing -> filled from daily close
    assert out.loc[pd.Timestamp("2024-01-08")] == 999.0
    # Tuesday Jan 9 20:00 present -> its hourly value (3*24 + 24 + 20 - 1 = 115)
    assert out.loc[pd.Timestamp("2024-01-09")] == 115.0


def test_us_session_close_prices_non_datetime_index() -> None:
    """Object-dtype indexes of datetimes are normalized to DatetimeIndex."""
    hours = pd.date_range("2024-01-08", "2024-01-09 23:00", freq="1h")
    obj_index = pd.Index(list(hours.to_pydatetime()), dtype=object)
    intraday = pd.DataFrame({"close": range(len(hours))}, index=obj_index)
    assert not isinstance(intraday.index, pd.DatetimeIndex)
    daily = pd.Series(999.0, index=pd.date_range("2024-01-08", "2024-01-09"))
    out = options_engine.us_session_close_prices(intraday, daily)
    assert (out.index.day_of_week < 5).all()
    # Monday 20:00 UTC is hour index 20 of the frame.
    assert out.loc[pd.Timestamp("2024-01-08")] == 20.0


def test_us_session_close_prices_empty_marks_weekday_daily_fallback() -> None:
    """No weekday 20:00 marks at all: weekday rows come from daily close."""
    hours = pd.date_range("2024-01-06", "2024-01-07 23:00", freq="1h")  # Sat-Sun only
    intraday = pd.DataFrame({"close": 1.0}, index=hours)
    # Object-dtype daily index also exercises the normalization branch.
    daily_idx = pd.Index(
        list(pd.date_range("2024-01-05", "2024-01-09").to_pydatetime()), dtype=object
    )
    daily = pd.Series(5.0, index=daily_idx)
    out = options_engine.us_session_close_prices(intraday, daily)
    assert len(out) == 3  # Fri, Mon, Tue only
    assert (out == 5.0).all()
    assert pd.Timestamp("2024-01-06") not in out.index
    assert pd.Timestamp("2024-01-07") not in out.index


def test_structure_series_nan_and_empty_skip_opening() -> None:
    spot_us, dvol, sig = _inputs()
    days = pd.date_range("2024-01-01", "2024-03-29")
    nan_struct = pd.Series(float("nan"), index=days, dtype=object)
    meta = options_engine.run_defined_risk_options(
        spot_us,
        dvol,
        sig,
        structure_series=nan_struct,
        start="2024-01-01",
        end="2024-03-29",
    )
    assert meta.result.trades == []

    empty_struct = pd.Series("", index=days, dtype=object)
    meta_empty = options_engine.run_defined_risk_options(
        spot_us,
        dvol,
        sig,
        structure_series=empty_struct,
        start="2024-01-01",
        end="2024-03-29",
    )
    assert meta_empty.result.trades == []


def test_structure_series_valid_override_opens() -> None:
    spot_us, dvol, sig = _inputs()
    days = pd.date_range("2024-01-01", "2024-03-29")
    struct = pd.Series("put_credit", index=days, dtype=object)
    meta = options_engine.run_defined_risk_options(
        spot_us,
        dvol,
        sig,
        structure_series=struct,
        start="2024-01-01",
        end="2024-03-29",
    )
    assert len(meta.result.trades) > 0


def test_us_session_close_prices_empty_marks_datetime_daily_fallback() -> None:
    hours = pd.date_range("2024-01-06", "2024-01-07 23:00", freq="1h")
    intraday = pd.DataFrame({"close": 1.0}, index=hours)
    daily = pd.Series(5.0, index=pd.date_range("2024-01-05", "2024-01-09"))

    out = options_engine.us_session_close_prices(intraday, daily)

    assert len(out) == 3
    assert (out == 5.0).all()


def test_call_credit_structure_opens_cycles() -> None:
    spot_us, dvol, sig = _inputs()

    meta = options_engine.run_defined_risk_options(
        spot_us,
        dvol,
        sig,
        structure="call_credit",
        start="2024-01-01",
        end="2024-03-29",
    )

    assert len(meta.result.trades) > 0


def test_unknown_structure_series_value_falls_back_to_scalar() -> None:
    spot_us, dvol, sig = _inputs()
    days = pd.date_range("2024-01-01", "2024-03-29")
    struct = pd.Series("unknown", index=days, dtype=object)

    meta = options_engine.run_defined_risk_options(
        spot_us,
        dvol,
        sig,
        structure_series=struct,
        start="2024-01-01",
        end="2024-03-29",
    )

    assert len(meta.result.trades) > 0


def test_high_entry_costs_make_cycles_ineligible() -> None:
    spot_us, dvol, sig = _inputs()

    meta = options_engine.run_defined_risk_options(
        spot_us,
        dvol,
        sig,
        cost=OptionsCostModel(spread_multiplier=1000.0),
        start="2024-01-01",
        end="2024-03-29",
    )

    assert meta.result.trades == []
    assert meta.result.equity.iloc[-1] == pytest.approx(1.0)
