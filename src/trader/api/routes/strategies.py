"""GET /api/strategies: unified paper/live strategy registry (spec P7.0).

Read-only: every number derives from equity snapshots, ledger rows and
the isolated options paper ledger (``shadow_marks``/``shadow_trades``
for ``vrp_regime_options``). Nothing here can place a real or paper
order. Retired shadow sleeves (``dip``, ``funding``, ``grid``,
``vrp_condor``) never appear, whatever history Postgres still holds.
"""

import math
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pandas as pd
from fastapi import APIRouter
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from trader.api.auth import AuthRequired
from trader.api.routes import SessionDep, latest_prices
from trader.api.routes.reports import BASELINE_SYMBOLS, _baseline_at, _daily_closes
from trader.api.schemas import (
    IncubationConePointOut,
    OptionLegOut,
    PortfolioRollupOut,
    PortfolioSeriesPointOut,
    StrategiesOut,
    StrategyClosedTradeOut,
    StrategyGateStateOut,
    StrategyIncubationOut,
    StrategyOut,
    StrategyPositionOut,
    StrategySeriesPointOut,
)
from trader.core.config import get_settings
from trader.ledger import accounting
from trader.ledger.models import (
    Decision,
    EquitySnapshot,
    Fill,
    Order,
    Plan,
    ShadowMark,
    ShadowTrade,
)

router = APIRouter(dependencies=[AuthRequired])

SPOT_TARGET_WEIGHT = 0.80
OPTIONS_TARGET_WEIGHT = 0.20
SPOT_RISK_LIMIT = -0.35
OPTIONS_QUIT_LIMIT = -0.086
INCUBATION_DAYS = 56
DEFAULT_START_USD = Decimal("10000")

# Validated P5.2 80/20 portfolio Monte-Carlo cone parameters.
CONE_MU = 0.194
CONE_SIGMA = 0.194
Z_P10 = -1.281551565545
Z_P90 = 1.281551565545

SPOT_ID = "regime_composite"
OPTIONS_ID = "vrp_regime_options"
SPOT_TITLE = "Regime-composite cross-sectional momentum"
SPOT_DESCRIPTION = (
    "Validated 80% portfolio sleeve: cross-sectional momentum with the "
    "regime gate (trend in uptrend, dip in mixed, cash in downtrend), "
    "risk-managed by the 35% drawdown halt."
)
OPTIONS_TITLE = "Regime-matched IBIT/BTC VRP options"
TP_TARGET_PCT = 0.5
MAX_RISK_PCT = 0.05
LIVE_STOP_STATUSES = ("pending", "approved", "completed")


def _cone_return(day: int, z: float) -> float:
    """Lognormal Monte-Carlo cone return fraction ``day`` days in."""
    if day <= 0:
        return 0.0
    t = day / 365.0
    return (
        math.exp(
            (CONE_MU - 0.5 * CONE_SIGMA * CONE_SIGMA) * t
            + z * CONE_SIGMA * math.sqrt(t)
        )
        - 1.0
    )


def _next_month_start(today: date) -> date:
    return date(today.year + (1 if today.month == 12 else 0), (today.month % 12) + 1, 1)


def _incubation(started_on: date | None, today: date) -> StrategyIncubationOut:
    if started_on is None:
        return StrategyIncubationOut(
            started_on=None,
            days_elapsed=0,
            progress_pct=0.0,
            status="not_started",
        )
    elapsed = max(0, (today - started_on).days)
    progress = min(1.0, elapsed / INCUBATION_DAYS)
    return StrategyIncubationOut(
        started_on=started_on,
        days_elapsed=elapsed,
        progress_pct=progress,
        status="ready" if elapsed >= INCUBATION_DAYS else "incubating",
    )


def _daily_close_snaps(session: Session, mode: str) -> list[tuple[date, Decimal]]:
    """One closing equity snapshot per UTC day (latest ``time, id``)."""
    rows = list(
        session.scalars(
            select(EquitySnapshot)
            .where(EquitySnapshot.mode == mode)
            .order_by(EquitySnapshot.time, EquitySnapshot.id)
        )
    )
    by_day: dict[date, Decimal] = {}
    for row in rows:
        by_day[row.time.date()] = row.equity_usd
    return sorted(by_day.items())


