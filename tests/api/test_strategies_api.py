"""Contract tests for GET /api/strategies (spec P7.0).

Seeded Postgres via TEST_DATABASE_URL (Compose ``db`` service)."""

import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from trader.api.routes import get_session
from trader.core.config import get_settings
from trader.core.db import get_engine
from trader.ledger.models import (
    AuditLog,
    Balance,
    Candle,
    Decision,
    Digest,
    EquitySnapshot,
    Event,
    Fill,
    FundingRate,
    Heartbeat,
    Order,
    Plan,
    Setting,
    ShadowMark,
    ShadowState,
    ShadowTrade,
)

from .test_api import PASSWORD, _login, _shared_engine

TEST_URL = os.environ.get("TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not TEST_URL, reason="TEST_DATABASE_URL not set (needs a Postgres database)"
)

NOW = datetime.now(UTC)
TODAY = NOW.date()


@pytest.fixture()
def seeded(monkeypatch):
    monkeypatch.setenv("TRADER_DATABASE_URL", TEST_URL)
    monkeypatch.setenv("TRADER_DASHBOARD_PASSWORD", PASSWORD)
    get_settings.cache_clear()
    get_engine.cache_clear()
    engine = _shared_engine()
    with Session(engine) as s:
        for table in (
            Fill,
            Order,
            Plan,
            Decision,
            Balance,
            Event,
            Candle,
            Setting,
            EquitySnapshot,
            Heartbeat,
            FundingRate,
            AuditLog,
            Digest,
            ShadowTrade,
            ShadowMark,
            ShadowState,
        ):
            s.execute(delete(table))
        s.commit()
    from trader.api.app import app

    def _override() -> Iterator[Session]:
        with Session(engine) as s:
            try:
                yield s
                s.commit()
            except Exception:
                s.rollback()
                raise

    app.dependency_overrides[get_session] = _override
    client = TestClient(app)
    yield client, engine
    app.dependency_overrides.clear()
    get_settings.cache_clear()
    get_engine.cache_clear()


def _seed_populated(s: Session, *, quit_breached: bool = False) -> None:
    """Spot +10% over two days, options +5% over two days, one open
    put_credit, one closed iron_condor, one BTC holding."""
    d0 = TODAY - timedelta(days=10)
    for i, eq in enumerate((Decimal("10000"), Decimal("11000"))):
        day = d0 + timedelta(days=i)
        s.add(
            EquitySnapshot(
                time=datetime(day.year, day.month, day.day, 23, 59, tzinfo=UTC),
                mode="paper",
                equity_usd=eq,
                high_water_mark=eq,
                drawdown=Decimal("0"),
            )
        )
    s.add(
        Candle(
            symbol="BTC-USD",
            interval="5m",
            open_time=NOW - timedelta(minutes=5),
            open=Decimal("60000"),
            high=Decimal("60000"),
            low=Decimal("60000"),
            close=Decimal("60000"),
            volume=Decimal("1"),
            source="bitstamp",
        )
    )
    s.add(Balance(time=NOW, mode="paper", asset="BTC", quantity=Decimal("0.1")))
    s.add(Balance(time=NOW, mode="paper", asset="USD", quantity=Decimal("4000")))
    s.add(
        Decision(
            cycle="daily",
            ran_at=NOW - timedelta(hours=2),
            symbol="BTC-USD",
            action="none",
            reason="checked",
            details={"regime": {"trend": "uptrend"}, "rules_positive": 8},
        )
    )
    expiry = TODAY + timedelta(days=30)
    s.add(
        ShadowTrade(
            sleeve="vrp_regime_options",
            symbol="BTC-USD",
            opened_at=NOW - timedelta(days=2),
            entry_price=Decimal("60000"),
            quantity=Decimal("2"),
            cost_usd=Decimal("1000"),
            entry_fee_usd=Decimal("2"),
            details={
                "target": "IBIT",
                "structure": "put_credit",
                "expiry": expiry.isoformat(),
                "legs": [
                    {"side": "put", "is_short": True, "strike": 54000.0},
                    {"side": "put", "is_short": False, "strike": 51000.0},
                ],
                "units": 2.0,
                "width": 3000.0,
                "credit_per_unit": 100.0,
                "close_debit_per_unit": 75.0,
                "entry_fee": 2.0,
                "dvol_entry": 0.55,
            },
        )
    )
    s.add(
        ShadowTrade(
            sleeve="vrp_regime_options",
            symbol="BTC-USD",
            opened_at=NOW - timedelta(days=20),
            entry_price=Decimal("58000"),
            quantity=Decimal("1"),
            cost_usd=Decimal("500"),
            entry_fee_usd=Decimal("2"),
            closed_at=NOW - timedelta(days=6),
            exit_price=Decimal("59000"),
            exit_fee_usd=Decimal("2"),
            pnl_usd=Decimal("120"),
            exit_reason="take_profit",
            details={
                "structure": "iron_condor",
                "dvol_entry": 0.6,
                "legs": [
                    {"side": "put", "is_short": True, "strike": 54000.0},
                    {"side": "put", "is_short": False, "strike": 51000.0},
                    {"side": "call", "is_short": True, "strike": 66000.0},
                    {"side": "call", "is_short": False, "strike": 69000.0},
                ],
            },
        )
    )
    for i, eq in enumerate((Decimal("10000"), Decimal("10500"))):
        day = d0 + timedelta(days=i)
        s.add(
            ShadowMark(
                sleeve="vrp_regime_options",
                day=day,
                equity_usd=eq,
                cash_usd=eq,
                exposure_usd=Decimal("0"),
                open_trades=1,
                closed_trades=1,
                note="holding",
                details={
                    "regime": "uptrend",
                    "dvol": 0.55,
                    "dvol_pct": 0.7,
                    "quit_dd_breached": quit_breached,
                },
            )
        )
    # Retired sleeves: history exists but must never surface.
    for retired in ("dip", "funding", "grid", "vrp_condor"):
        s.add(
            ShadowMark(
                sleeve=retired,
                day=d0,
                equity_usd=Decimal("10000"),
                cash_usd=Decimal("10000"),
                exposure_usd=Decimal("0"),
                open_trades=0,
                closed_trades=0,
                note="old",
                details={},
            )
        )
    s.commit()


