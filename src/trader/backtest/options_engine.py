"""Defined-risk US-hours options backtest engine.

Strictly causal vertical-spread / iron-condor simulator. Decisions are
made only on US equity session weekdays: the ``20:00 UTC`` hourly close
of ``btc_eth_intraday_1h.csv`` (Mon–Fri), which maps to the 16:00 ET US
close. Weekend/holiday gaps are settled at the next weekday's 20:00 UTC
mark. Entry signals and entry IV are lagged one day (``shift(1)``); the
mark-to-market IV uses the current day's DVOL only.

Fill convention matches ``engine.run_weights``: entry is a ``BUY`` fill
(``pnl=0.0``), the closing fill is a ``SELL`` carrying realized P&L, so
``service._split_stats`` computes win rate on SELL fills and fee drag
across all fills.
"""

import math
from dataclasses import dataclass, field
from typing import Literal, cast, get_args

import numpy as np
import pandas as pd

from trader.backtest import engine
from trader.backtest.costs import OptionsCostModel
from trader.backtest.options_pricing import (
    OptionSide,
    SkewSurface,
    bs_delta,
    bs_price,
    strike_for_delta,
    strike_iv,
)

Structure = Literal[
    "iron_condor",
    "put_credit",
    "call_credit",
    "call_debit",
    "put_debit",
    "long_strangle",
]


def is_debit_structure(structure: Structure) -> bool:
    """True for long-premium structures where max loss is debit + entry fee."""
    return structure in ("call_debit", "put_debit", "long_strangle")


@dataclass
class OptionsRunMeta:
    """``BacktestResult`` plus options-specific bookkeeping."""

    result: engine.BacktestResult
    # Bool Series on US trading dates: True on days a new cycle opened.
    entry_mask: pd.Series
    # Realized return per opened cycle, indexed by entry date.
    cycle_returns: pd.Series
    # Count of early-assignment forced closes.
    assignments: int


_STRUCTURE_VALUES = frozenset(get_args(Structure))


def us_session_close_prices(
    intraday_1h: pd.DataFrame, daily_close: pd.Series
) -> pd.Series:
    """US equity close marks: Mon–Fri ``20:00 UTC`` closes.

    Missing weekday marks are filled from ``daily_close`` only — no
    Saturday/Sunday rows are ever added.
    """
    close = intraday_1h["close"]
    ts = close.index
    if not isinstance(ts, pd.DatetimeIndex):
        ts = pd.DatetimeIndex(ts)
    marks = close[(ts.day_of_week < 5) & (ts.hour == 20)]
    mi = marks.index
    if not isinstance(mi, pd.DatetimeIndex):
        mi = pd.DatetimeIndex(mi)
    mark = pd.Series(marks.groupby(mi.normalize()).last())
    if mark.empty:
        di = daily_close.index
        if not isinstance(di, pd.DatetimeIndex):
            di = pd.DatetimeIndex(di)
        return pd.Series(daily_close[di.day_of_week < 5])
    days = pd.bdate_range(mark.index.min(), mark.index.max())
    out: pd.Series = mark.reindex(days).fillna(daily_close.reindex(days)).dropna()
    out.index.name = None
    return out


@dataclass
class _Leg:
    side: OptionSide
    is_short: bool
    strike: float


@dataclass
class _Position:
    entry_date: pd.Timestamp
    expiry: pd.Timestamp
    legs: list[_Leg]
    units: float
    width: float
    credit_per_unit: float
    entry_fee: float
    entry_equity: float
    iv_entry: float
    close_debit_per_unit: float = field(default=0.0)