def _series_from(
    points: list[tuple[date, Decimal]], floor: Decimal | None = None
) -> list[StrategySeriesPointOut]:
    out: list[StrategySeriesPointOut] = []
    peak: Decimal | None = floor
    for day, equity in points:
        if peak is None or equity > peak:
            peak = equity
        out.append(
            StrategySeriesPointOut(
                day=day,
                equity_usd=equity,
                drawdown_pct=float(equity / peak - 1) if peak else 0.0,
            )
        )
    return out


def _spot_positions(
    session: Session, mode: str, prices: dict[str, Decimal]
) -> list[StrategyPositionOut]:
    """Holdings with cost basis and active plan stop, as in positions.py."""
    equity = accounting.equity(session, mode, prices) if prices else None
    out: list[StrategyPositionOut] = []
    for asset, qty in sorted(accounting.positions(session, mode).items()):
        symbol = f"{asset}-USD"
        price = prices.get(symbol)
        value = qty * price if price is not None else None
        share = float(value / equity) if value is not None and equity else None
        avg_cost = accounting.cost_basis(session, mode, symbol)
        gain = (price - avg_cost) * qty if price is not None else None
        plan = session.scalars(
            select(Plan)
            .where(
                Plan.symbol == symbol,
                Plan.stop_price.is_not(None),
                Plan.status.in_(LIVE_STOP_STATUSES),
                select(Order.id)
                .where(
                    Order.plan_id == Plan.id,
                    Order.symbol == symbol,
                    Order.status.in_(("filled", "partially_filled")),
                    Order.shadow.is_(False),
                )
                .exists(),
            )
            .order_by(Plan.id.desc())
            .limit(1)
        ).first()
        out.append(
            StrategyPositionOut(
                symbol=symbol,
                kind="spot",
                quantity=qty,
                entry_price=avg_cost if avg_cost else None,
                mark_price=price,
                value_usd=value,
                weight=share,
                unrealized_pnl_usd=gain,
                stop_price=plan.stop_price if plan else None,
            )
        )
    return out


def _sell_stats(session: Session, mode: str) -> tuple[int, int]:
    """(closed_trades, winning_trades) over filled non-shadow sell orders.

    A sell counts as winning when its volume-weighted average fill price
    exceeds the position's average cost basis (fees included) replayed up
    to that sale — the same accounting ``cost_basis`` uses.
    """
    rows = session.execute(
        select(Fill, Order)
        .join(Order, Fill.order_id == Order.id)
        .where(Order.mode == mode, Order.shadow.is_(False))
        .order_by(Fill.time, Fill.id)
    ).all()
    state: dict[str, list[Decimal]] = {}  # symbol -> [held, total_cost]
    # order id -> [notional, qty, cost basis before the order's first fill]
    sells: dict[int, list[Decimal]] = {}
    for fill, order in rows:
        base = order.symbol.split("-", 1)[0]
        held, cost = state.get(order.symbol, [Decimal(0), Decimal(0)])
        base_fee = fill.fee if fill.fee_currency == base else Decimal(0)
        quote_fee = fill.fee - base_fee
        if order.side == "buy":
            cost += fill.price * fill.quantity + quote_fee
            held += fill.quantity - base_fee
        else:
            if order.id not in sells:
                sells[order.id] = [
                    Decimal(0),
                    Decimal(0),
                    cost / held if held else Decimal(0),
                ]
            entry = sells[order.id]
            entry[0] += fill.price * fill.quantity
            entry[1] += fill.quantity
            avg = cost / held if held else Decimal(0)
            held -= fill.quantity + base_fee
            cost = avg * held if held > 0 else Decimal(0)
        state[order.symbol] = [held, cost]
    closed = 0
    winning = 0
    for notional, qty, basis in sells.values():
        if qty == 0:
            continue
        closed += 1
        if basis > 0 and notional / qty > basis:
            winning += 1
    return closed, winning


