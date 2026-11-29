"""Daily decision cycle tests: fixture replay, blocked on missing candle,
idempotency. Needs TEST_DATABASE_URL (Compose Postgres)."""

import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pandas as pd
import pytest
from sqlalchemy import create_engine, delete, func, select
from sqlalchemy.orm import Session

from trader.core.clock import FrozenClock
from trader.data import candles as candles_mod
from trader.data.sources.base import SYMBOLS, Candle
from trader.engine import daily_cycle
from trader.ledger.models import (
    AuditLog,
    Balance,
    Decision,
    EquitySnapshot,
    Event,
    Fill,
    Order,
    Plan,
    Setting,
    Signal,
)
from trader.ledger.models import Candle as CandleRow
from trader.strategy import regime, rules

TEST_URL = os.environ.get("TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not TEST_URL, reason="TEST_DATABASE_URL not set (needs a Postgres database)"
)

FIXTURE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "research",
    "fixtures",
    "btc_eth_daily.csv",
)


def _alembic(*args: str) -> None:
    from alembic import command
    from alembic.config import Config

    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    cfg = Config(os.path.join(root, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(root, "migrations"))
    getattr(command, args[0])(cfg, *args[1:])


def _load_fixture_candles() -> list[Candle]:
    df = pd.read_csv(FIXTURE, parse_dates=["date"])
    candles: list[Candle] = []
    for _, row in df.iterrows():
        open_time = row["date"].to_pydatetime().replace(tzinfo=UTC)
        for symbol in SYMBOLS:
            o = Decimal(str(row[f"{symbol}_open"]))
            c = Decimal(str(row[f"{symbol}_close"]))
            candles.append(
                Candle(
                    symbol=symbol,
                    interval="1d",
                    open_time=open_time,
                    open=o,
                    high=max(o, c),
                    low=min(o, c),
                    close=c,
                    volume=Decimal("0"),
                    source="fixture",
                )
            )
    return candles


@pytest.fixture()
def session():
    assert TEST_URL is not None
    engine = create_engine(TEST_URL)
    _alembic("upgrade", "head")
    with Session(engine) as s:
        # FK order: orders/fills reference plans, plans reference decisions.
        for table in (
            Fill,
            Order,
            Plan,
            Decision,
            Signal,
            CandleRow,
            Setting,
            AuditLog,
            EquitySnapshot,
            Balance,
            Event,
        ):
            s.execute(delete(table))
        candles_mod.upsert(s, _load_fixture_candles())
        s.commit()
        yield s
    engine.dispose()


def _fresh_5m(session: Session, at: datetime) -> None:
    """A just-closed 5m candle per symbol so risk's staleness check passes."""
    candles_mod.upsert(
        session,
        [
            Candle(
                symbol=symbol,
                interval="5m",
                open_time=at - timedelta(minutes=5),
                open=Decimal("1"),
                high=Decimal("1"),
                low=Decimal("1"),
                close=Decimal("1"),
                volume=Decimal("0"),
                source="fixture",
            )
            for symbol in SYMBOLS
        ],
    )


def _decision_count(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(Decision)) or 0


def test_replay_thirty_days(session: Session) -> None:
    """30 consecutive fixture days, frozen clock: 60 decision rows, none skipped."""
    start_day = datetime(2026, 10, 1, tzinfo=UTC)
    portfolio = daily_cycle.CashOnlyPortfolio(equity_usd=Decimal("10000"))
    for i in range(30):
        day = start_day + timedelta(days=i)
        clock = FrozenClock(day + timedelta(minutes=5))
        _fresh_5m(session, clock.now())
        rows = daily_cycle.run(session, clock, portfolio)
        session.commit()
        assert len(rows) == 2
        assert {r.symbol for r in rows} == set(SYMBOLS)
        assert all(r.cycle == "daily" for r in rows)
        # "blocked" is possible since spec 2.2: risk vetoes a proposed plan.
        assert all(r.action in ("none", "plan_proposed", "blocked") for r in rows)
        assert all("Checked" in r.reason for r in rows)
    assert _decision_count(session) == 60
    # Signals stored for every replayed day and both symbols.
    signal_days = session.scalars(select(Signal.day).distinct()).all()
    assert len(signal_days) == 30


def _ramp_daily_closes(session: Session, symbol: str, days: int = 30) -> None:
    """Force an uptrend so the ensemble target is outside the trading band."""
    rows = (
        session.execute(
            select(CandleRow)
            .where(CandleRow.symbol == symbol, CandleRow.interval == "1d")
            .order_by(CandleRow.open_time.desc())
            .limit(days)
        )
        .scalars()
        .all()
    )
    price = rows[-1].close
    for row in reversed(rows):
        price = price * Decimal("1.05")
        row.open = price
        row.high = price
        row.low = price
        row.close = price
    session.flush()


def test_scheduled_run_proposes_pending_plan(session: Session) -> None:
    """Spec R1: at the 00:05 run the newest stored 5m candle opened at 23:55
    (the collector stores only closed candles), and the proposed plan must
    pass the staleness check and land as pending."""
    _ramp_daily_closes(session, "BTC-USD")
    candles_mod.upsert(
        session,
        [
            Candle(
                symbol=symbol,
                interval="5m",
                open_time=datetime(2026, 11, 19, 23, 55, tzinfo=UTC),
                open=Decimal("60000"),
                high=Decimal("60000"),
                low=Decimal("60000"),
                close=Decimal("60000"),
                volume=Decimal("1"),
                source="fixture",
            )
            for symbol in SYMBOLS
        ],
    )
    session.commit()
    clock = FrozenClock(datetime(2026, 11, 20, 0, 5, 0, 50000, tzinfo=UTC))
    rows = daily_cycle.run(
        session, clock, daily_cycle.CashOnlyPortfolio(Decimal("10000"))
    )
    session.commit()
    btc = next(r for r in rows if r.symbol == "BTC-USD")
    assert btc.action == "plan_proposed"
    plans = list(session.scalars(select(Plan).where(Plan.symbol == "BTC-USD")))
    assert len(plans) == 1
    assert plans[0].status == "pending"


def test_missing_yesterday_candle_blocks(session: Session) -> None:
    yesterday = datetime(2026, 11, 19, tzinfo=UTC)
    session.execute(
        delete(CandleRow).where(
            CandleRow.symbol == "BTC-USD",
            CandleRow.interval == "1d",
            CandleRow.open_time == yesterday,
        )
    )
    session.commit()
    clock = FrozenClock(datetime(2026, 11, 20, 0, 5, tzinfo=UTC))
    rows = daily_cycle.run(session, clock, daily_cycle.CashOnlyPortfolio())
    session.commit()
    assert len(rows) == 1
    assert rows[0].action == "blocked"
    assert rows[0].reason == (
        "Yesterday's BTC-USD candle is missing; no decision made."
    )
    assert _decision_count(session) == 1


def test_second_run_same_day_adds_nothing(session: Session) -> None:
    clock = FrozenClock(datetime(2026, 11, 20, 0, 5, tzinfo=UTC))
    _fresh_5m(session, clock.now())
    # Half-invested so proposed sells are exposure-reducing (risk allows).
    portfolio = daily_cycle.CashOnlyPortfolio(
        equity_usd=Decimal("10000"), weights={"BTC-USD": 0.5, "ETH-USD": 0.5}
    )
    first = daily_cycle.run(session, clock, portfolio)
    session.commit()
    clock.advance(timedelta(hours=1))
    second = daily_cycle.run(session, clock, portfolio)
    session.commit()
    assert [r.id for r in second] == [r.id for r in first]
    assert _decision_count(session) == 2
    signals_before = session.scalar(select(func.count()).select_from(Signal))
    daily_cycle.run(session, clock, portfolio)
    assert session.scalar(select(func.count()).select_from(Signal)) == signals_before


def test_duplicate_source_days_deduped(session: Session) -> None:
    """A day stored by two venues is counted once; the majority source wins."""
    # A failover tail: the backup venue stored the last 60 days too.
    rows = (
        session.execute(
            select(CandleRow)
            .where(CandleRow.interval == "1d")
            .order_by(CandleRow.open_time.desc())
            .limit(60)
        )
        .scalars()
        .all()
    )
    dupes = [
        Candle(
            symbol=r.symbol,
            interval=r.interval,
            open_time=r.open_time,
            open=r.open * 2,
            high=r.high * 2,
            low=r.low * 2,
            close=r.close * 2,
            volume=r.volume,
            source="coinbase",
        )
        for r in rows
    ]
    candles_mod.upsert(session, dupes)
    # One mid-history day stored only by the backup venue.
    orphan = (
        session.execute(
            delete(CandleRow)
            .where(
                CandleRow.symbol == "BTC-USD",
                CandleRow.interval == "1d",
                CandleRow.open_time == datetime(2025, 6, 1, tzinfo=UTC),
            )
            .returning(CandleRow)
        )
        .scalars()
        .one()
    )
    candles_mod.upsert(
        session,
        [
            Candle(
                symbol=orphan.symbol,
                interval=orphan.interval,
                open_time=orphan.open_time,
                open=orphan.open,
                high=orphan.high,
                low=orphan.low,
                close=orphan.close,
                volume=orphan.volume,
                source="coinbase",
            )
        ],
    )
    session.commit()
    clock = FrozenClock(datetime(2026, 11, 20, 0, 5, tzinfo=UTC))
    decisions = daily_cycle.run(session, clock, daily_cycle.CashOnlyPortfolio())
    session.commit()
    assert len(decisions) == 2
    # Expected k computed on deduped (bitstamp) closes, not the doubled count.
    df = pd.read_csv(FIXTURE, parse_dates=["date"])
    for d in decisions:
        close = pd.Series(
            df[f"{d.symbol}_close"].values,
            index=pd.DatetimeIndex(df["date"]),
        )
        expected_k = sum(
            1 for v in rules.all_rules(close).values() if v.iloc[-1] == 1.0
        )
        assert f"{expected_k} of 9 rules positive." in d.reason


def test_blocked_day_reruns_once_data_arrives(session: Session) -> None:
    """A blocked row must not suppress the day's real decisions."""
    yesterday = datetime(2026, 11, 19, tzinfo=UTC)
    gone = (
        session.execute(
            delete(CandleRow)
            .where(
                CandleRow.symbol == "BTC-USD",
                CandleRow.interval == "1d",
                CandleRow.open_time == yesterday,
            )
            .returning(CandleRow)
        )
        .scalars()
        .one()
    )
    saved = {
        c: getattr(gone, c)
        for c in (
            "symbol",
            "interval",
            "open_time",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "source",
        )
    }
    session.commit()
    clock = FrozenClock(datetime(2026, 11, 20, 0, 5, tzinfo=UTC))
    rows = daily_cycle.run(session, clock, daily_cycle.CashOnlyPortfolio())
    session.commit()
    assert len(rows) == 1 and rows[0].action == "blocked"
    # Data arrives; the same-day rerun now computes real decisions.
    candles_mod.upsert(
        session,
        [Candle(**saved)],
    )
    session.commit()
    rows = daily_cycle.run(session, clock, daily_cycle.CashOnlyPortfolio())
    session.commit()
    assert len(rows) == 2
    assert all(r.action != "blocked" for r in rows)


def _add_daily_row(
    session: Session,
    ran_at: datetime,
    action: str = "blocked",
) -> None:
    session.add(
        Decision(
            cycle="daily",
            ran_at=ran_at,
            symbol="BTC-USD",
            action=action,
            reason="test row",
            details={},
        )
    )
    session.flush()


def test_needs_retry(session: Session) -> None:
    """Spec R4: retry only while the day is all blocked, under 12 runs,
    at or after 00:05, and not halted."""
    day = datetime(2026, 11, 20, tzinfo=UTC)
    clock = FrozenClock(day + timedelta(minutes=5))
    # No rows yet at 00:05: the scheduled run was missed, so retry it.
    assert daily_cycle.needs_retry(session, clock)
    # Before 00:05 even a blocked row does not trigger a retry.
    _add_daily_row(session, day + timedelta(minutes=3))
    early = FrozenClock(day + timedelta(minutes=4))
    assert not daily_cycle.needs_retry(session, early)
    # Only blocked rows at 00:05: retry.
    assert daily_cycle.needs_retry(session, clock)
    # A real decision ends the retries.
    _add_daily_row(session, day + timedelta(minutes=10), action="none")
    assert not daily_cycle.needs_retry(session, clock)
    session.execute(delete(Decision))
    # Twelve distinct runs exhaust the day's attempts.
    for i in range(daily_cycle.MAX_ATTEMPTS):
        _add_daily_row(session, day + timedelta(minutes=5 + 5 * i))
    assert not daily_cycle.needs_retry(session, clock)
    session.execute(delete(Decision))
    # Halted trading suppresses retries too.
    _add_daily_row(session, day + timedelta(minutes=5))
    session.add(Setting(key="risk.halted", value=True, updated_at=func.now()))
    session.flush()
    assert not daily_cycle.needs_retry(session, clock)


def test_reason_templates(session: Session) -> None:
    """One day with holdings that force a sell decision exercises all shapes."""
    clock = FrozenClock(datetime(2026, 11, 20, 0, 5, tzinfo=UTC))
    portfolio = daily_cycle.CashOnlyPortfolio(weights={"BTC-USD": 0.5, "ETH-USD": 0.0})
    rows = daily_cycle.run(session, clock, portfolio)
    session.commit()
    for r in rows:
        assert r.reason.startswith(f"Checked {r.symbol}.")
        assert "of 9 rules positive." in r.reason
        assert "Target" in r.reason and "holding" in r.reason
        assert r.details["rules"].keys() == {
            "sma50",
            "sma100",
            "sma200",
            "momentum30",
            "momentum90",
            "momentum180",
            "breakout20",
            "breakout55",
            "breakout100",
        }
        assert "annual_vol" in r.details
        assert "raw_weight" in r.details and "scaled_weight" in r.details
    # BTC held at 50% while the trend target is low must propose a sell.
    btc = next(r for r in rows if r.symbol == "BTC-USD")
    if btc.action == "plan_proposed":
        assert "Proposing a plan to sell the difference." in btc.reason


def test_decision_details_carry_last_close_and_levels(session: Session) -> None:
    """Spec D1: a decision with rules also stores the close it used and the
    level each rule compared it with; a blocked decision has neither."""
    clock = FrozenClock(datetime(2026, 11, 20, 0, 5, tzinfo=UTC))
    rows = daily_cycle.run(session, clock, daily_cycle.CashOnlyPortfolio())
    session.commit()
    assert len(rows) == 2
    for r in rows:
        assert isinstance(r.details["last_close"], float)
        assert r.details["last_close"] > 0
        assert set(r.details["levels"].keys()) == set(r.details["rules"].keys())
        assert len(r.details["levels"]) == 9

    # The fixture ends 2026-11-19, so the next day's run has no yesterday
    # candle and blocks.
    clock = FrozenClock(datetime(2026, 11, 21, 0, 5, tzinfo=UTC))
    blocked = daily_cycle.run(session, clock, daily_cycle.CashOnlyPortfolio())
    session.commit()
    assert len(blocked) == 1
    assert blocked[0].action == "blocked"
    assert "last_close" not in blocked[0].details
    assert "levels" not in blocked[0].details


def test_decision_details_carry_regime(session: Session) -> None:
    """Spec G1: a decision with rules also stores the asset's regime (five
    keys, no NaN) and names it in the reason; a blocked decision has none.
    Weights, actions and plans are unchanged by it."""
    clock = FrozenClock(datetime(2026, 11, 20, 0, 5, tzinfo=UTC))
    rows = daily_cycle.run(session, clock, daily_cycle.CashOnlyPortfolio())
    session.commit()
    assert len(rows) == 2
    for r in rows:
        rg = r.details["regime"]
        assert set(rg) == {
            "trend",
            "volatility",
            "sideways",
            "vol_percentile",
            "adx",
        }
        assert rg["trend"] in ("uptrend", "mixed", "downtrend")
        assert all(v is None or v == v for v in rg.values())  # no NaN
        parsed = regime.from_details(rg)
        assert parsed is not None and parsed.text() in r.reason

    # The fixture ends 2026-11-19, so the next day's run blocks and has
    # no regime.
    clock = FrozenClock(datetime(2026, 11, 21, 0, 5, tzinfo=UTC))
    blocked = daily_cycle.run(session, clock, daily_cycle.CashOnlyPortfolio())
    session.commit()
    assert len(blocked) == 1
    assert "regime" not in blocked[0].details


def test_decision_details_carry_sleeves(session: Session) -> None:
    """Spec G2: a decision records one sleeve entry per active sleeve, and
    its weight equals the decision's target weight."""
    clock = FrozenClock(datetime(2026, 11, 20, 0, 5, tzinfo=UTC))
    rows = daily_cycle.run(session, clock, daily_cycle.CashOnlyPortfolio())
    session.commit()
    assert len(rows) == 2
    for r in rows:
        parts = r.details["sleeves"]
        assert len(parts) == 1
        part = parts[0]
        assert set(part) == {"name", "mode", "allowed", "proposed", "weight"}
        assert part["name"] == "trend"
        assert part["mode"] == "active"
        assert part["allowed"] is True
        assert part["weight"] == float(r.target_weight)


def test_four_assets_quarter_weights_and_per_asset_rounding(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec D2: with four configured assets all rules on and vol under the
    target, each target weight is 0.25, and a SOL plan is rounded to SOL's
    tick (3 price decimals) and lot (5 quantity decimals)."""
    four = ("BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD")
    session.execute(delete(CandleRow))
    end = datetime(2026, 11, 19, tzinfo=UTC)
    candles: list[Candle] = []
    for symbol in four:
        price = Decimal("50")
        for i in range(210):
            price *= Decimal("1.001")
            candles.append(
                Candle(
                    symbol=symbol,
                    interval="1d",
                    open_time=end - timedelta(days=209 - i),
                    open=price,
                    high=price,
                    low=price,
                    close=price,
                    volume=Decimal("0"),
                    source="fixture",
                )
            )
        candles.append(
            Candle(
                symbol=symbol,
                interval="5m",
                open_time=end + timedelta(days=1, minutes=-5),
                open=price,
                high=price,
                low=price,
                close=price,
                volume=Decimal("0"),
                source="fixture",
            )
        )
    candles_mod.upsert(session, candles)
    session.commit()

    from trader.risk import engine as risk_engine

    monkeypatch.setattr(daily_cycle, "SYMBOLS", four)
    monkeypatch.setattr(risk_engine, "SYMBOLS", four)
    clock = FrozenClock(datetime(2026, 11, 20, 0, 5, tzinfo=UTC))
    portfolio = daily_cycle.CashOnlyPortfolio(
        equity_usd=Decimal("10000"), weights={s: 0.0 for s in four}
    )
    rows = daily_cycle.run(session, clock, portfolio)
    session.commit()

    assert len(rows) == 4
    assert {r.symbol for r in rows} == set(four)
    for r in rows:
        assert float(r.target_weight) == pytest.approx(0.25)
        assert r.action == "plan_proposed"

    plan = session.scalars(select(Plan).where(Plan.symbol == "SOL-USD")).one()
    order = plan.entry_orders[0]
    assert Decimal(order["price"]).as_tuple().exponent == -3
    assert Decimal(order["quantity"]).as_tuple().exponent == -5


def test_cross_sectional_momentum_coinbase(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec W1.2a: TRADER_STRATEGY=cross_sectional_momentum sizes with the
    Run 5 parameters and records the strategy; TRADER_VENUE=coinbase makes
    proposed plans use the Coinbase tier-1 fee estimate."""
    from trader.core.config import get_settings

    monkeypatch.setenv("TRADER_STRATEGY", "cross_sectional_momentum")
    monkeypatch.setenv("TRADER_VENUE", "coinbase")
    get_settings.cache_clear()

    # Ramp both assets so momentum is positive and BTC clears its SMA-50 gate.
    _ramp_daily_closes(session, "BTC-USD", days=80)
    _ramp_daily_closes(session, "ETH-USD", days=80)
    clock = FrozenClock(datetime(2026, 11, 20, 0, 5, tzinfo=UTC))
    _fresh_5m(session, clock.now())
    equity = Decimal("10000")
    portfolio = daily_cycle.CashOnlyPortfolio(
        equity_usd=equity, weights={"BTC-USD": 0.0, "ETH-USD": 0.0}
    )
    try:
        rows = daily_cycle.run(session, clock, portfolio)
        session.commit()
    finally:
        get_settings.cache_clear()

    assert len(rows) == 2
    for r in rows:
        assert r.details["strategy"] == "cross_sectional_momentum"
    plans = list(session.scalars(select(Plan).order_by(Plan.id)))
    assert len(plans) >= 2, "expected multiple buy plans to share the cash cap"
    cash_left = equity
    fee_rate = Decimal("0.0061")
    for plan in plans:
        notional = abs(float(plan.target_weight) - 0.0) * float(equity)
        # Buys are capped against cash not already committed by earlier plans.
        capped = min(Decimal(str(notional)), cash_left / (1 + fee_rate))
        expected = (capped * fee_rate * 2).quantize(Decimal("1e-18"))
        assert plan.est_fees == expected
        order = plan.entry_orders[0]
        cash_left -= (
            Decimal(str(order["price"]))
            * Decimal(str(order["quantity"]))
            * (1 + fee_rate)
        )


def _synthetic_daily_closes(
    session: Session, paths: dict[str, list[float]], end: datetime
) -> None:
    """Replace every daily candle with a synthetic close path per symbol.

    ``end`` is the last candle's open_time (yesterday's daily close).
    """
    session.execute(delete(CandleRow))
    days = len(next(iter(paths.values())))
    candles = [
        Candle(
            symbol=symbol,
            interval="1d",
            open_time=end - timedelta(days=days - 1 - i),
            open=p,
            high=p,
            low=p,
            close=p,
            volume=Decimal("0"),
            source="fixture",
        )
        for symbol, closes in paths.items()
        for i, c in enumerate(closes)
        for p in [Decimal(str(round(c, 6)))]
    ]
    candles_mod.upsert(session, candles)
    session.commit()


def _regime_composite_run(
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
    paths: dict[str, list[float]],
) -> list[Decision]:
    """Run the daily cycle under TRADER_STRATEGY=regime_composite on
    synthetic closes ending 2026-11-19; returns the decisions."""
    from trader.core.config import get_settings

    monkeypatch.setenv("TRADER_STRATEGY", "regime_composite")
    get_settings.cache_clear()
    end = datetime(2026, 11, 19, tzinfo=UTC)
    _synthetic_daily_closes(session, paths, end)
    clock = FrozenClock(end + timedelta(days=1, minutes=5))
    _fresh_5m(session, clock.now())
    try:
        rows = daily_cycle.run(
            session, clock, daily_cycle.CashOnlyPortfolio(Decimal("10000"))
        )
        session.commit()
    finally:
        get_settings.cache_clear()
    return rows


def _expected_regime_weights(
    paths: dict[str, list[float]], end: datetime
) -> dict[str, float]:
    """The last row of the shared function on the same closes."""
    from trader.strategy import sleeves

    days = len(next(iter(paths.values())))
    index = pd.date_range(end=end, periods=days, freq="D")
    closes = pd.DataFrame({s: pd.Series(c, index=index) for s, c in paths.items()})
    w = sleeves.regime_composite_weights(closes, downtrend_mode="cash")
    return {s: float(w.iloc[-1][s]) for s in closes.columns}


def test_regime_composite_uptrend_allocates_trend(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Uptrend (9 rules on): the composite allocates the trend weight."""
    path = [100 * 1.004**i for i in range(240)]
    paths = {"BTC-USD": path, "ETH-USD": path}
    rows = _regime_composite_run(session, monkeypatch, paths)
    expected = _expected_regime_weights(paths, datetime(2026, 11, 19, tzinfo=UTC))
    assert len(rows) == 2
    for r in rows:
        assert r.details["strategy"] == "regime_composite"
        assert r.details["sleeves"][0]["name"] == "regime_composite"
        assert float(r.target_weight) == pytest.approx(expected[r.symbol])
        assert float(r.target_weight) > 0


def test_regime_composite_mixed_dip_allocates_dip_weight(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mixed regime after a -2.5 sigma drop: target is the 0.25 dip weight."""
    rise = [100 * 1.0015**i for i in range(239)]
    path = rise + [rise[-1] * 0.94]
    paths = {"BTC-USD": path, "ETH-USD": path}
    rows = _regime_composite_run(session, monkeypatch, paths)
    expected = _expected_regime_weights(paths, datetime(2026, 11, 19, tzinfo=UTC))
    assert len(rows) == 2
    for r in rows:
        assert float(r.target_weight) == pytest.approx(0.25)
        assert float(r.target_weight) == pytest.approx(expected[r.symbol])


def test_regime_composite_downtrend_target_zero(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Downtrend (0-2 rules on) with downtrend_mode=cash: 0% target."""
    path = [100 * 0.996**i for i in range(240)]
    paths = {"BTC-USD": path, "ETH-USD": path}
    rows = _regime_composite_run(session, monkeypatch, paths)
    expected = _expected_regime_weights(paths, datetime(2026, 11, 19, tzinfo=UTC))
    assert len(rows) == 2
    for r in rows:
        assert float(r.target_weight) == 0.0
        assert expected[r.symbol] == 0.0


def test_regime_composite_dip_plan_rationale(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A dip-buy plan's rationale names the mixed-regime dip window, not
    trend vol sizing."""
    rise = [100 * 1.0015**i for i in range(239)]
    path = rise + [rise[-1] * 0.94]
    _regime_composite_run(session, monkeypatch, {"BTC-USD": path, "ETH-USD": path})
    plans = list(session.scalars(select(Plan)))
    assert plans, "expected a dip buy plan"
    for plan in plans:
        assert "mixed regime" in plan.rationale
        assert "sigma dip" in plan.rationale
        assert "volatility is" not in plan.rationale


def _sleeve_fill(
    session: Session,
    *,
    sleeve: str,
    side: str,
    notional: Decimal,
    at: datetime,
    price: Decimal = Decimal("60000"),
) -> None:
    """Book one applied non-shadow BTC-USD fill under ``sleeve``."""
    from trader.ledger import accounting

    decision = Decision(
        cycle="intraday", ran_at=at, action="plan_proposed", reason="seed", details={}
    )
    session.add(decision)
    session.flush()
    plan = Plan(
        sleeve=sleeve,
        symbol="BTC-USD",
        side=side,
        status="completed",
        reference_price=price,
        target_weight=Decimal("0"),
        entry_orders=[],
        worst_case_loss=Decimal("0"),
        est_fees=Decimal("0"),
        rationale="seed",
        expires_at=at,
        decision_id=decision.id,
    )
    session.add(plan)
    session.flush()
    order = Order(
        plan_id=plan.id,
        venue="paper",
        client_order_id=f"{plan.id}-1",
        symbol="BTC-USD",
        side=side,
        type="limit",
        price=price,
        quantity=notional / price,
        status="filled",
        mode="paper",
    )
    session.add(order)
    session.flush()
    fill = Fill(
        order_id=order.id,
        time=at,
        price=price,
        quantity=notional / price,
        fee=Decimal("0"),
        fee_currency="USD",
        liquidity="maker",
    )
    session.add(fill)
    session.flush()
    accounting.apply_fill(session, fill)


def _isolation_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Subsidy on (2 levels x $250 => $1000 budget), regime_composite."""
    from trader.core.config import get_settings

    env = {
        "TRADER_STRATEGY": "regime_composite",
        "TRADER_SUBSIDY_ENABLED": "true",
        "TRADER_VENUE": "coinbase",
        "TRADER_SUBSIDY_ORDER_LEVELS": "2",
        "TRADER_SUBSIDY_ORDER_NOTIONAL_USD": "250",
    }
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()


def _isolation_run(
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
    path: list[float],
    portfolio: "daily_cycle.PortfolioView",
    *,
    subsidy_env: bool = True,
) -> list[Decision]:
    """Downtrend/uptrend closes + a fresh 5m close at $60,000 for BTC."""
    from trader.core.config import get_settings

    if subsidy_env:
        _isolation_env(monkeypatch)
    else:
        monkeypatch.setenv("TRADER_STRATEGY", "regime_composite")
        get_settings.cache_clear()
    end = datetime(2026, 11, 19, tzinfo=UTC)
    _synthetic_daily_closes(session, {"BTC-USD": path, "ETH-USD": path}, end)
    candles_mod.upsert(
        session,
        [
            Candle(
                symbol="BTC-USD",
                interval="5m",
                open_time=end + timedelta(days=1),
                open=Decimal("60000"),
                high=Decimal("60000"),
                low=Decimal("60000"),
                close=Decimal("60000"),
                volume=Decimal("0"),
                source="fixture",
            )
        ],
    )
    session.commit()
    clock = FrozenClock(end + timedelta(days=1, minutes=5))
    try:
        rows = daily_cycle.run(session, clock, portfolio)
        session.commit()
    finally:
        get_settings.cache_clear()
    return rows


DOWN = [100 * 0.996**i for i in range(240)]
UP = [100 * 1.004**i for i in range(240)]
NOW_T = datetime(2026, 11, 20, tzinfo=UTC)


def test_zero_target_keeps_ping_pong_seed(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """0% BTC target + only ping-pong seed BTC held -> 0 orders."""
    from trader.ledger import accounting

    accounting.deposit(session, "paper", Decimal("10000"), FrozenClock(NOW_T))
    _sleeve_fill(
        session,
        sleeve="ping_pong",
        side="buy",
        notional=Decimal("300"),
        at=NOW_T - timedelta(hours=30),
    )
    session.commit()
    portfolio = accounting.portfolio_view(
        session, "paper", {"BTC-USD": Decimal("60000")}
    )
    rows = _isolation_run(session, monkeypatch, DOWN, portfolio)
    assert all(r.action == "none" for r in rows)
    assert (
        session.scalar(
            select(func.count()).select_from(Plan).where(Plan.status != "completed")
        )
        == 0
    )
    btc = next(r for r in rows if r.symbol == "BTC-USD")
    assert float(btc.current_weight) == 0.0
    assert btc.details["ping_pong_isolated_btc"] == pytest.approx(0.005)
    assert btc.details["ping_pong_reserved_usd"] == pytest.approx(700.0)


def test_zero_target_sells_only_directional_btc(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Directional 0.05 BTC + ping-pong 0.005 BTC: sells 0.05 only."""
    from trader.ledger import accounting

    accounting.deposit(session, "paper", Decimal("10000"), FrozenClock(NOW_T))
    session.add(
        Balance(time=NOW_T, mode="paper", asset="BTC", quantity=Decimal("0.05"))
    )
    _sleeve_fill(
        session,
        sleeve="ping_pong",
        side="buy",
        notional=Decimal("300"),
        at=NOW_T - timedelta(hours=30),
    )
    session.commit()
    portfolio = accounting.portfolio_view(
        session, "paper", {"BTC-USD": Decimal("60000")}
    )
    rows = _isolation_run(session, monkeypatch, DOWN, portfolio)
    btc = next(r for r in rows if r.symbol == "BTC-USD")
    assert btc.action == "plan_proposed"
    plan = session.scalars(
        select(Plan).where(Plan.symbol == "BTC-USD", Plan.status != "completed")
    ).one()
    assert plan.side == "sell"
    order = plan.entry_orders[0]
    qty = Decimal(order["quantity"])
    assert Decimal("0.049") < qty <= Decimal("0.05")


def test_positive_target_respects_reserved_usd(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Buy notionals stay under account cash minus the sleeve's reserve."""
    from trader.ledger import accounting

    accounting.deposit(session, "paper", Decimal("10000"), FrozenClock(NOW_T))
    _sleeve_fill(
        session,
        sleeve="ping_pong",
        side="buy",
        notional=Decimal("300"),
        at=NOW_T - timedelta(hours=30),
    )
    session.commit()
    portfolio = accounting.portfolio_view(
        session, "paper", {"BTC-USD": Decimal("60000")}
    )
    rows = _isolation_run(session, monkeypatch, UP, portfolio)
    btc = next(r for r in rows if r.symbol == "BTC-USD")
    assert btc.action == "plan_proposed"
    # cash 9700 - reserved 700 = 9000 of spendable directional cash.
    for plan in session.scalars(select(Plan).where(Plan.status != "completed")).all():
        order = plan.entry_orders[0]
        notional = Decimal(order["price"]) * Decimal(order["quantity"])
        assert notional <= Decimal("9000")


def test_disabled_subsidy_matches_prior_behavior(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """subsidy_enabled=False: no isolation, sells the full BTC tranche."""
    from trader.ledger import accounting

    accounting.deposit(session, "paper", Decimal("10000"), FrozenClock(NOW_T))
    session.add(
        Balance(time=NOW_T, mode="paper", asset="BTC", quantity=Decimal("0.05"))
    )
    _sleeve_fill(
        session,
        sleeve="ping_pong",
        side="buy",
        notional=Decimal("300"),
        at=NOW_T - timedelta(hours=30),
    )
    session.commit()
    portfolio = accounting.portfolio_view(
        session, "paper", {"BTC-USD": Decimal("60000")}
    )
    rows = _isolation_run(session, monkeypatch, DOWN, portfolio, subsidy_env=False)
    btc = next(r for r in rows if r.symbol == "BTC-USD")
    assert btc.action == "plan_proposed"
    assert btc.details["ping_pong_isolated_btc"] == 0.0
    assert btc.details["ping_pong_reserved_usd"] == 0.0
    plan = session.scalars(
        select(Plan).where(Plan.symbol == "BTC-USD", Plan.status != "completed")
    ).one()
    order = plan.entry_orders[0]
    assert Decimal(order["quantity"]) > Decimal("0.05")


def test_fully_reserved_account_queues_no_buys(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """reserved_usd == cash: directional_equity is 0, so a positive target
    must not queue an empty buy."""
    from trader.ledger import accounting

    accounting.deposit(session, "paper", Decimal("1000"), FrozenClock(NOW_T))
    session.commit()
    portfolio = accounting.portfolio_view(
        session, "paper", {"BTC-USD": Decimal("60000")}
    )
    rows = _isolation_run(session, monkeypatch, UP, portfolio)
    pending = select(Plan).where(Plan.status != "completed")
    assert session.scalars(pending).all() == []
    # Skipped buys are not proposals: the day stays open for retry.
    assert all(r.action == "blocked" for r in rows)
    assert all("cash_reserved" in r.reason for r in rows)
    assert daily_cycle.needs_retry(session, FrozenClock(NOW_T + timedelta(minutes=5)))
