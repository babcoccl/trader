"""P3.3: Defined-risk IBIT/BTC VRP iron condor shadow sleeve tests (offline)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from trader.core.clock import FrozenClock
from trader.ledger.models import ShadowMark, ShadowTrade
from trader.shadow import vrp_condor


class _FakeBook:
    """In-memory shadow-book harness for offline vrp_condor.run() tests."""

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
            vrp_condor.book,
            "marked",
            lambda _s, sleeve, day: any(
                m.sleeve == sleeve and m.day == day for m in self.marks
            ),
        )
        monkeypatch.setattr(
            vrp_condor.book,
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
            vrp_condor.data,
            "regime_today",
            lambda _s, _sym, _today: SimpleNamespace(trend=self.trend),
        )
        monkeypatch.setattr(
            vrp_condor.data,
            "price",
            lambda _s, _sym, _now: Decimal(str(self.spot)),
        )
        monkeypatch.setattr(
            vrp_condor,
            "_latest_cash",
            lambda _s: (
                float(self.marks[-1].cash_usd)
                if self.marks
                else float(self._initial_cash)
            ),
        )

        def fake_dvol_stats(
            _s: Any, _today: datetime
        ) -> tuple[float, float | None] | None:
            if not self.dvol_series:
                return None
            dvol_close = self.dvol_series[-1]
            if len(self.dvol_series) < vrp_condor.DVOL_MIN_HISTORY:
                return dvol_close, None
            pct = sum(1 for v in self.dvol_series if v <= dvol_close) / len(
                self.dvol_series
            )
            return dvol_close, pct

        monkeypatch.setattr(vrp_condor, "_dvol_stats", fake_dvol_stats)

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


def test_entry_gate_opens_on_mixed_high_dvol_and_stays_flat_otherwise(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Opens only when regime=='mixed', dvol>=0.45, and 252d pct>=0.50."""
    # Monday 2026-11-30 12:00 UTC.
    clock = FrozenClock(datetime(2026, 11, 30, 12, 0, tzinfo=UTC))
    base_hist = [0.40] * 60 + [0.65]  # pct = 100% >= 0.50, dvol = 0.65 >= 0.45

    # 1. Valid entry gate -> opens 7-DTE condor.
    fb = _FakeBook()
    fb.setup(monkeypatch, trend="mixed", spot=90000.0, dvol_series=base_hist)
    mark = vrp_condor.run(fb.session(), clock)
    assert mark is not None
    assert mark.open_trades == 1
    assert len(fb.trades) == 1
    assert "opened 7d condor" in mark.note

    # 2. Wrong regime -> flat.
    fb_down = _FakeBook()
    fb_down.setup(monkeypatch, trend="downtrend", spot=90000.0, dvol_series=base_hist)
    mark_down = vrp_condor.run(fb_down.session(), clock)
    assert mark_down is not None
    assert mark_down.open_trades == 0
    assert len(fb_down.trades) == 0
    assert "flat regime=downtrend" in mark_down.note

    # 3. Low DVOL (< 0.45) -> flat.
    fb_low = _FakeBook()
    fb_low.setup(
        monkeypatch, trend="mixed", spot=90000.0, dvol_series=[0.30] * 60 + [0.42]
    )
    mark_low = vrp_condor.run(fb_low.session(), clock)
    assert mark_low is not None
    assert mark_low.open_trades == 0
    assert len(fb_low.trades) == 0

    # 4. Low DVOL percentile (< 0.50) -> flat.
    fb_pct = _FakeBook()
    fb_pct.setup(
        monkeypatch, trend="mixed", spot=90000.0, dvol_series=[0.80] * 60 + [0.50]
    )
    mark_pct = vrp_condor.run(fb_pct.session(), clock)
    assert mark_pct is not None
    assert mark_pct.open_trades == 0
    assert len(fb_pct.trades) == 0