def _spot_strategy(session: Session, today: date) -> StrategyOut:
    mode = get_settings().mode
    points = _daily_close_snaps(session, mode)
    series = _series_from(points)
    start = series[0].equity_usd if series else DEFAULT_START_USD
    equity = series[-1].equity_usd if series else None
    drawdown = series[-1].drawdown_pct if series else None
    worst = min((p.drawdown_pct for p in series), default=None)
    prices = latest_prices(session)
    positions = _spot_positions(session, mode, prices)

    decision = session.scalars(
        select(Decision)
        .where(Decision.cycle == "daily", Decision.symbol == "BTC-USD")
        .order_by(Decision.ran_at.desc(), Decision.id.desc())
        .limit(1)
    ).first()
    regime: str | None = None
    rules_positive: int | None = None
    if decision is not None:
        details = decision.details or {}
        reg = details.get("regime") or {}
        regime = reg.get("trend")
        rp = details.get("rules_positive")
        if rp is None:
            # Daily decisions store the individual rule values, not a
            # precomputed count: count the positive ones.
            rules = details.get("rules") or {}
            if rules:
                rp = sum(
                    1 for v in rules.values() if isinstance(v, (int, float)) and v > 0
                )
        rules_positive = int(rp) if rp is not None else None
    structure = (
        "trend" if regime == "uptrend" else ("dip" if regime == "mixed" else "cash")
    )
    gate = StrategyGateStateOut(
        regime=regime,
        rules_positive=rules_positive,
        dvol=None,
        dvol_pct=None,
        dvol_gate_passed=None,
        active_structure=structure,
        allowed_now=regime in ("uptrend", "mixed"),
    )

    fees = session.scalar(
        select(func.coalesce(func.sum(Fill.fee), 0))
        .select_from(Fill)
        .join(Order, Fill.order_id == Order.id)
        .where(
            Order.mode == mode,
            Order.shadow.is_(False),
            Fill.fee_currency == "USD",
        )
    )
    closed, winning = _sell_stats(session, mode)
    started = series[0].day if series else None
    return StrategyOut(
        id=SPOT_ID,
        title=SPOT_TITLE,
        description=SPOT_DESCRIPTION,
        sleeve_type="spot",
        mode=mode,
        target_weight=SPOT_TARGET_WEIGHT,
        current_weight=None,
        drift_pct=None,
        equity_usd=equity,
        starting_equity_usd=start,
        return_pct=(
            float(equity / start - 1) if equity is not None and start else None
        ),
        drawdown_pct=drawdown,
        worst_drawdown_pct=worst,
        risk_limit_pct=SPOT_RISK_LIMIT,
        risk_headroom_pct=(
            abs(SPOT_RISK_LIMIT) - abs(drawdown) if drawdown is not None else None
        ),
        closed_trades=closed,
        winning_trades=winning,
        fees_usd=Decimal(str(fees or 0)),
        last_updated=series[-1].day if series else None,
        incubation=_incubation(started, today),
        gate=gate,
        open_positions=positions,
        recent_closed=[],
        series=series,
    )


def _options_positions(
    session: Session, today: date, prices: dict[str, Decimal]
) -> list[StrategyPositionOut]:
    out: list[StrategyPositionOut] = []
    open_trades = list(
        session.scalars(
            select(ShadowTrade).where(
                ShadowTrade.sleeve == OPTIONS_ID, ShadowTrade.closed_at.is_(None)
            )
        )
    )
    mark_price = prices.get("BTC-USD")
    for t in open_trades:
        details = t.details or {}
        structure = details.get("structure")
        expiry: date | None = None
        if details.get("expiry"):
            expiry = date.fromisoformat(str(details["expiry"]))
        dte = max(0, (expiry - today).days) if expiry is not None else None
        legs = [
            OptionLegOut(
                side=leg["side"],
                is_short=bool(leg["is_short"]),
                strike=float(leg["strike"]),
            )
            for leg in details.get("legs", [])
        ]
        credit = details.get("credit_per_unit")
        debit = details.get("close_debit_per_unit")
        units = float(details.get("units", 0.0))
        entry_fee = float(details.get("entry_fee", 0.0))
        tp_progress: float | None = None
        if credit and credit > 0 and debit is not None:
            tp_progress = max(0.0, min(1.0, (credit - debit) / (0.5 * credit)))
        pnl: Decimal | None = None
        if credit is not None and debit is not None and units:
            pnl = Decimal(str(round(units * (credit - debit) - entry_fee, 2)))
        out.append(
            StrategyPositionOut(
                symbol=t.symbol,
                kind="option_cycle",
                quantity=t.quantity,
                entry_price=t.entry_price,
                mark_price=mark_price if mark_price is not None else t.entry_price,
                unrealized_pnl_usd=pnl,
                structure=structure,
                execution_target=details.get("target", "IBIT"),
                expiry=expiry,
                dte_days=dte,
                legs=legs,
                credit_per_unit=float(credit) if credit is not None else None,
                mtm_debit_per_unit=float(debit) if debit is not None else None,
                max_risk_pct=MAX_RISK_PCT,
                tp_target_pct=TP_TARGET_PCT,
                tp_progress_pct=tp_progress,
                opened_at=t.opened_at,
            )
        )
    return out


