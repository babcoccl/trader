"""P4.2b: Regime-matched VRP options shadow sleeve tests (offline + DB)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from trader.core.clock import FrozenClock
from trader.ledger.models import Fill, Order, Plan, ShadowMark, ShadowTrade, VolIndex
from trader.shadow import runner
from trader.shadow import vrp_regime_options as vro

from .conftest import add_5m, add_daily, add_daily_decision, pytestmark  # noqa: F401
from .test_runner import _factory

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)  # Monday
TODAY = NOW.replace(hour=0, minute=0, second=0, microsecond=0)


class _FakeBook:
    """In-memory shadow-book harness for offline vrp_regime_options.run() tests."""

    def __init__(self, initial_cash: Decimal = Decimal("10000")) -> None:
        self.trades: list[ShadowTrade] = []
        self.marks: list[ShadowMark] = []
        self._initial_cash = initial_cash

    def setup(
        self,
        monkeypatch: pytest.MonkeyPatch,
        *,
        trend: str,
        spot: float,
        dvol_series: list[float],
    ) -> None:
        self.trend = trend
        self.spot = spot
        self.dvol_series = dvol_series

        monkeypatch.setattr(
            vro.book,
            "marked",
            lambda _s, sleeve, day: any(
                m.sleeve == sleeve and m.day == day for m in self.marks
            ),
        )
        monkeypatch.setattr(
            vro.book,
            "open_trades",
            lambda _s, sleeve, symbol=None: [
                t
                for t in self.trades
                if t.sleeve == sleeve
                and t.closed_at is None
                and (symbol is None or t.symbol == symbol)
            ],
        )
        monkeypatch.setattr(
            vro.data,
            "regime_today",
            lambda _s, _sym, _today: SimpleNamespace(trend=self.trend),
        )
        monkeypatch.setattr(
            vro.data,
            "price",
            lambda _s, _sym, _now: Decimal(str(self.spot)),
        )
        monkeypatch.setattr(
            vro,
            "_latest_cash",
            lambda _s: (
                float(self.marks[-1].cash_usd)
                if self.marks
                else float(self._initial_cash)
            ),
        )
        monkeypatch.setattr(
            vro,
            "_peak_equity",
            lambda _s: max(
                [float(m.equity_usd) for m in self.marks if m.sleeve == vro.NAME]
                + [10000.0]
            ),
        )

        def fake_dvol_stats(
            _s: Any, _today: datetime
        ) -> tuple[float, float | None] | None:
            if not self.dvol_series:
                return None
            dvol_close = self.dvol_series[-1]
            if len(self.dvol_series) < vro.DVOL_MIN_HISTORY:
                return dvol_close, None
            pct = sum(1 for v in self.dvol_series if v <= dvol_close) / len(
                self.dvol_series
            )
            return dvol_close, pct

        monkeypatch.setattr(vro, "_dvol_stats", fake_dvol_stats)

    def session(self) -> MagicMock:
        sess = MagicMock()

        def add_obj(obj: Any) -> None:
            if isinstance(obj, ShadowTrade):
                self.trades.append(obj)
            elif isinstance(obj, ShadowMark):
                self.marks.append(obj)

        sess.add.side_effect = add_obj
        sess.scalar.side_effect = lambda *_a, **_kw: sum(
            1 for t in self.trades if t.closed_at is not None
        )
        return sess


HIGH_DVOL = [0.40] * 60 + [0.65]  # pct = 100% >= 0.50, dvol = 0.65 >= 0.45


def test_uptrend_opens_put_credit(monkeypatch: pytest.MonkeyPatch) -> None:
    """uptrend + high DVOL opens a 2-leg put_credit ShadowTrade and writes a mark."""
    fb = _FakeBook()
    fb.setup(monkeypatch, trend="uptrend", spot=90000.0, dvol_series=list(HIGH_DVOL))
    mark = vro.run(fb.session(), FrozenClock(NOW))
    assert mark is not None
    assert mark.open_trades == 1
    assert len(fb.trades) == 1
    trade = fb.trades[0]
    assert trade.details["structure"] == "put_credit"
    legs = trade.details["legs"]
    assert len(legs) == 2
    assert all(leg["side"] == "put" for leg in legs)
    shorts = [leg for leg in legs if leg["is_short"]]
    longs = [leg for leg in legs if not leg["is_short"]]
    assert len(shorts) == 1 and len(longs) == 1
    assert float(shorts[0]["strike"]) > float(longs[0]["strike"])
    assert "opened" in mark.note and "put_credit" in mark.note
    assert mark.details["quit_dd_breached"] is False
    assert mark.details["quit_dd_limit"] == vro.QUIT_DD_LIMIT
    assert "drawdown_from_peak" in mark.details


def test_mixed_opens_iron_condor(monkeypatch: pytest.MonkeyPatch) -> None:
    """mixed + high DVOL opens a 4-leg iron_condor ShadowTrade."""
    fb = _FakeBook()
    fb.setup(monkeypatch, trend="mixed", spot=90000.0, dvol_series=list(HIGH_DVOL))
    mark = vro.run(fb.session(), FrozenClock(NOW))
    assert mark is not None
    assert mark.open_trades == 1
    assert len(fb.trades) == 1
    trade = fb.trades[0]
    assert trade.details["structure"] == "iron_condor"
    legs = trade.details["legs"]
    assert len(legs) == 4
    assert sum(1 for leg in legs if leg["side"] == "put") == 2
    assert sum(1 for leg in legs if leg["side"] == "call") == 2


def test_downtrend_stays_flat(monkeypatch: pytest.MonkeyPatch) -> None:
    """downtrend + high DVOL opens no trade."""
    fb = _FakeBook()
    fb.setup(monkeypatch, trend="downtrend", spot=90000.0, dvol_series=list(HIGH_DVOL))
    mark = vro.run(fb.session(), FrozenClock(NOW))
    assert mark is not None
    assert mark.open_trades == 0
    assert len(fb.trades) == 0
    assert "flat regime=downtrend" in mark.note


def test_quit_point_guard_blocks_new_cycle(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prior peak $10,000 with current equity $9,100 (dd = -9.0% <= -8.6%)
    sets quit_dd_breached and refuses a new cycle even in uptrend + high DVOL."""
    fb = _FakeBook()
    fb.setup(monkeypatch, trend="uptrend", spot=90000.0, dvol_series=list(HIGH_DVOL))
    # Seed a prior-day mark: peak equity $10,000, cash drawn down to ~$9,100
    # before today's collateral accrual so nav lands at ~$9,100 (-9.0%).
    prior_day = (NOW - timedelta(days=1)).date()
    fb.marks.append(
        ShadowMark(
            sleeve=vro.NAME,
            day=prior_day,
            equity_usd=Decimal("10000"),
            cash_usd=Decimal("9099.00"),
            exposure_usd=Decimal("0"),
            open_trades=0,
            closed_trades=1,
            note="seeded prior peak",
            details={},
        )
    )
    # Peak equity is the seeded $10,000 even though the seeded mark's cash
    # is lower; the fake harness peaks over mark equities floored at $10,000.
    mark = vro.run(fb.session(), FrozenClock(NOW))
    assert mark is not None
    assert mark.details["quit_dd_breached"] is True
    assert mark.details["drawdown_from_peak"] <= vro.QUIT_DD_LIMIT
    assert mark.open_trades == 0
    assert len(fb.trades) == 0
    assert "halted: quit_dd_breached" in mark.note