def _structure_legs(
    structure: Structure,
    spot: float,
    t_years: float,
    dvol: float,
    short_delta: float,
    wing_delta: float,
    surface: SkewSurface,
) -> list[_Leg]:
    legs: list[_Leg] = []
    if structure in ("call_debit", "put_debit") and short_delta <= wing_delta:
        raise ValueError(
            f"debit vertical requires short_delta > wing_delta, "
            f"got {short_delta=} {wing_delta=}"
        )
    if structure in ("iron_condor", "put_credit"):
        legs.append(
            _Leg(
                "put",
                True,
                strike_for_delta(spot, t_years, dvol, short_delta, "put", surface),
            )
        )
        legs.append(
            _Leg(
                "put",
                False,
                strike_for_delta(spot, t_years, dvol, wing_delta, "put", surface),
            )
        )
    if structure in ("iron_condor", "call_credit"):
        legs.append(
            _Leg(
                "call",
                True,
                strike_for_delta(spot, t_years, dvol, short_delta, "call", surface),
            )
        )
        legs.append(
            _Leg(
                "call",
                False,
                strike_for_delta(spot, t_years, dvol, wing_delta, "call", surface),
            )
        )
    if structure == "call_debit":
        legs.append(
            _Leg(
                "call",
                False,
                strike_for_delta(spot, t_years, dvol, short_delta, "call", surface),
            )
        )
        legs.append(
            _Leg(
                "call",
                True,
                strike_for_delta(spot, t_years, dvol, wing_delta, "call", surface),
            )
        )
    if structure == "put_debit":
        legs.append(
            _Leg(
                "put",
                False,
                strike_for_delta(spot, t_years, dvol, short_delta, "put", surface),
            )
        )
        legs.append(
            _Leg(
                "put",
                True,
                strike_for_delta(spot, t_years, dvol, wing_delta, "put", surface),
            )
        )
    if structure == "long_strangle":
        legs.append(
            _Leg(
                "put",
                False,
                strike_for_delta(spot, t_years, dvol, short_delta, "put", surface),
            )
        )
        legs.append(
            _Leg(
                "call",
                False,
                strike_for_delta(spot, t_years, dvol, short_delta, "call", surface),
            )
        )
    return legs


def _leg_mid(
    leg: _Leg, spot: float, dvol: float, rem_days: float, surface: SkewSurface
) -> float:
    iv = strike_iv(dvol, spot, leg.strike, rem_days, surface)
    return bs_price(spot, leg.strike, rem_days / 365.0, iv, leg.side)


def _close_debit(legs: list[_Leg], mids: list[float]) -> float:
    return sum(m for leg, m in zip(legs, mids, strict=True) if leg.is_short) - sum(
        m for leg, m in zip(legs, mids, strict=True) if not leg.is_short
    )


def _width(legs: list[_Leg]) -> float:
    puts = sorted(leg.strike for leg in legs if leg.side == "put")
    calls = sorted(leg.strike for leg in legs if leg.side == "call")
    w = 0.0
    if len(puts) == 2:
        w = max(w, puts[1] - puts[0])
    if len(calls) == 2:
        w = max(w, calls[1] - calls[0])
    return w