def _options_strategy(session: Session, today: date) -> StrategyOut:
    marks = list(
        session.scalars(
            select(ShadowMark)
            .where(ShadowMark.sleeve == OPTIONS_ID)
            .order_by(ShadowMark.day, ShadowMark.id)
        )
    )
    trades = list(
        session.scalars(select(ShadowTrade).where(ShadowTrade.sleeve == OPTIONS_ID))
    )
    points = [(m.day, m.equity_usd) for m in marks]
    series = _series_from(points, floor=DEFAULT_START_USD)
    start = DEFAULT_START_USD
    equity = series[-1].equity_usd if series else None
    drawdown = series[-1].drawdown_pct if series else None
    worst = min((p.drawdown_pct for p in series), default=None)

    closed = [t for t in trades if t.closed_at is not None]
    closed.sort(key=lambda t: (t.closed_at, t.id), reverse=True)
    recent: list[StrategyClosedTradeOut] = []
    for t in closed[:20]:
        if t.closed_at is None:
            continue
        dvol = (t.details or {}).get("dvol_entry")
        recent.append(
            StrategyClosedTradeOut(
                symbol=t.symbol,
                opened_at=t.opened_at,
                closed_at=t.closed_at,
                entry_price=t.entry_price,
                exit_price=t.exit_price,
                pnl_usd=t.pnl_usd,
                exit_reason=t.exit_reason,
                structure=(t.details or {}).get("structure"),
                dvol_entry=float(dvol) if dvol is not None else None,
            )
        )
    fees = sum(
        (t.entry_fee_usd + (t.exit_fee_usd or Decimal("0")) for t in trades),
        Decimal("0"),
    )

    last = marks[-1] if marks else None
    md = (last.details or {}) if last else {}
    dvol = md.get("dvol")
    dvol_pct = md.get("dvol_pct")
    quit_breached = bool(md.get("quit_dd_breached", False))
    regime = md.get("regime")
    gate_passed: bool | None = None
    if dvol is not None and dvol_pct is not None:
        gate_passed = bool(dvol >= 0.45 and dvol_pct >= 0.50)
    structure = (
        "put_credit"
        if regime == "uptrend"
        else ("iron_condor" if regime == "mixed" else "cash")
    )
    gate = StrategyGateStateOut(
        regime=regime,
        rules_positive=None,
        dvol=float(dvol) if dvol is not None else None,
        dvol_pct=float(dvol_pct) if dvol_pct is not None else None,
        dvol_gate_passed=gate_passed,
        active_structure=structure,
        allowed_now=bool(gate_passed)
        and regime in ("uptrend", "mixed")
        and not quit_breached,
        quit_dd_breached=quit_breached,
        note=last.note if last else None,
    )
    prices = latest_prices(session)
    started = series[0].day if series else None
    return StrategyOut(
        id=OPTIONS_ID,
        title=OPTIONS_TITLE,
        description=(
            "Validated 20% portfolio sleeve: put credit spread in uptrend, "
            "iron condor in mixed, flat in downtrend, with the Davey -8.6% "
            "quit-point guard, on the isolated options paper ledger."
        ),
        sleeve_type="options",
        mode="paper",
        target_weight=OPTIONS_TARGET_WEIGHT,
        current_weight=None,
        drift_pct=None,
        equity_usd=equity,
        starting_equity_usd=start,
        return_pct=(float(equity / start - 1) if equity is not None else None),
        drawdown_pct=drawdown,
        worst_drawdown_pct=worst,
        risk_limit_pct=OPTIONS_QUIT_LIMIT,
        risk_headroom_pct=(
            abs(OPTIONS_QUIT_LIMIT) - abs(drawdown) if drawdown is not None else None
        ),
        closed_trades=len(closed),
        winning_trades=sum(1 for t in closed if (t.pnl_usd or 0) > 0),
        fees_usd=fees,
        last_updated=series[-1].day if series else None,
        incubation=_incubation(started, today),
        gate=gate,
        open_positions=_options_positions(session, today, prices),
        recent_closed=recent,
        series=series,
    )


