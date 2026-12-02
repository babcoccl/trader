"""P3.1: Unattended paper-mode auto-approval tests."""

from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from trader.api.routes import settings as settings_route
from trader.core.clock import FrozenClock
from trader.core.config import Settings
from trader.core.runtime_settings import RuntimeConfig
from trader.plans import approval
from trader.risk.limits import Limits


def _runtime_cfg(
    *, paper_auto_approve_all: bool = True, auto_approve_enabled: bool = False
) -> RuntimeConfig:
    return RuntimeConfig(
        subsidy_enabled=False,
        subsidy_target_volume_usd=Decimal("10000"),
        subsidy_daily_cap_usd=Decimal("2000"),
        subsidy_adx_max=30.0,
        subsidy_order_notional_usd=Decimal("250"),
        subsidy_order_levels=2,
        subsidy_spread_bps=5.0,
        subsidy_refresh_seconds=20,
        subsidy_auto_seed=False,
        auto_approve_enabled=auto_approve_enabled,
        auto_approve_max_notional_usd=Decimal("750"),
        auto_approve_max_loss_pct=Decimal("0.015"),
        paper_auto_approve_all=paper_auto_approve_all,
    )


def _large_plan() -> SimpleNamespace:
    return SimpleNamespace(
        id=42,
        status="pending",
        sleeve="daily",
        reference_price=Decimal("50000"),
        worst_case_loss=Decimal("1000"),
        entry_orders=[{"quantity": "0.1", "price": "50000"}],  # $5,000 > $750
    )


def test_paper_mode_auto_approves_large_strategic_plan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In paper mode with live_enabled=False, large plans auto-approve as 'auto'."""
    monkeypatch.setattr(
        approval, "get_settings", lambda: Settings(mode="paper", live_enabled=False)
    )
    monkeypatch.setattr(
        approval,
        "load_runtime_overrides",
        lambda _s: _runtime_cfg(paper_auto_approve_all=True),
    )
    monkeypatch.setattr(
        approval.risk,
        "state",
        lambda _s, _c: SimpleNamespace(halted=False, price_age_seconds={}),
    )
    approve_mock = MagicMock()
    monkeypatch.setattr(approval, "approve", approve_mock)

    clock = FrozenClock(datetime(2026, 12, 1, 0, 5, tzinfo=UTC))
    ok = approval.maybe_auto_approve(
        MagicMock(),
        _large_plan(),
        clock,
        limits=Limits(),  # type: ignore[arg-type]
    )
    assert ok is True
    approve_mock.assert_called_once()
    assert approve_mock.call_args.kwargs["actor"] == "auto"
    assert approve_mock.call_args.kwargs["size_fraction"] == Decimal("1")


def test_halted_blocks_paper_auto_approve_all(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """35% drawdown halt blocks auto-approval even when paper_auto_approve_all=True."""
    monkeypatch.setattr(
        approval, "get_settings", lambda: Settings(mode="paper", live_enabled=False)
    )
    monkeypatch.setattr(
        approval,
        "load_runtime_overrides",
        lambda _s: _runtime_cfg(paper_auto_approve_all=True),
    )
    monkeypatch.setattr(
        approval.risk,
        "state",
        lambda _s, _c: SimpleNamespace(halted=True, price_age_seconds={}),
    )
    approve_mock = MagicMock()
    monkeypatch.setattr(approval, "approve", approve_mock)

    clock = FrozenClock(datetime(2026, 12, 1, 0, 5, tzinfo=UTC))
    ok = approval.maybe_auto_approve(
        MagicMock(),
        _large_plan(),
        clock,
        limits=Limits(),  # type: ignore[arg-type]
    )
    assert ok is False
    approve_mock.assert_not_called()


@pytest.mark.parametrize(
    ("mode", "live_enabled"),
    [("live", False), ("paper", True), ("live", True)],
)
def test_live_mode_ignores_paper_auto_approve_all(
    monkeypatch: pytest.MonkeyPatch, mode: str, live_enabled: bool
) -> None:
    """When mode != 'paper' or live_enabled is True, ignore paper_auto_approve_all."""
    monkeypatch.setattr(
        approval,
        "get_settings",
        lambda: Settings(mode=mode, live_enabled=live_enabled),  # type: ignore[arg-type]
    )
    monkeypatch.setattr(
        approval,
        "load_runtime_overrides",
        lambda _s: _runtime_cfg(
            paper_auto_approve_all=True, auto_approve_enabled=False
        ),
    )
    monkeypatch.setattr(
        approval.risk,
        "state",
        lambda _s, _c: SimpleNamespace(halted=False, price_age_seconds={}),
    )
    approve_mock = MagicMock()
    monkeypatch.setattr(approval, "approve", approve_mock)

    clock = FrozenClock(datetime(2026, 12, 1, 0, 5, tzinfo=UTC))
    ok = approval.maybe_auto_approve(
        MagicMock(),
        _large_plan(),
        clock,
        limits=Limits(),  # type: ignore[arg-type]
    )
    assert ok is False
    approve_mock.assert_not_called()


def test_put_settings_rejects_paper_auto_approve_all_in_live_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PUT /api/settings/paper_auto_approve_all returns 400 when live mode is active."""
    monkeypatch.setattr(
        settings_route,
        "get_settings",
        lambda: Settings(mode="live", live_enabled=False),
    )
    body = settings_route.SettingPut(value=True)
    with pytest.raises(HTTPException) as exc_info:
        settings_route.put("paper_auto_approve_all", body, session=MagicMock())
    assert exc_info.value.status_code == 400

    # Allowed in paper mode with live_enabled=False.
    monkeypatch.setattr(
        settings_route,
        "get_settings",
        lambda: Settings(mode="paper", live_enabled=False),
    )
    existing = SimpleNamespace(
        key="paper_auto_approve_all",
        value=False,
        updated_at=datetime(2026, 12, 1, tzinfo=UTC),
    )
    session = MagicMock()
    session.get.return_value = existing
    session.flush.side_effect = lambda: setattr(
        existing, "updated_at", datetime(2026, 12, 1, tzinfo=UTC)
    )
    out = settings_route.put("paper_auto_approve_all", body, session=session)
    assert out.key == "paper_auto_approve_all"
    assert out.value is True