def test_no_quit_breach_when_drawdown_shallow(monkeypatch: pytest.MonkeyPatch) -> None:
    """Equity at the peak does not breach the quit point; entries still open."""
    fb = _FakeBook()
    fb.setup(monkeypatch, trend="uptrend", spot=90000.0, dvol_series=list(HIGH_DVOL))
    mark = vro.run(fb.session(), FrozenClock(NOW))
    assert mark is not None
    assert mark.details["quit_dd_breached"] is False
    assert len(fb.trades) == 1


def _seed_vol_index(session: Session, today: datetime) -> None:
    # conftest's ALL_TABLES cleanup does not cover vol_index; clear leftovers
    # from earlier runs so the seeding is idempotent.
    session.execute(delete(VolIndex))
    for i in range(61):
        day = today - timedelta(days=61 - i)
        close = 0.40 if i < 60 else 0.65
        session.add(
            VolIndex(
                symbol="BTC-USD",
                time=day,
                open=Decimal(str(close)),
                high=Decimal(str(close)),
                low=Decimal(str(close)),
                close=Decimal(str(close)),
            )
        )


def test_runner_isolation_no_trading_rows(engine, session) -> None:
    """G3 invariant: running the sleeve via runner.run writes zero Plan,
    Order or Fill rows even when it opens a hypothetical put_credit."""
    _seed_vol_index(session, TODAY)
    add_daily(session, "BTC-USD", (TODAY - timedelta(days=30)).date(), [100.0] * 30)
    add_daily_decision(session, "BTC-USD", TODAY + timedelta(hours=1), "uptrend")
    add_5m(session, "BTC-USD", NOW - timedelta(minutes=5), 90000.0)
    session.commit()

    def count(model: Any) -> int:
        return session.scalar(select(func.count()).select_from(model)) or 0

    before = {m: count(m) for m in (Plan, Order, Fill)}
    monkeypatch = pytest.MonkeyPatch()
    try:
        monkeypatch.setattr(runner, "DAILY", (vro,))
        monkeypatch.setattr(runner, "INTRADAY", ())
        runner.run(_factory(engine), FrozenClock(NOW))
    finally:
        monkeypatch.undo()

    with Session(engine) as s:
        for model in (Plan, Order, Fill):
            assert (s.scalar(select(func.count()).select_from(model)) or 0) == before[
                model
            ]
        trades = s.scalars(
            select(ShadowTrade).where(ShadowTrade.sleeve == vro.NAME)
        ).all()
        assert len(trades) == 1
        assert trades[0].details["structure"] == "put_credit"
        marks = s.scalars(select(ShadowMark).where(ShadowMark.sleeve == vro.NAME)).all()
        assert len(marks) == 1