def _benchmarks(
    session: Session, days: list[date], base: Decimal
) -> dict[date, tuple[Decimal | None, Decimal | None]]:
    """Buy-and-hold BTC and 50/50 BTC+ETH benchmark values per day, scaled
    to ``base`` — the same logic as ``routes/reports.py``."""
    if not days:
        return {}
    start = datetime.combine(days[0], datetime.min.time(), tzinfo=UTC) - timedelta(
        days=2
    )
    end = datetime.combine(days[-1], datetime.min.time(), tzinfo=UTC) + timedelta(
        days=2
    )
    closes = {s: _daily_closes(session, s, start, end) for s in BASELINE_SYMBOLS}
    closes = {s: c for s, c in closes.items() if not c.empty}
    base0: dict[str, float] = {}
    first_ts = pd.Timestamp(datetime.combine(days[0], datetime.min.time(), tzinfo=UTC))
    for symbol, c in closes.items():
        first = _baseline_at(c, first_ts)
        if first is not None:
            base0[symbol] = first
    out: dict[date, tuple[Decimal | None, Decimal | None]] = {}
    for day in days:
        ts = pd.Timestamp(datetime.combine(day, datetime.min.time(), tzinfo=UTC))
        ratios = {}
        for s, c in closes.items():
            if s in base0:
                close = _baseline_at(c, ts)
                if close is not None:
                    ratios[s] = close / base0[s]
        btc = (
            Decimal(str(float(base) * ratios["BTC-USD"]))
            if "BTC-USD" in ratios
            else None
        )
        btc_eth = (
            Decimal(str(float(base) * sum(ratios.values()) / len(BASELINE_SYMBOLS)))
            if len(ratios) == len(BASELINE_SYMBOLS)
            else None
        )
        out[day] = (btc, btc_eth)
    return out