def run_defined_risk_options(
    spot_us: pd.Series,
    dvol_daily: pd.Series,
    entry_signal: pd.Series,
    *,
    symbol: str = "BTC-USD",
    structure: Structure = "iron_condor",
    structure_series: pd.Series | None = None,
    dte_days: int = 7,
    short_delta: float = 0.20,
    wing_delta: float = 0.10,
    max_loss_pct: float = 0.02,
    take_profit_pct: float = 0.50,
    early_assign_delta: float = 0.85,
    cost: OptionsCostModel = OptionsCostModel(),  # noqa: B008 - frozen dataclass
    surface: SkewSurface = SkewSurface(),  # noqa: B008 - frozen dataclass
    collateral_apy: float = 0.0,
    start: str = "2021-04-01",
    end: str = "2026-11-30",
) -> OptionsRunMeta:
    """Simulate non-overlapping defined-risk option cycles on US weekdays.

    ``spot_us`` is the output of ``us_session_close_prices`` (weekday
    20:00 UTC marks). ``entry_signal`` and ``dvol_daily`` are shifted one
    day before use so no same-day information enters the entry decision.

    ``structure_series`` is an optional unshifted daily per-bar structure
    override: it is shifted one day alongside ``entry_signal`` and, when the
    shifted value is a valid ``Structure`` string, replaces the scalar
    ``structure`` for that entry. ``None``/NaN/empty values skip opening.
    """
    idx = spot_us.loc[start:end].index
    sig = entry_signal.shift(1).reindex(idx).fillna(False).astype(bool)
    struct_s = (
        structure_series.shift(1).reindex(idx) if structure_series is not None else None
    )
    iv_entry = dvol_daily.shift(1).reindex(idx)
    dvol_mtm = dvol_daily.reindex(idx).ffill(limit=3)

    nav_equity = pd.Series(index=idx, dtype=float)
    exposure = pd.Series(0.0, index=idx)
    turnover = pd.Series(0.0, index=idx)
    entry_mask = pd.Series(False, index=idx)
    cycle_returns: dict[pd.Timestamp, float] = {}
    trades: list[engine.TradeFill] = []
    assignments = 0

    nav = 1.0
    cash = 1.0
    pos: _Position | None = None

    for t in idx:
        spot = float(spot_us[t])
        dvol = (
            float(dvol_mtm[t])
            if math.isfinite(dvol_mtm[t])
            else (pos.iv_entry if pos else math.nan)
        )

        if pos is not None:
            rem_days = max(0, (pos.expiry - t).days)
            at_expiry = t >= pos.expiry
            if at_expiry:
                mids = [
                    bs_price(spot, leg.strike, 0.0, 0.0, leg.side) for leg in pos.legs
                ]
            else:
                mids = [
                    _leg_mid(leg, spot, dvol, rem_days, surface) for leg in pos.legs
                ]
            pos.close_debit_per_unit = _close_debit(pos.legs, mids)

            reason: str | None = None
            exit_cost_per_unit = 0.0
            if at_expiry:
                reason = "expiry"
                exit_cost_per_unit = sum(
                    cost.leg_cost(m, spot) for m in mids if m > 0.0
                )
            else:
                deep_short = any(
                    leg.is_short
                    and abs(
                        bs_delta(
                            spot,
                            leg.strike,
                            rem_days / 365.0,
                            strike_iv(dvol, spot, leg.strike, rem_days, surface),
                            leg.side,
                        )
                    )
                    >= early_assign_delta
                    for leg in pos.legs
                )
                full_exit_cost = sum(cost.leg_cost(m, spot) for m in mids)
                if rem_days <= 2 and deep_short:
                    reason = "early_assign"
                    exit_cost_per_unit = full_exit_cost
                elif take_profit_pct > 0.0 and (
                    (
                        pos.credit_per_unit > 0.0
                        and pos.credit_per_unit
                        - pos.close_debit_per_unit
                        - full_exit_cost
                        >= take_profit_pct * pos.credit_per_unit
                    )
                    or (
                        pos.credit_per_unit < 0.0
                        and (-pos.close_debit_per_unit)
                        - (-pos.credit_per_unit)
                        - full_exit_cost
                        >= take_profit_pct * (-pos.credit_per_unit)
                    )
                ):
                    reason = "take_profit"
                    exit_cost_per_unit = full_exit_cost

            if reason is not None:
                exit_fee = pos.units * exit_cost_per_unit
                realized_pnl = (
                    pos.units * (pos.credit_per_unit - pos.close_debit_per_unit)
                    - pos.entry_fee
                    - exit_fee
                )
                cash += pos.units * (-pos.close_debit_per_unit) - exit_fee
                if reason == "early_assign":
                    assignments += 1
                trades.append(
                    engine.TradeFill(
                        date=t,
                        symbol=symbol,
                        side="SELL",
                        size=pos.units,
                        price=spot,
                        pnl=realized_pnl,
                        fee=exit_fee,
                    )
                )
                cycle_returns[pos.entry_date] = realized_pnl / pos.entry_equity
                turnover[t] += pos.units * pos.width / max(cash, 1e-9)
                pos = None
                # equity is now exactly cash; keep nav current so a same-bar
                # re-entry is sized on post-loss equity, not yesterday's nav
                nav = cash

        eff_structure: Structure | None = structure
        if struct_s is not None:
            raw_struct = struct_s[t]
            if not isinstance(raw_struct, str):
                eff_structure = None
            else:
                raw_struct = raw_struct.strip()
                if raw_struct == "":
                    eff_structure = None
                elif raw_struct in _STRUCTURE_VALUES:
                    eff_structure = cast(Structure, raw_struct)

        if (
            pos is None
            and bool(sig[t])
            and eff_structure is not None
            and math.isfinite(iv_entry[t])
            and iv_entry[t] > 0.0
        ):
            future = idx[(idx - t).days >= dte_days]
            if len(future) > 0:
                expiry = future[0]
                actual_dte = (expiry - t).days
                dvol_in = float(iv_entry[t])
                legs = _structure_legs(
                    eff_structure,
                    spot,
                    actual_dte / 365.0,
                    dvol_in,
                    short_delta,
                    wing_delta,
                    surface,
                )
                mids = [
                    _leg_mid(leg, spot, dvol_in, actual_dte, surface) for leg in legs
                ]
                credit_per_unit = _close_debit(legs, mids)
                entry_cost_per_unit = sum(cost.leg_cost(m, spot) for m in mids)
                is_debit = is_debit_structure(eff_structure)
                debit_per_unit = -credit_per_unit
                eligible = (
                    debit_per_unit > 0.0
                    if is_debit
                    else credit_per_unit > entry_cost_per_unit
                )
                if eligible:
                    if is_debit:
                        width = debit_per_unit
                        max_loss_per_unit = max(
                            debit_per_unit + entry_cost_per_unit, 1e-9
                        )
                        units = min(
                            (max_loss_pct * nav) / max_loss_per_unit,
                            nav / max_loss_per_unit,
                        )
                    else:
                        width = _width(legs)
                        max_loss_per_unit = max(
                            width - (credit_per_unit - entry_cost_per_unit), 1e-9
                        )
                        units = min(
                            (max_loss_pct * nav) / max_loss_per_unit,
                            nav / max(width, 1e-9),
                        )
                    entry_fee = units * entry_cost_per_unit
                    cash += units * credit_per_unit - entry_fee
                    pos = _Position(
                        entry_date=t,
                        expiry=expiry,
                        legs=legs,
                        units=units,
                        width=width,
                        credit_per_unit=credit_per_unit,
                        entry_fee=entry_fee,
                        entry_equity=nav,
                        iv_entry=dvol_in,
                        # liability exists from entry: nav_equity counts the
                        # received premium against the debit to close
                        close_debit_per_unit=credit_per_unit,
                    )
                    entry_mask[t] = True
                    turnover[t] += units * width / nav
                    trades.append(
                        engine.TradeFill(
                            date=t,
                            symbol=symbol,
                            side="BUY",
                            size=units,
                            price=spot,
                            pnl=0.0,
                            fee=entry_fee,
                        )
                    )

        nav_equity[t] = cash - (
            pos.units * pos.close_debit_per_unit if pos is not None else 0.0
        )
        if pos is not None and nav_equity[t] > 0.0:
            exposure[t] = pos.units * pos.width / nav_equity[t]
        nav = float(nav_equity[t])

    if collateral_apy > 0.0:
        equity = nav_equity * (1.0 + collateral_apy / 252.0) ** np.arange(len(idx))
    else:
        equity = nav_equity.copy()

    weights = pd.DataFrame({symbol: exposure}, index=idx)
    result = engine.BacktestResult(
        equity=equity,
        weights=weights,
        turnover=turnover,
        exposure=exposure,
        trades=trades,
        nav_equity=nav_equity,
        held_weights=pd.DataFrame({symbol: exposure}, index=idx),
        gross_exposure=exposure,
    )
    return OptionsRunMeta(
        result=result,
        entry_mask=entry_mask,
        cycle_returns=pd.Series(cycle_returns, dtype=float),
        assignments=assignments,
    )