def test_digest_renders_vrp_regime_options(monkeypatch: pytest.MonkeyPatch) -> None:
    """Daily digest renders the vrp_regime_options section and stats key."""
    from trader.ops import digest

    monkeypatch.setattr(digest, "_end_prices", lambda *_a, **_kw: {})
    monkeypatch.setattr(digest, "_equity_at", lambda *_a, **_kw: None)
    monkeypatch.setattr(digest, "_state_at", lambda *_a, **_kw: {})

    mark = ShadowMark(
        sleeve="vrp_regime_options",
        day=date(2026, 12, 1),
        equity_usd=Decimal("9080.00"),
        cash_usd=Decimal("9080.00"),
        exposure_usd=Decimal("0"),
        open_trades=0,
        closed_trades=2,
        note="halted: quit_dd_breached (-9.2% <= -8.6%)",
        details={
            "quit_dd_breached": True,
            "drawdown_from_peak": -0.092,
            "quit_dd_limit": -0.086,
        },
    )

    sess = MagicMock()
    closed_rows = [
        SimpleNamespace(pnl_usd=Decimal("-400")),
        SimpleNamespace(pnl_usd=Decimal("-300")),
    ]
    empty = MagicMock(all=MagicMock(return_value=[]))
    scalars_results: list[Any] = [
        empty,  # daily
        MagicMock(all=MagicMock(return_value=[])),  # proposed
        MagicMock(all=MagicMock(return_value=[])),  # decided
        MagicMock(all=MagicMock(return_value=[])),  # completed_events
        [],  # completed_plans
        MagicMock(all=MagicMock(return_value=[])),  # alarm_events
        MagicMock(first=MagicMock(return_value=None)),  # vrp_condor mark
        MagicMock(first=MagicMock(return_value=mark)),  # vrp_regime_options mark
        closed_rows,  # vrp_regime_options closed trades
    ]
    sess.scalars.side_effect = scalars_results
    sess.scalar.side_effect = [
        None,  # first EquitySnapshot
        0,  # checks_run
        0,  # checks_failed
        None,  # existing Digest row
    ]
    sess.execute.return_value = MagicMock(all=MagicMock(return_value=[]))  # fill_rows

    row = digest.build(sess, date(2026, 12, 1))
    assert "## Options shadow (vrp_regime_options)" in row.body_md
    assert "QUIT_DD ALERT" in row.body_md
    assert "Equity: $9,080.00" in row.body_md
    stats = row.stats["vrp_regime_options"]
    assert stats["status"] == "flat"
    assert stats["losses"] == 2
    assert stats["quit_dd_breached"] is True
    assert stats["drawdown_from_peak"] == -0.092
