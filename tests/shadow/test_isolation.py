"""Isolation tests (spec G3): shadow code never imports the trading
modules and never writes a trading table."""

import ast
import os
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from trader.core.clock import FrozenClock
from trader.ledger.models import (
    Balance,
    Decision,
    EquitySnapshot,
    Fill,
    Order,
    Plan,
)
from trader.shadow import runner

from .conftest import add_5m, add_daily, add_daily_decision, pytestmark  # noqa: F401
from .test_runner import _factory

NOW = datetime(2026, 11, 23, 12, 0, tzinfo=UTC)
TODAY = NOW.replace(hour=0, minute=0, second=0, microsecond=0)

SHADOW_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "src",
    "trader",
    "shadow",
)
FORBIDDEN_ROOTS = ("plans", "execution", "risk")


def _forbidden_import(module: str | None, names: tuple[str, ...] = ()) -> str | None:
    """The forbidden ``trader`` subtree ``module``/``names`` import, or None."""
    if module is None:
        return None
    parts = module.split(".")
    if parts[0] != "trader":
        return None
    if len(parts) > 1 and parts[1] in FORBIDDEN_ROOTS:
        return module
    if len(parts) == 1:
        hit = next((n for n in names if n in FORBIDDEN_ROOTS), None)
        if hit is not None:
            return f"trader.{hit}"
    return None


TRADING_TABLES = (Plan, Order, Fill, Balance, EquitySnapshot, Decision)


def test_no_forbidden_imports() -> None:
    """Parse every file under ``src/trader/shadow/`` and fail on any import
    from the ``trader.plans``, ``trader.execution`` or ``trader.risk``
    subtrees — including ``from trader import risk`` and submodules."""
    files = [f for f in os.listdir(SHADOW_DIR) if f.endswith(".py")]
    assert files
    for name in files:
        tree = ast.parse(open(os.path.join(SHADOW_DIR, name)).read())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                bad = _forbidden_import(node.module, tuple(a.name for a in node.names))
                assert bad is None, (name, bad)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    bad = _forbidden_import(alias.name)
                    assert bad is None, (name, bad)


def _counts(session: Session) -> dict[str, int]:
    return {
        t.__tablename__: session.scalar(select(func.count()).select_from(t)) or 0
        for t in TRADING_TABLES
    }


def test_shadow_run_writes_no_trading_rows(engine, session) -> None:
    """P7.0: around ``runner.run`` calls where ``vrp_regime_options`` opens
    a paper option cycle on a US weekday, the row counts of the trading
    tables do not change."""
    from decimal import Decimal

    from trader.ledger.models import VolIndex

    # 61 DVOL closes ending the day before TODAY: latest 0.65 over a 0.40
    # history, so dvol >= 0.45 and its trailing percentile is 1.0.
    for i in range(61):
        day = TODAY - timedelta(days=61 - i)
        close = Decimal("0.40") if i < 60 else Decimal("0.65")
        session.add(
            VolIndex(
                symbol="BTC-USD",
                time=day,
                open=close,
                high=close,
                low=close,
                close=close,
            )
        )
    add_daily(session, "BTC-USD", (TODAY - timedelta(days=30)).date(), [100.0] * 30)
    add_daily_decision(session, "BTC-USD", TODAY + timedelta(hours=1), "uptrend")
    add_5m(session, "BTC-USD", NOW - timedelta(minutes=5), 90000.0)
    session.commit()

    before = _counts(session)
    runner.run(_factory(engine), FrozenClock(NOW))
    with Session(engine) as s:
        assert _counts(s) == before
        from trader.ledger.models import ShadowMark, ShadowTrade

        # The sleeve did open a paper option cycle hypothetically.
        assert s.scalar(select(func.count()).select_from(ShadowTrade)) == 1
        assert s.scalar(select(func.count()).select_from(ShadowMark)) == 1

    later = NOW + timedelta(days=3)
    tick = later.replace(hour=0, minute=0, second=0, microsecond=0)
    add_daily_decision(session, "BTC-USD", tick + timedelta(hours=1), "uptrend")
    add_5m(session, "BTC-USD", later - timedelta(minutes=5), 90000.0)
    session.commit()
    before = _counts(session)
    runner.run(_factory(engine), FrozenClock(later))
    with Session(engine) as s:
        assert _counts(s) == before
        from trader.ledger.models import ShadowMark

        assert s.scalar(select(func.count()).select_from(ShadowMark)) == 2
