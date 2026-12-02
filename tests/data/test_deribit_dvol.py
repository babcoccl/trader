"""P3.2: Deribit daily DVOL source & collector integration tests (offline)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from unittest.mock import MagicMock

import pytest

from trader.core.clock import FrozenClock
from trader.data.collector import Collector
from trader.data.sources import deribit_dvol


def _fake_client(payload: dict[str, Any]) -> Any:
    resp = MagicMock()
    resp.json.return_value = payload
    resp.raise_for_status.return_value = None
    client = MagicMock()
    client.get.return_value = resp
    return client


def test_fetch_daily_dvol_converts_decimal_and_drops_open_day() -> None:
    """Raw percentage points (62.5) convert to Decimal('0.625'); open day dropped."""
    day1 = datetime(2026, 11, 29, 0, 0, tzinfo=UTC)
    day2 = datetime(2026, 11, 30, 0, 0, tzinfo=UTC)
    open_day = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
    now = datetime(2026, 12, 1, 14, 0, tzinfo=UTC)

    client = _fake_client(
        {
            "result": {
                "data": [
                    [int(day1.timestamp() * 1000), 60.0, 64.0, 59.0, 62.5],
                    [int(day2.timestamp() * 1000), 62.5, 65.0, 61.0, 63.0],
                    [int(open_day.timestamp() * 1000), 63.0, 66.0, 62.0, 64.0],
                ]
            }
        }
    )

    rows = deribit_dvol.fetch_daily_dvol("BTC", day1, now, client=client)
    assert len(rows) == 2
    assert rows[0]["symbol"] == "BTC-USD"
    assert rows[0]["time"] == day1
    assert rows[0]["open"] == Decimal("0.60")
    assert rows[0]["high"] == Decimal("0.64")
    assert rows[0]["low"] == Decimal("0.59")
    assert rows[0]["close"] == Decimal("0.625")
    assert rows[0]["source"] == "deribit"
    assert rows[1]["time"] == day2


def test_collect_dvol_idempotent_when_already_up_to_date() -> None:
    """Re-running collect_dvol after today-1d is stored fetches and inserts nothing."""
    now = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    yesterday = datetime(2026, 11, 30, 0, 0, tzinfo=UTC)
    clock = FrozenClock(now)

    # First run: empty DB -> fetches both BTC and ETH, executes savepoint insert.
    session = MagicMock()
    session.scalar.side_effect = [None, None]
    session.execute.return_value = MagicMock(rowcount=2)
    client = _fake_client(
        {"result": {"data": [[int(yesterday.timestamp() * 1000), 55, 58, 54, 56]]}}
    )
    inserted = deribit_dvol.collect_dvol(session, clock, lookback_days=7, client=client)
    assert inserted == 2
    session.begin_nested.assert_called_once()
    session.execute.assert_called_once()

    # Second run: DB already has yesterday -> 0 HTTP calls, 0 inserts.
    session2 = MagicMock()
    session2.scalar.side_effect = [yesterday, yesterday]
    client2 = _fake_client({"result": {"data": []}})
    inserted2 = deribit_dvol.collect_dvol(
        session2, clock, lookback_days=7, client=client2
    )
    assert inserted2 == 0
    client2.get.assert_not_called()
    session2.execute.assert_not_called()


def test_collector_survives_deribit_error_and_throttles(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Deribit HTTP outage logs a warning without raising and respects 1h throttle."""
    clock = FrozenClock(datetime(2026, 12, 1, 12, 0, tzinfo=UTC))
    collector = Collector(
        sources=[MagicMock()], clock=clock, funding_source=MagicMock()
    )
    calls = 0

    def boom(_session: Any, _clock: Any) -> int:
        nonlocal calls
        calls += 1
        raise RuntimeError("deribit 503")

    monkeypatch.setattr("trader.data.collector.collect_dvol", boom)

    # First call fails softly without raising.
    collector._collect_dvol(MagicMock(), clock.now())
    assert calls == 1

    # Within 1 hour: throttled (no second call).
    clock.advance(timedelta(minutes=30))
    collector._collect_dvol(MagicMock(), clock.now())
    assert calls == 1

    # After 1 hour: retries and still fails softly.
    clock.advance(timedelta(minutes=31))
    collector._collect_dvol(MagicMock(), clock.now())
    assert calls == 2


def test_fetch_daily_dvol_rejects_unknown_currency() -> None:
    now = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    with pytest.raises(ValueError, match="unsupported DVOL currency"):
        deribit_dvol.fetch_daily_dvol("SOL", now - timedelta(days=2), now)
