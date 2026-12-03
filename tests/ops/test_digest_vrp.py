"""P3.4: Daily digest vrp_condor summary & quote_provider hook tests (offline)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from trader.core.clock import FrozenClock
from trader.ledger.models import ShadowMark, ShadowTrade
from trader.ops import digest
from trader.shadow import vrp_condor


def _digest_session(
    monkeypatch: pytest.MonkeyPatch,
    *,
    mark: ShadowMark | None,
    closed_pnls: list[Decimal],
) -> MagicMock:
    """Mock SQLAlchemy session for digest.build() with minimal daily state."""
    monkeypatch.setattr(digest, "_end_prices", lambda *_a, **_kw: {})
    monkeypatch.setattr(digest, "_equity_at", lambda *_a, **_kw: None)
    monkeypatch.setattr(digest, "_state_at", lambda *_a, **_kw: {})

    sess = MagicMock()
    closed_rows = [SimpleNamespace(pnl_usd=p) for p in closed_pnls]

    scalars_results: list[Any] = [
        MagicMock(all=MagicMock(return_value=[])),  # daily
        MagicMock(all=MagicMock(return_value=[])),  # proposed
        MagicMock(all=MagicMock(return_value=[])),  # decided
        MagicMock(all=MagicMock(return_value=[])),  # completed_events
        [],  # completed_plans
        MagicMock(all=MagicMock(return_value=[])),  # alarm_events
        MagicMock(first=MagicMock(return_value=mark)),  # vrp_condor mark
    ]
    if mark is not None:
        scalars_results.append(closed_rows)
    # P4.2b: no vrp_regime_options marks in these tests.
    scalars_results.append(MagicMock(first=MagicMock(return_value=None)))
    sess.scalars.side_effect = scalars_results
    sess.scalar.side_effect = [
        None,  # first EquitySnapshot
        0,  # checks_run
        0,  # checks_failed
        None,  # existing Digest row
    ]
    sess.execute.return_value = MagicMock(all=MagicMock(return_value=[]))  # fill_rows
    return sess


def test_digest_renders_vrp_condor_when_flat(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mark = ShadowMark(
        sleeve="vrp_condor",
        day=date(2026, 12, 1),
        equity_usd=Decimal("10240.50"),
        cash_usd=Decimal("10240.50"),
        exposure_usd=Decimal("0"),
        open_trades=0,
        closed_trades=3,
        note="flat regime=downtrend dvol=42% pct=35%",
        details={},
    )
    sess = _digest_session(
        monkeypatch,
        mark=mark,
        closed_pnls=[Decimal("150"), Decimal("120"), Decimal("-30")],
    )
    row = digest.build(sess, date(2026, 12, 1))
    assert "## Options shadow (vrp_condor)" in row.body_md
    assert "Equity: $10,240.50" in row.body_md
    assert "Status: flat" in row.body_md
    assert "Closed: 2W/1L" in row.body_md
    assert "flat regime=downtrend" in row.body_md
    assert row.stats["vrp_condor"]["status"] == "flat"
    assert row.stats["vrp_condor"]["wins"] == 2
    assert row.stats["vrp_condor"]["losses"] == 1


def test_digest_renders_vrp_condor_when_open(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mark = ShadowMark(
        sleeve="vrp_condor",
        day=date(2026, 12, 1),
        equity_usd=Decimal("10110.00"),
        cash_usd=Decimal("10260.00"),
        exposure_usd=Decimal("500.00"),
        open_trades=1,
        closed_trades=1,
        note="holding 4d left mtm=+1.10%",
        details={},
    )
    sess = _digest_session(monkeypatch, mark=mark, closed_pnls=[Decimal("110")])
    row = digest.build(sess, date(2026, 12, 1))
    assert "## Options shadow (vrp_condor)" in row.body_md
    assert "Status: open" in row.body_md
    assert "Closed: 1W/0L" in row.body_md
    assert "holding 4d left mtm=+1.10%" in row.body_md
    assert row.stats["vrp_condor"]["open_trades"] == 1


def test_digest_omits_vrp_condor_when_no_marks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sess = _digest_session(monkeypatch, mark=None, closed_pnls=[])
    row = digest.build(sess, date(2026, 12, 1))
    assert "## Options shadow (vrp_condor)" not in row.body_md
    assert "vrp_condor" not in row.stats


def test_vrp_condor_quote_provider_and_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """run() honors quote_provider (bid, ask) and falls back cleanly on None."""
    clock = FrozenClock(datetime(2026, 11, 30, 12, 0, tzinfo=UTC))
    trades: list[ShadowTrade] = []
    marks: list[ShadowMark] = []

    def _setup(m: pytest.MonkeyPatch) -> MagicMock:
        m.setattr(vrp_condor.book, "marked", lambda *_a: False)
        m.setattr(vrp_condor.book, "open_trades", lambda *_a: [])
        m.setattr(
            vrp_condor.data,
            "regime_today",
            lambda *_a: SimpleNamespace(trend="mixed"),
        )
        m.setattr(vrp_condor.data, "price", lambda *_a: Decimal("90000"))
        m.setattr(vrp_condor, "_latest_cash", lambda *_a: 10000.0)
        m.setattr(vrp_condor, "_dvol_stats", lambda *_a: (0.65, 0.80))
        sess = MagicMock()
        sess.scalar.return_value = 0
        sess.add.side_effect = lambda obj: (
            trades.append(obj) if isinstance(obj, ShadowTrade) else marks.append(obj)
        )
        return sess

    # 1. Mocked quote_provider supplies short legs (idx 0, 2) vs wings (idx 1, 3).
    sess1 = _setup(monkeypatch)
    calls: list[tuple[date, date, str, float]] = []

    def custom_quote(
        day: date, expiry: date, side: str, strike: float
    ) -> tuple[float, float] | None:
        idx = len(calls)
        calls.append((day, expiry, side, strike))
        return (1200.0, 1220.0) if idx in (0, 2) else (100.0, 110.0)

    mark1 = vrp_condor.run(sess1, clock, quote_provider=custom_quote)
    assert mark1 is not None
    assert len(calls) == 4
    assert len(trades) == 1
    assert trades[0].details["credit_per_unit"] == pytest.approx((1210.0 - 105.0) * 2.0)

    # 2. quote_provider returning None falls back cleanly to parametric bs_price.
    trades.clear()
    marks.clear()
    sess2 = _setup(monkeypatch)
    mark2 = vrp_condor.run(sess2, clock, quote_provider=lambda *_a: None)
    assert mark2 is not None
    assert len(trades) == 1
    assert trades[0].details["credit_per_unit"] != pytest.approx((1210.0 - 105.0) * 2.0)
