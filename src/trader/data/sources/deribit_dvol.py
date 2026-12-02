"""Deribit public daily DVOL (volatility index) source (spec P3.2).

Fetches closed daily annualized implied volatility bars for BTC and ETH from
Deribit's public ``get_volatility_index_data`` endpoint (no API key), converts
percentage points (e.g. ``62.5``) into decimal annualized vol (``0.625``),
and persists them idempotently into ``vol_index``.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from trader.core.clock import Clock
from trader.ledger.models import VolIndex

DVOL_API = "https://www.deribit.com/api/v2/public/get_volatility_index_data"
CURRENCIES: dict[str, str] = {"BTC": "BTC-USD", "ETH": "ETH-USD"}
_CHUNK_MS = 180 * 86_400_000
_DAY_MS = 86_400_000


def _fetch_json(url: str, params: dict[str, Any], *, client: Any | None = None) -> Any:
    if client is not None:
        resp = client.get(url, params=params)
        resp.raise_for_status()
        return resp.json()
    full_url = f"{url}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(full_url, headers={"User-Agent": "trader/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310
        return json.loads(r.read())


def fetch_daily_dvol(
    currency: str,
    start: datetime,
    end: datetime,
    *,
    client: Any | None = None,
) -> list[dict[str, Any]]:
    """Fetch closed daily DVOL bars for ``currency`` in ``[start, end)``."""
    if currency not in CURRENCIES:
        raise ValueError(f"unsupported DVOL currency {currency!r}")
    symbol = CURRENCIES[currency]
    today_utc = end.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    today_ms = int(today_utc.timestamp() * 1000)
    start_ms = int(start.astimezone(UTC).timestamp() * 1000)

    by_time: dict[datetime, dict[str, Any]] = {}
    while start_ms < today_ms:
        payload = _fetch_json(
            DVOL_API,
            {
                "currency": currency,
                "start_timestamp": start_ms,
                "end_timestamp": min(start_ms + _CHUNK_MS, today_ms - 1),
                "resolution": 86400,
            },
            client=client,
        )
        data = (payload.get("result") or {}).get("data") or []
        if not data:
            break
        for row in data:
            ts_ms = int(row[0])
            if ts_ms >= today_ms:  # still-open UTC day
                continue
            bar_time = datetime.fromtimestamp(ts_ms / 1000, tz=UTC)
            by_time[bar_time] = {
                "symbol": symbol,
                "time": bar_time,
                "open": Decimal(str(row[1])) / Decimal("100"),
                "high": Decimal(str(row[2])) / Decimal("100"),
                "low": Decimal(str(row[3])) / Decimal("100"),
                "close": Decimal(str(row[4])) / Decimal("100"),
                "source": "deribit",
            }
        next_start = int(data[-1][0]) + _DAY_MS
        if next_start <= start_ms or next_start >= today_ms:
            break
        start_ms = next_start

    return [by_time[t] for t in sorted(by_time)]


def collect_dvol(
    session: Session,
    clock: Clock,
    *,
    lookback_days: int = 300,
    client: Any | None = None,
) -> int:
    """Upsert missing closed daily DVOL bars into ``vol_index``."""
    now = clock.now().astimezone(UTC)
    today_utc = now.replace(hour=0, minute=0, second=0, microsecond=0)

    all_rows: list[dict[str, Any]] = []
    for currency, symbol in CURRENCIES.items():
        last_time = session.scalar(
            select(func.max(VolIndex.time)).where(VolIndex.symbol == symbol)
        )
        if last_time is not None:
            if last_time.tzinfo is None:
                last_time = last_time.replace(tzinfo=UTC)
            start = last_time + timedelta(days=1)
        else:
            start = today_utc - timedelta(days=lookback_days)
        if start >= today_utc:
            continue
        all_rows.extend(fetch_daily_dvol(currency, start, now, client=client))

    if not all_rows:
        return 0

    with session.begin_nested():
        result = session.execute(
            insert(VolIndex).values(all_rows).on_conflict_do_nothing()
        )
    rowcount = getattr(result, "rowcount", None)
    return (
        int(rowcount) if isinstance(rowcount, int) and rowcount >= 0 else len(all_rows)
    )