def _portfolio(
    session: Session,
    spot: StrategyOut,
    options: StrategyOut,
    today: date,
) -> PortfolioRollupOut:
    base = spot.starting_equity_usd or DEFAULT_START_USD
    spot_map = {p.day: p.equity_usd for p in spot.series}
    opt_map = {p.day: p.equity_usd for p in options.series}
    days = sorted(set(spot_map) | set(opt_map))
    benchmarks = _benchmarks(session, days, base)

    spot_start = spot.starting_equity_usd
    opt_start = options.starting_equity_usd
    series: list[PortfolioSeriesPointOut] = []
    peak: Decimal | None = None
    first_day = days[0] if days else None
    spot_eq: Decimal | None = None
    opt_eq: Decimal | None = None
    last_spot_scaled = Decimal("0.80") * base
    last_opt_scaled = Decimal("0.20") * base
    for day in days:
        spot_eq = spot_map.get(day, spot_eq)
        opt_eq = opt_map.get(day, opt_eq)
        s_eq = spot_eq if spot_eq is not None else spot_start
        o_eq = opt_eq if opt_eq is not None else opt_start
        # A zero first close (empty account at series start) has no
        # meaningful normalized return; treat it as flat rather than
        # dividing by zero.
        spot_ratio = s_eq / spot_start if spot_start else Decimal(1)
        opt_ratio = o_eq / opt_start if opt_start else Decimal(1)
        spot_scaled = Decimal("0.80") * base * spot_ratio
        opt_scaled = Decimal("0.20") * base * opt_ratio
        combined = spot_scaled + opt_scaled
        last_spot_scaled = spot_scaled
        last_opt_scaled = opt_scaled
        if peak is None or combined > peak:
            peak = combined
        elapsed = (day - first_day).days if first_day else 0
        btc, btc_eth = benchmarks.get(day, (None, None))
        series.append(
            PortfolioSeriesPointOut(
                day=day,
                combined_equity_usd=combined,
                spot_equity_usd=spot_scaled,
                options_equity_usd=opt_scaled,
                drawdown_pct=float(combined / peak - 1) if peak else 0.0,
                btc_benchmark_usd=btc,
                btc_eth_benchmark_usd=btc_eth,
                cone_p10_usd=base * Decimal(str(1 + _cone_return(elapsed, Z_P10))),
                cone_p50_usd=base * Decimal(str(1 + _cone_return(elapsed, 0.0))),
                cone_p90_usd=base * Decimal(str(1 + _cone_return(elapsed, Z_P90))),
            )
        )

    if series:
        last = series[-1]
        combined_now = last.combined_equity_usd
        spot_w = (
            float(last_spot_scaled / combined_now)
            if combined_now
            else SPOT_TARGET_WEIGHT
        )
        opt_w = (
            float(last_opt_scaled / combined_now)
            if combined_now
            else OPTIONS_TARGET_WEIGHT
        )
        combined_equity: Decimal | None = combined_now
        return_pct = float(combined_now / base - 1) if base else None
        drawdown = last.drawdown_pct
        in_cone: bool | None = bool(
            last.cone_p10_usd <= combined_now <= last.cone_p90_usd  # type: ignore[operator]
        )
    else:
        spot_w = SPOT_TARGET_WEIGHT
        opt_w = OPTIONS_TARGET_WEIGHT
        combined_equity = None
        return_pct = None
        drawdown = None
        in_cone = None

    spot.current_weight = spot_w
    spot.drift_pct = spot_w - SPOT_TARGET_WEIGHT
    options.current_weight = opt_w
    options.drift_pct = opt_w - OPTIONS_TARGET_WEIGHT

    starts = [
        s.incubation.started_on for s in (spot, options) if s.incubation.started_on
    ]
    incubation = _incubation(min(starts) if starts else None, today)
    next_rebal = _next_month_start(today)
    return PortfolioRollupOut(
        mode=get_settings().mode,
        combined_equity_usd=combined_equity,
        starting_equity_usd=base,
        return_pct=return_pct,
        drawdown_pct=drawdown,
        halt_limit_pct=SPOT_RISK_LIMIT,
        target_weights={SPOT_ID: SPOT_TARGET_WEIGHT, OPTIONS_ID: OPTIONS_TARGET_WEIGHT},
        actual_weights={SPOT_ID: spot_w, OPTIONS_ID: opt_w},
        max_drift_pct=max(
            abs(spot_w - SPOT_TARGET_WEIGHT), abs(opt_w - OPTIONS_TARGET_WEIGHT)
        ),
        days_until_rebalance=(next_rebal - today).days,
        next_rebalance_date=next_rebal,
        in_incubation_cone=in_cone,
        incubation=incubation,
        series=series,
        cone=[
            IncubationConePointOut(
                day=d,
                p10_pct=_cone_return(d, Z_P10),
                p50_pct=_cone_return(d, 0.0),
                p90_pct=_cone_return(d, Z_P90),
            )
            for d in (0, 14, 28, 56, 90, 120, 180)
        ],
    )


@router.get("/api/strategies", response_model=StrategiesOut)
def strategies(session: Session = SessionDep) -> StrategiesOut:
    today = datetime.now(UTC).date()
    spot = _spot_strategy(session, today)
    options = _options_strategy(session, today)
    portfolio = _portfolio(session, spot, options, today)
    return StrategiesOut(portfolio=portfolio, strategies=[spot, options])