def test_take_profit_closes_cycle_when_spot_flat_and_iv_decays(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """50% take-profit closes the open condor with positive realized PnL."""
    clock = FrozenClock(datetime(2026, 11, 30, 12, 0, tzinfo=UTC))
    fb = _FakeBook()
    fb.setup(monkeypatch, trend="mixed", spot=90000.0, dvol_series=[0.40] * 60 + [0.70])
    sess = fb.session()
    vrp_condor.run(sess, clock)
    assert len(fb.trades) == 1

    # Advance 4 days (Friday), keep spot flat, drop DVOL to 0.20, and switch
    # regime to uptrend so it doesn't immediately re-open after TP.
    clock.advance(timedelta(days=4))
    fb.trend = "uptrend"
    fb.dvol_series.append(0.20)
    mark2 = vrp_condor.run(sess, clock)
    assert mark2 is not None
    assert mark2.open_trades == 0
    assert mark2.closed_trades == 1
    assert fb.trades[0].exit_reason == "take_profit"
    assert fb.trades[0].pnl_usd is not None and fb.trades[0].pnl_usd > Decimal("0")
    assert "closed take_profit" in mark2.note


def test_crash_expiry_bounded_by_max_loss_pct(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """-35% crash held to expiry caps realized loss at >= -MAX_LOSS_PCT."""
    from trader.backtest.costs import OptionsCostModel

    monkeypatch.setattr(
        vrp_condor,
        "COST",
        OptionsCostModel(
            spread_pct=0.0, min_half_spread_pct_spot=0.0, commission_pct_spot=0.0
        ),
    )
    clock = FrozenClock(datetime(2026, 11, 30, 12, 0, tzinfo=UTC))
    fb = _FakeBook()
    fb.setup(
        monkeypatch, trend="mixed", spot=100000.0, dvol_series=[0.40] * 60 + [0.60]
    )
    sess = fb.session()
    vrp_condor.run(sess, clock)
    assert len(fb.trades) == 1
    entry_eq = float(fb.trades[0].details["entry_equity"])

    # Advance 7 days to expiry with -35% spot crash.
    clock.advance(timedelta(days=7))
    fb.trend = "downtrend"
    fb.spot = 65000.0
    mark_exp = vrp_condor.run(sess, clock)
    assert mark_exp is not None
    assert fb.trades[0].exit_reason == "expiry"
    pnl = float(fb.trades[0].pnl_usd or 0)
    assert pnl < 0.0
    assert pnl / entry_eq >= -vrp_condor.MAX_LOSS_PCT - 1e-4


def test_weekend_accrues_collateral_without_trading(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Weekend run accrues COLLATERAL_APY / 365 on cash and opens no trade."""
    # Saturday 2026-12-05 12:00 UTC.
    clock = FrozenClock(datetime(2026, 12, 5, 12, 0, tzinfo=UTC))
    fb = _FakeBook()
    fb.setup(monkeypatch, trend="mixed", spot=90000.0, dvol_series=[0.40] * 60 + [0.65])
    mark = vrp_condor.run(fb.session(), clock)
    assert mark is not None
    assert mark.note == "weekend"
    assert mark.open_trades == 0
    assert len(fb.trades) == 0
    expected_cash = 10000.0 * (1.0 + vrp_condor.COLLATERAL_APY / 365.0)
    assert float(mark.cash_usd) == pytest.approx(expected_cash, rel=1e-6)


def test_idempotent_same_day_and_returns_none_when_vol_index_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Duplicate same-day run returns None; missing VolIndex returns None."""
    clock = FrozenClock(datetime(2026, 11, 30, 12, 0, tzinfo=UTC))
    fb = _FakeBook()
    fb.setup(monkeypatch, trend="mixed", spot=90000.0, dvol_series=[0.40] * 60 + [0.65])
    sess = fb.session()
    assert vrp_condor.run(sess, clock) is not None
    assert vrp_condor.run(sess, clock) is None
    assert len(fb.marks) == 1

    # Missing VolIndex rows -> returns None without writing marks or trades.
    fb_empty = _FakeBook()
    fb_empty.setup(monkeypatch, trend="mixed", spot=90000.0, dvol_series=[])
    assert vrp_condor.run(fb_empty.session(), clock) is None
    assert len(fb_empty.marks) == 0
    assert len(fb_empty.trades) == 0


def test_shadow_api_route_lists_vrp_condor_without_keyerror() -> None:
    """GET /api/shadow resolves vrp_condor from strategy.sleeves cleanly."""
    from trader.api.routes import shadow as shadow_route

    sess = MagicMock()
    sess.scalars.return_value = []
    out = shadow_route.shadow(session=sess)
    names = [s.name for s in out.sleeves]
    assert names == ["dip", "funding", "vrp_condor", "vrp_regime_options", "grid"]
    vrp = next(s for s in out.sleeves if s.name == "vrp_condor")
    assert "VRP iron condor" in vrp.title