def test_strategies_requires_auth(seeded) -> None:
    client, _ = seeded
    assert client.get("/api/strategies").status_code == 401


def test_strategies_empty_state(seeded) -> None:
    client, _ = seeded
    _login(client)
    r = client.get("/api/strategies")
    assert r.status_code == 200
    body = r.json()
    assert [s["id"] for s in body["strategies"]] == [
        "regime_composite",
        "vrp_regime_options",
    ]
    port = body["portfolio"]
    assert port["target_weights"] == {
        "regime_composite": 0.8,
        "vrp_regime_options": 0.2,
    }
    assert port["max_drift_pct"] == 0.0
    assert port["incubation"]["status"] == "not_started"
    assert len(port["cone"]) == 7
    assert port["combined_equity_usd"] is None
    assert port["series"] == []
    for strat in body["strategies"]:
        assert strat["incubation"]["status"] == "not_started"
        assert strat["series"] == []
        assert strat["open_positions"] == []
        assert float(strat["starting_equity_usd"]) == 10000.0


def test_strategies_populated(seeded) -> None:
    client, engine = seeded
    _login(client)
    with Session(engine) as s:
        _seed_populated(s)
    body = client.get("/api/strategies").json()

    spot, options = body["strategies"]
    assert spot["id"] == "regime_composite"
    assert spot["sleeve_type"] == "spot"
    assert spot["mode"] == "paper"
    assert spot["risk_limit_pct"] == -0.35
    assert spot["return_pct"] == pytest.approx(0.10)
    assert len(spot["open_positions"]) == 1
    pos = spot["open_positions"][0]
    assert pos["kind"] == "spot"
    assert pos["symbol"] == "BTC-USD"
    assert float(pos["quantity"]) == pytest.approx(0.1)
    assert spot["gate"]["regime"] == "uptrend"
    assert spot["gate"]["active_structure"] == "trend"
    assert spot["gate"]["allowed_now"] is True

    assert options["id"] == "vrp_regime_options"
    assert options["sleeve_type"] == "options"
    assert options["mode"] == "paper"
    assert options["risk_limit_pct"] == -0.086
    assert options["return_pct"] == pytest.approx(0.05)
    assert len(options["open_positions"]) == 1
    cyc = options["open_positions"][0]
    assert cyc["kind"] == "option_cycle"
    assert cyc["structure"] == "put_credit"
    assert cyc["execution_target"] == "IBIT"
    assert len(cyc["legs"]) == 2
    assert cyc["legs"][0] == {"side": "put", "is_short": True, "strike": 54000.0}
    # credit 100, debit 75 -> (100 - 75) / (0.5 * 100) = 0.5
    assert cyc["tp_progress_pct"] == pytest.approx(0.5)
    assert cyc["tp_target_pct"] == pytest.approx(0.5)
    assert cyc["expiry"] == str(TODAY + timedelta(days=30))
    assert cyc["dte_days"] == 30
    # units 2 * (100 - 75) - fee 2 = 48
    assert float(cyc["unrealized_pnl_usd"]) == pytest.approx(48.0)
    assert options["recent_closed"][0]["structure"] == "iron_condor"
    assert options["recent_closed"][0]["dvol_entry"] == pytest.approx(0.6)
    assert options["gate"]["dvol_gate_passed"] is True
    assert options["gate"]["quit_dd_breached"] is False
    assert options["gate"]["allowed_now"] is True

    port = body["portfolio"]
    # Spot +10%, options +5% -> 0.8*1.1 + 0.2*1.05 = 1.09 -> +9%.
    assert port["return_pct"] == pytest.approx(0.09)
    assert float(port["combined_equity_usd"]) == pytest.approx(10900.0)
    assert port["actual_weights"]["regime_composite"] == pytest.approx(0.88 / 1.09)
    assert port["actual_weights"]["vrp_regime_options"] == pytest.approx(0.21 / 1.09)
    assert port["max_drift_pct"] == pytest.approx(0.88 / 1.09 - 0.8)
    assert spot["current_weight"] == pytest.approx(0.88 / 1.09)
    assert spot["drift_pct"] == pytest.approx(0.88 / 1.09 - 0.8)
    assert options["drift_pct"] == pytest.approx(0.21 / 1.09 - 0.2)
    assert port["incubation"]["status"] == "incubating"
    assert port["in_incubation_cone"] is not None
    assert len(port["series"]) == 2
    last = port["series"][-1]
    assert float(last["spot_equity_usd"]) == pytest.approx(8800.0)
    assert float(last["options_equity_usd"]) == pytest.approx(2100.0)
    assert last["cone_p10_usd"] is not None

    # Retired sleeves never surface even with history in Postgres.
    ids = [s["id"] for s in body["strategies"]]
    for retired in ("dip", "funding", "grid", "vrp_condor"):
        assert retired not in ids


def test_strategies_quit_dd_breach_blocks_entries(seeded) -> None:
    client, engine = seeded
    _login(client)
    with Session(engine) as s:
        _seed_populated(s, quit_breached=True)
    body = client.get("/api/strategies").json()
    options = body["strategies"][1]
    assert options["gate"]["quit_dd_breached"] is True
    assert options["gate"]["allowed_now"] is False
