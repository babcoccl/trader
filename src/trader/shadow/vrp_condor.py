"""Defined-risk IBIT/BTC VRP iron condor shadow sleeve (spec P3.3).

Mirrors the Research Gate 2 & P2.11 champion (``vol_vrp_condor``):
- Causal T-1 inputs: ``regime == "mixed"``, ``dvol >= 0.45``, and trailing
  252-day ``dvol`` percentile >= ``0.50`` (min 60 days history).
- Opens a 7-DTE 20-delta / 10-delta defined-risk iron condor on US weekdays,
  sized to ``5%`` max-loss per cycle, with ``50%`` take-profit, ``|delta| >= 0.85``
  early-assignment guard at <= 2 DTE, and ``4%`` idle collateral APY.
- Logs ``ShadowTrade`` and ``ShadowMark`` rows only — never places orders.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from trader.backtest.costs import OptionsCostModel
from trader.backtest.options_pricing import (
    DEFAULT_SURFACE,
    OptionSide,
    bs_delta,
    bs_price,
    strike_for_delta,
    strike_iv,
)
from trader.core.clock import Clock
from trader.ledger.models import ShadowMark, ShadowTrade, VolIndex
from trader.shadow import book, data

NAME = "vrp_condor"
SYMBOL = "BTC-USD"
EXECUTION_TARGET = "IBIT"
DESCRIPTION = (
    "Defined-risk 7-DTE 20d/10d iron condor shadow sleeve on BTC/IBIT when "
    "regime is mixed, DVOL >= 45%, and 252d DVOL percentile >= 50% "
    "(5% max loss, 50% TP, 4% T-bill collateral)."
)

# Locked Research Gate 2 & P2.11 constants.
MIN_DVOL = 0.45
MIN_DVOL_PCT = 0.50
DVOL_PCT_WINDOW = 252
DVOL_MIN_HISTORY = 60
DTE_DAYS = 7
SHORT_DELTA = 0.20
WING_DELTA = 0.10
MAX_LOSS_PCT = 0.05
TAKE_PROFIT_PCT = 0.50
EARLY_ASSIGN_DELTA = 0.85
COLLATERAL_APY = 0.04
COST = OptionsCostModel(spread_pct=0.06)
QuoteProvider = Callable[[date, date, str, float], tuple[float, float] | None]


def _next_us_expiry(entry_day: date, dte_days: int = DTE_DAYS) -> date:
    exp = entry_day + timedelta(days=dte_days)
    while exp.weekday() >= 5:
        exp += timedelta(days=1)
    return exp


def _build_condor_legs(spot: float, dvol: float, dte_days: int) -> list[dict[str, Any]]:
    t_years = dte_days / 365.0
    return [
        {
            "side": "put",
            "is_short": True,
            "strike": strike_for_delta(
                spot, t_years, dvol, SHORT_DELTA, "put", DEFAULT_SURFACE
            ),
        },
        {
            "side": "put",
            "is_short": False,
            "strike": strike_for_delta(
                spot, t_years, dvol, WING_DELTA, "put", DEFAULT_SURFACE
            ),
        },
        {
            "side": "call",
            "is_short": True,
            "strike": strike_for_delta(
                spot, t_years, dvol, SHORT_DELTA, "call", DEFAULT_SURFACE
            ),
        },
        {
            "side": "call",
            "is_short": False,
            "strike": strike_for_delta(
                spot, t_years, dvol, WING_DELTA, "call", DEFAULT_SURFACE
            ),
        },
    ]


def _leg_mid(leg: dict[str, Any], spot: float, dvol: float, rem_days: int) -> float:
    side: OptionSide = "call" if leg["side"] == "call" else "put"
    strike = float(leg["strike"])
    if rem_days <= 0:
        return bs_price(spot, strike, 0.0, 0.0, side)
    iv = strike_iv(dvol, spot, strike, rem_days, DEFAULT_SURFACE)
    return bs_price(spot, strike, rem_days / 365.0, iv, side)


def _leg_quote(
    leg: dict[str, Any],
    day: date,
    expiry: date,
    spot: float,
    dvol: float,
    rem_days: int,
    quote_provider: QuoteProvider | None = None,
) -> tuple[float, float]:
    """Return ``(mid, per_unit_cost)`` via ``quote_provider`` or parametric BS."""
    if quote_provider is not None:
        q = quote_provider(day, expiry, str(leg["side"]), float(leg["strike"]))
        if q is not None and len(q) == 2:
            bid, ask = float(q[0]), float(q[1])
            if ask > 0.0 and ask >= bid >= 0.0:
                mid = 0.5 * (bid + ask)
                half_spread = 0.5 * (ask - bid)
                return mid, half_spread + COST.commission_pct_spot * spot
    mid = _leg_mid(leg, spot, dvol, rem_days)
    return mid, COST.leg_cost(mid, spot)


def _close_debit(legs: list[dict[str, Any]], mids: list[float]) -> float:
    return sum(m if leg["is_short"] else -m for leg, m in zip(legs, mids, strict=True))


def _condor_width(legs: list[dict[str, Any]]) -> float:
    puts = sorted(float(leg["strike"]) for leg in legs if leg["side"] == "put")
    calls = sorted(float(leg["strike"]) for leg in legs if leg["side"] == "call")
    w = 0.0
    if len(puts) == 2:
        w = max(w, puts[1] - puts[0])
    if len(calls) == 2:
        w = max(w, calls[1] - calls[0])
    return w


def _latest_cash(session: Session) -> float:
    last_mark = session.scalars(
        select(ShadowMark)
        .where(ShadowMark.sleeve == NAME)
        .order_by(ShadowMark.day.desc(), ShadowMark.id.desc())
        .limit(1)
    ).first()
    if last_mark is not None:
        return float(last_mark.cash_usd)
    return float(book.START_USD)


def _dvol_stats(session: Session, today: datetime) -> tuple[float, float | None] | None:
    rows = list(
        session.scalars(
            select(VolIndex)
            .where(VolIndex.symbol == SYMBOL, VolIndex.time < today)
            .order_by(VolIndex.time.desc())
            .limit(DVOL_PCT_WINDOW)
        )
    )
    if not rows:
        return None
    closes = [float(r.close) for r in reversed(rows)]
    dvol_close = closes[-1]
    if len(closes) < DVOL_MIN_HISTORY:
        return dvol_close, None
    pct = sum(1 for v in closes if v <= dvol_close) / len(closes)
    return dvol_close, pct


def run(
    session: Session,
    clock: Clock,
    *,
    quote_provider: QuoteProvider | None = None,
) -> ShadowMark | None:
    """Run one daily shadow mark/cycle step for ``vrp_condor``."""
    now = clock.now()
    today = datetime(now.year, now.month, now.day, tzinfo=UTC)
    if book.marked(session, NAME, today.date()):
        return None

    reg = data.regime_today(session, SYMBOL, today)
    spot_dec = data.price(session, SYMBOL, now)
    dvol_info = _dvol_stats(session, today)
    if reg is None or spot_dec is None or dvol_info is None:
        return None

    spot = float(spot_dec)
    dvol_close, dvol_pct = dvol_info

    cash = _latest_cash(session)
    if cash > 0.0:
        cash *= 1.0 + COLLATERAL_APY / 365.0

    open_list = book.open_trades(session, NAME, SYMBOL)
    open_trade: ShadowTrade | None = open_list[0] if open_list else None

    if today.weekday() >= 5:
        if open_trade is not None:
            details = dict(open_trade.details or {})
            units = float(details.get("units", 0.0))
            width = float(details.get("width", 0.0))
            mtm_debit = float(details.get("close_debit_per_unit", 0.0))
            nav = cash - units * mtm_debit
            exposure = units * width
            open_count = 1
        else:
            nav = cash
            exposure = 0.0
            open_count = 0
        closed_count = (
            session.scalar(
                select(func.count())
                .select_from(ShadowTrade)
                .where(ShadowTrade.sleeve == NAME, ShadowTrade.closed_at.is_not(None))
            )
            or 0
        )
        mark = ShadowMark(
            sleeve=NAME,
            day=today.date(),
            equity_usd=Decimal(str(round(nav, 8))),
            cash_usd=Decimal(str(round(cash, 8))),
            exposure_usd=Decimal(str(round(exposure, 8))),
            open_trades=open_count,
            closed_trades=int(closed_count),
            note="weekend",
            details={"target": EXECUTION_TARGET, "dvol": dvol_close},
        )
        session.add(mark)
        session.flush()
        return mark

    note = ""
    nav = cash
    exposure = 0.0

    if open_trade is not None:
        details = dict(open_trade.details or {})
        expiry = date.fromisoformat(str(details["expiry"]))
        legs: list[dict[str, Any]] = list(details["legs"])
        units = float(details["units"])
        width = float(details["width"])
        credit_per_unit = float(details["credit_per_unit"])
        entry_fee = float(details["entry_fee"])
        entry_equity = float(details["entry_equity"])

        rem_days = max(0, (expiry - today.date()).days)
        at_expiry = today.date() >= expiry
        quotes = [
            _leg_quote(
                leg,
                today.date(),
                expiry,
                spot,
                dvol_close,
                0 if at_expiry else rem_days,
                quote_provider=quote_provider,
            )
            for leg in legs
        ]
        mids = [q[0] for q in quotes]
        leg_costs = [q[1] for q in quotes]
        mtm_debit = _close_debit(legs, mids)

        reason: str | None = None
        exit_cost_per_unit = 0.0
        if at_expiry:
            reason = "expiry"
            exit_cost_per_unit = sum(
                c for m, c in zip(mids, leg_costs, strict=True) if m > 0.0
            )
        else:
            deep_short = any(
                leg["is_short"]
                and abs(
                    bs_delta(
                        spot,
                        float(leg["strike"]),
                        rem_days / 365.0,
                        strike_iv(
                            dvol_close,
                            spot,
                            float(leg["strike"]),
                            rem_days,
                            DEFAULT_SURFACE,
                        ),
                        "call" if leg["side"] == "call" else "put",
                    )
                )
                >= EARLY_ASSIGN_DELTA
                for leg in legs
            )
            full_exit_cost = sum(leg_costs)
            if rem_days <= 2 and deep_short:
                reason = "early_assign"
                exit_cost_per_unit = full_exit_cost
            elif (
                credit_per_unit - mtm_debit - full_exit_cost
                >= TAKE_PROFIT_PCT * credit_per_unit
            ):
                reason = "take_profit"
                exit_cost_per_unit = full_exit_cost

        if reason is not None:
            exit_fee = units * exit_cost_per_unit
            realized_pnl = units * (credit_per_unit - mtm_debit) - entry_fee - exit_fee
            cash += units * (-mtm_debit) - exit_fee
            open_trade.closed_at = now
            open_trade.exit_price = Decimal(str(spot))
            open_trade.exit_fee_usd = Decimal(str(round(exit_fee, 8)))
            open_trade.pnl_usd = Decimal(str(round(realized_pnl, 8)))
            open_trade.exit_reason = reason
            open_trade.details = {
                **details,
                "close_debit_per_unit": mtm_debit,
                "exit_dvol": dvol_close,
            }
            session.flush()
            open_trade = None
            nav = cash
            ret_pct = realized_pnl / max(entry_equity, 1e-9)
            note = (
                f"closed {reason} pnl={'-' if realized_pnl < 0 else '+'}"
                f"${abs(realized_pnl):,.2f} ({ret_pct:+.2%})"
            )
        else:
            open_trade.details = {**details, "close_debit_per_unit": mtm_debit}
            session.flush()
            nav = cash - units * mtm_debit
            exposure = units * width
            unrealized = units * (credit_per_unit - mtm_debit) - entry_fee
            mtm_pct = unrealized / max(entry_equity, 1e-9)
            note = f"holding {rem_days}d left mtm={mtm_pct:+.2%}"

    if open_trade is None:
        gate_ok = (
            reg.trend == "mixed"
            and dvol_close >= MIN_DVOL
            and dvol_pct is not None
            and dvol_pct >= MIN_DVOL_PCT
        )
        if gate_ok:
            expiry = _next_us_expiry(today.date(), DTE_DAYS)
            actual_dte = (expiry - today.date()).days
            legs = _build_condor_legs(spot, dvol_close, actual_dte)
            quotes = [
                _leg_quote(
                    leg,
                    today.date(),
                    expiry,
                    spot,
                    dvol_close,
                    actual_dte,
                    quote_provider=quote_provider,
                )
                for leg in legs
            ]
            mids = [q[0] for q in quotes]
            credit_per_unit = _close_debit(legs, mids)
            entry_cost_per_unit = sum(q[1] for q in quotes)
            if credit_per_unit > entry_cost_per_unit:
                width = _condor_width(legs)
                max_loss_per_unit = max(
                    width - (credit_per_unit - entry_cost_per_unit), 1e-9
                )
                units = min(
                    (MAX_LOSS_PCT * nav) / max_loss_per_unit,
                    nav / max(width, 1e-9),
                )
                entry_fee = units * entry_cost_per_unit
                entry_equity = nav
                cash += units * credit_per_unit - entry_fee
                nav = cash - units * credit_per_unit
                exposure = units * width
                open_trade = ShadowTrade(
                    sleeve=NAME,
                    symbol=SYMBOL,
                    opened_at=now,
                    entry_price=Decimal(str(spot)),
                    quantity=Decimal(str(round(units, 8))),
                    cost_usd=Decimal(str(round(units * width, 8))),
                    entry_fee_usd=Decimal(str(round(entry_fee, 8))),
                    details={
                        "target": EXECUTION_TARGET,
                        "expiry": expiry.isoformat(),
                        "legs": legs,
                        "units": units,
                        "width": width,
                        "credit_per_unit": credit_per_unit,
                        "close_debit_per_unit": credit_per_unit,
                        "entry_fee": entry_fee,
                        "entry_equity": entry_equity,
                        "dvol_entry": dvol_close,
                        "cash_before_mtm": cash,
                    },
                )
                session.add(open_trade)
                session.flush()
                pct_lbl = f"{dvol_pct:.0%}" if dvol_pct is not None else "n/a"
                open_msg = (
                    f"opened {actual_dte}d condor dvol={dvol_close:.0%} pct={pct_lbl}"
                )
                note = f"{note}; {open_msg}" if note else open_msg
        if not note:
            pct_lbl = f"{dvol_pct:.0%}" if dvol_pct is not None else "n/a"
            note = f"flat regime={reg.trend} dvol={dvol_close:.0%} pct={pct_lbl}"

    closed_count = (
        session.scalar(
            select(func.count())
            .select_from(ShadowTrade)
            .where(ShadowTrade.sleeve == NAME, ShadowTrade.closed_at.is_not(None))
        )
        or 0
    )
    mark = ShadowMark(
        sleeve=NAME,
        day=today.date(),
        equity_usd=Decimal(str(round(nav, 8))),
        cash_usd=Decimal(str(round(cash, 8))),
        exposure_usd=Decimal(str(round(exposure, 8))),
        open_trades=1 if open_trade is not None else 0,
        closed_trades=int(closed_count),
        note=note,
        details={
            "target": EXECUTION_TARGET,
            "regime": reg.trend,
            "dvol": dvol_close,
            "dvol_pct": dvol_pct,
        },
    )
    session.add(mark)
    session.flush()
    return mark
