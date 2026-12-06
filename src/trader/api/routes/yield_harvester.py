"""Read-only proxy for the optional Yield Harvester HTTP API."""

import http.client
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query

from trader.api.auth import AuthRequired
from trader.api.schemas import (
    YieldBriefingDocOut,
    YieldBriefingHistoryOut,
    YieldNavOut,
    YieldSummaryOut,
    YieldTradesOut,
)
from trader.core.config import get_settings

router = APIRouter(dependencies=[AuthRequired])

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PORTFOLIO_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


def _fetch_json(base_url: str, path: str, timeout: float) -> tuple[int, Any]:
    url = base_url.rstrip("/") + path
    request = urllib.request.Request(url, headers={"User-Agent": "trader-api/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            try:
                body = response.read()
            except http.client.IncompleteRead as exc:
                raise OSError("truncated upstream response") from exc
            return response.status, json.loads(body.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, None


def _fetch_text(base_url: str, path: str, timeout: float) -> tuple[int, str]:
    url = base_url.rstrip("/") + path
    request = urllib.request.Request(url, headers={"User-Agent": "trader-api/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            try:
                body = response.read()
            except http.client.IncompleteRead as exc:
                raise OSError("truncated upstream response") from exc
            return response.status, body.decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, ""


def _base_and_timeout() -> tuple[str, float]:
    settings = get_settings()
    return (
        settings.yield_harvester_url.strip(),
        settings.yield_harvester_timeout_seconds,
    )


def _valid_portfolio(portfolio_id: str | None) -> None:
    if portfolio_id is not None and not PORTFOLIO_RE.fullmatch(portfolio_id):
        raise HTTPException(status_code=400, detail="invalid portfolio_id")


def _dict_payload(payload: Any) -> dict[str, Any] | None:
    return payload if isinstance(payload, dict) else None


def _rows_payload(payload: Any) -> list[dict[str, Any]]:
    rows: Any = payload.get("rows") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, dict)]


def _upstream_error(path: str, status: int) -> str:
    return f"upstream {path} returned HTTP {status}"


def _recent_days(rows: list[dict[str, Any]], days: int | None) -> list[dict[str, Any]]:
    if days is None:
        return rows
    dates: list[str] = []
    for row in rows:
        day = row.get("date")
        if isinstance(day, str) and day not in dates:
            dates.append(day)
    keep = set(dates[-days:])
    return [row for row in rows if row.get("date") in keep]


@router.get("/api/yield/summary", response_model=YieldSummaryOut)
def yield_summary() -> YieldSummaryOut:
    base_url, timeout = _base_and_timeout()
    if not base_url:
        return YieldSummaryOut(configured=False, reachable=False)
    try:
        health_status, health_payload = _fetch_json(base_url, "/api/health", timeout)
        if health_status >= 400:
            return YieldSummaryOut(
                configured=True,
                reachable=False,
                error=_upstream_error("/api/health", health_status),
            )
        briefing_status, briefing_payload = _fetch_json(
            base_url, "/api/briefing/latest", timeout
        )
        scan_status, scan_payload = _fetch_json(base_url, "/api/scan/latest", timeout)
    except (OSError, TimeoutError, ValueError) as exc:
        return YieldSummaryOut(configured=True, reachable=False, error=str(exc))

    briefing = _dict_payload(briefing_payload) if briefing_status != 404 else None
    scan = _dict_payload(scan_payload) if scan_status != 404 else None
    error = None
    if briefing_status != 404 and briefing_status >= 400:
        error = _upstream_error("/api/briefing/latest", briefing_status)
    elif scan_status != 404 and scan_status >= 400:
        error = _upstream_error("/api/scan/latest", scan_status)
    return YieldSummaryOut(
        configured=True,
        reachable=True,
        error=error,
        health=_dict_payload(health_payload),
        briefing=briefing,
        scan=scan,
    )


@router.get("/api/yield/nav", response_model=YieldNavOut)
def yield_nav(
    portfolio_id: str | None = None,
    days: int | None = Query(default=None, ge=1, le=730),
) -> YieldNavOut:
    _valid_portfolio(portfolio_id)
    base_url, timeout = _base_and_timeout()
    if not base_url:
        return YieldNavOut(configured=False, reachable=False)

    params: dict[str, str] = {"order": "asc"}
    if portfolio_id is not None:
        params["portfolio_id"] = portfolio_id
    path = "/api/ledger/nav?" + urllib.parse.urlencode(params)
    try:
        status, payload = _fetch_json(base_url, path, timeout)
    except (OSError, TimeoutError, ValueError) as exc:
        return YieldNavOut(configured=True, reachable=False, error=str(exc))
    if status >= 400:
        return YieldNavOut(
            configured=True,
            reachable=False,
            error=_upstream_error("/api/ledger/nav", status),
        )

    rows = _recent_days(_rows_payload(payload), days)
    return YieldNavOut(configured=True, reachable=True, count=len(rows), rows=rows)


@router.get("/api/yield/trades", response_model=YieldTradesOut)
def yield_trades(
    portfolio_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    order: Literal["asc", "desc"] = "desc",
) -> YieldTradesOut:
    _valid_portfolio(portfolio_id)
    base_url, timeout = _base_and_timeout()
    if not base_url:
        return YieldTradesOut(configured=False, reachable=False)

    params: dict[str, str | int] = {"limit": limit, "order": order}
    if portfolio_id is not None:
        params["portfolio_id"] = portfolio_id
    path = "/api/ledger/trades?" + urllib.parse.urlencode(params)
    try:
        status, payload = _fetch_json(base_url, path, timeout)
    except (OSError, TimeoutError, ValueError) as exc:
        return YieldTradesOut(configured=True, reachable=False, error=str(exc))
    if status >= 400:
        return YieldTradesOut(
            configured=True,
            reachable=False,
            error=_upstream_error("/api/ledger/trades", status),
        )

    rows = _rows_payload(payload)
    return YieldTradesOut(configured=True, reachable=True, count=len(rows), rows=rows)


@router.get("/api/yield/briefings", response_model=YieldBriefingHistoryOut)
def yield_briefings() -> YieldBriefingHistoryOut:
    base_url, timeout = _base_and_timeout()
    if not base_url:
        return YieldBriefingHistoryOut(configured=False, reachable=False)
    try:
        status, payload = _fetch_json(base_url, "/api/briefing/history", timeout)
    except (OSError, TimeoutError, ValueError) as exc:
        return YieldBriefingHistoryOut(configured=True, reachable=False, error=str(exc))
    if status >= 400:
        return YieldBriefingHistoryOut(
            configured=True,
            reachable=False,
            error=_upstream_error("/api/briefing/history", status),
        )

    raw_dates: Any = payload.get("dates") if isinstance(payload, dict) else payload
    dates = (
        [day for day in raw_dates if isinstance(day, str)]
        if isinstance(raw_dates, list)
        else []
    )
    return YieldBriefingHistoryOut(configured=True, reachable=True, dates=dates)


@router.get("/api/yield/briefings/{day}", response_model=YieldBriefingDocOut)
def yield_briefing_doc(day: str) -> YieldBriefingDocOut:
    if not DATE_RE.fullmatch(day):
        raise HTTPException(status_code=400, detail="invalid briefing date")
    try:
        date.fromisoformat(day)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid briefing date") from exc

    base_url, timeout = _base_and_timeout()
    if not base_url:
        raise HTTPException(status_code=503, detail="yield harvester not configured")
    try:
        status, text = _fetch_text(base_url, f"/api/briefing/{day}.md", timeout)
    except (OSError, TimeoutError, ValueError) as exc:
        raise HTTPException(
            status_code=503, detail=f"yield harvester unreachable: {exc}"
        ) from exc
    if status == 404:
        raise HTTPException(status_code=404, detail="briefing not found")
    if status >= 400:
        raise HTTPException(status_code=503, detail="yield harvester upstream error")
    return YieldBriefingDocOut(date=day, markdown=text)
