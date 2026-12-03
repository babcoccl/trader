"""Regime-matched IBIT/BTC VRP options shadow sleeve (spec P4.2b).

Shadow Sleeve #2 running side-by-side with the untouched ``vrp_condor``
sleeve, promoting the P4.2 ``vol_vrp_regime_options`` preset:
- ``uptrend`` -> 20-delta/10-delta put credit spread,
- ``mixed`` -> 20-delta/10-delta iron condor,
- ``downtrend`` -> cash (flat).

Same causal T-1 lifecycle as ``vrp_condor`` (idempotent per UTC day, US
weekday only, collateral APY accrual, MTM/expiry/early-assign/50%-TP
exits), plus Davey's ``-8.6%`` quit-point drawdown guard: once the
sleeve's equity drawdown from its historical peak breaches the limit, no
new cycles are opened (open positions still manage and close normally).
Logs ``ShadowTrade`` and ``ShadowMark`` rows only — never places orders.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from trader.backtest.options_pricing import (
    DEFAULT_SURFACE,
    bs_delta,
    strike_for_delta,
    strike_iv,
)
from trader.core.clock import Clock
from trader.ledger.models import ShadowMark, ShadowTrade
from trader.shadow import book, data
from trader.shadow.vrp_condor import (
    COLLATERAL_APY,
    DTE_DAYS,
    DVOL_MIN_HISTORY,
    DVOL_PCT_WINDOW,
    EARLY_ASSIGN_DELTA,
    MAX_LOSS_PCT,
    MIN_DVOL,
    MIN_DVOL_PCT,
    SHORT_DELTA,
    TAKE_PROFIT_PCT,
    WING_DELTA,
    QuoteProvider,
    _close_debit,
    _condor_width,
    _dvol_stats,
    _leg_quote,
    _next_us_expiry,
)
from trader.shadow.vrp_condor import (
    _build_condor_legs as _vrp_build_condor_legs,
)

NAME = "vrp_regime_options"
SYMBOL = "BTC-USD"
EXECUTION_TARGET = "IBIT"
DESCRIPTION = (
    "Regime-matched IBIT/BTC VRP options shadow sleeve: put credit spread "
    "in uptrend, iron condor in mixed, flat in downtrend, with Davey "
    "-8.6% quit-point drawdown guard (5% max loss, 50% TP, 4% T-bill collateral)."
)

# Davey 2,500-run Monte Carlo quit-point drawdown from P4.2.
QUIT_DD_LIMIT = -0.086


def _build_put_credit_legs(
    spot: float, dvol: float, dte_days: int
) -> list[dict[str, Any]]:
    """2-leg 20-delta short put + 10-delta long put credit spread."""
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
    ]


def _put_credit_width(legs: list[dict[str, Any]]) -> float:
    strikes = sorted(float(leg["strike"]) for leg in legs if leg["side"] == "put")
    return strikes[1] - strikes[0] if len(strikes) == 2 else 0.0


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


def _peak_equity(session: Session) -> float:
    """Historical peak equity for this sleeve, floored at starting capital."""
    peak = session.scalar(
        select(func.max(ShadowMark.equity_usd)).where(ShadowMark.sleeve == NAME)
    )
    start = float(book.START_USD)
    if peak is None:
        return start
    return max(float(peak), start)


def run(
    session: Session,
    clock: Clock,
    *,
    quote_provider: QuoteProvider | None = None,
) -> ShadowMark | None:
    """Run one daily shadow mark/cycle step for ``vrp_regime_options``."""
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
        max_eq = max(_peak_equity(session), nav)
        dd = (nav / max_eq) - 1.0 if max_eq > 0.0 else 0.0
        mark = ShadowMark(
            sleeve=NAME,
            day=today.date(),
            equity_usd=Decimal(str(round(nav, 8))),
            cash_usd=Decimal(str(round(cash, 8))),
            exposure_usd=Decimal(str(round(exposure, 8))),
            open_trades=open_count,
            closed_trades=int(closed_count),
            note="weekend",
            details={
                "target": EXECUTION_TARGET,
                "dvol": dvol_close,
                "drawdown_from_peak": dd,
                "quit_dd_limit": QUIT_DD_LIMIT,
                "quit_dd_breached": bool(dd <= QUIT_DD_LIMIT),
            },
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

    # Davey quit-point guard: drawdown from historical peak equity.
    max_eq = max(_peak_equity(session), nav)
    dd = (nav / max_eq) - 1.0 if max_eq > 0.0 else 0.0
    quit_dd_breached = bool(dd <= QUIT_DD_LIMIT)

    if open_trade is None:
        dvol_ok = (
            dvol_close >= MIN_DVOL and dvol_pct is not None and dvol_pct >= MIN_DVOL_PCT
        )
        if quit_dd_breached:
            halt_msg = f"halted: quit_dd_breached ({dd:.1%} <= -8.6%)"
            note = f"{note}; {halt_msg}" if note else halt_msg
        elif dvol_ok and reg.trend in ("uptrend", "mixed"):
            structure = "put_credit" if reg.trend == "uptrend" else "iron_condor"
            expiry = _next_us_expiry(today.date(), DTE_DAYS)
            actual_dte = (expiry - today.date()).days
            if structure == "put_credit":
                legs = _build_put_credit_legs(spot, dvol_close, actual_dte)
            else:
                legs = _vrp_build_condor_legs(spot, dvol_close, actual_dte)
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
                if structure == "put_credit":
                    width = _put_credit_width(legs)
                else:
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
                        "structure": structure,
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
                    f"opened {actual_dte}d {structure} "
                    f"dvol={dvol_close:.0%} pct={pct_lbl}"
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
    # Mark-time drawdown uses the final nav (post entry/exit fees) so the
    # digest quit alert reflects same-day fee-driven breaches; the entry
    # guard above intentionally uses the pre-entry drawdown.
    max_eq_mark = max(_peak_equity(session), nav)
    dd_mark = (nav / max_eq_mark) - 1.0 if max_eq_mark > 0.0 else 0.0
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
            "drawdown_from_peak": dd_mark,
            "quit_dd_limit": QUIT_DD_LIMIT,
            "quit_dd_breached": bool(dd_mark <= QUIT_DD_LIMIT) or quit_dd_breached,
        },
    )
    session.add(mark)
    session.flush()
    return mark


# Re-exported so tests and callers can introspect reused constants without
# importing the sibling sleeve module directly.
__all__ = [
    "COLLATERAL_APY",
    "DESCRIPTION",
    "DTE_DAYS",
    "DVOL_MIN_HISTORY",
    "DVOL_PCT_WINDOW",
    "EARLY_ASSIGN_DELTA",
    "EXECUTION_TARGET",
    "MAX_LOSS_PCT",
    "MIN_DVOL",
    "MIN_DVOL_PCT",
    "NAME",
    "QUIT_DD_LIMIT",
    "SHORT_DELTA",
    "SYMBOL",
    "TAKE_PROFIT_PCT",
    "WING_DELTA",
    "QuoteProvider",
    "run",
]
