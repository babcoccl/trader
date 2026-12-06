"""Offline tests for the read-only Yield Harvester proxy routes."""

import http.client
import urllib.request
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from trader.api.app import app
from trader.api.routes import yield_harvester
from trader.core.config import get_settings


@pytest.fixture(autouse=True)
def clean_yield_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("TRADER_DASHBOARD_PASSWORD", "pw")
    monkeypatch.delenv("TRADER_YIELD_HARVESTER_URL", raising=False)
    monkeypatch.delenv("TRADER_YIELD_HARVESTER_TIMEOUT_SECONDS", raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def _login(client: TestClient) -> None:
    response = client.post("/api/login", json={"password": "pw"})
    assert response.status_code == 200


def _configure(monkeypatch: pytest.MonkeyPatch, url: str = "http://yield-test") -> None:
    monkeypatch.setenv("TRADER_YIELD_HARVESTER_URL", url)
    get_settings.cache_clear()


def test_yield_routes_require_authentication(client: TestClient) -> None:
    for path in (
        "/api/yield/summary",
        "/api/yield/nav",
        "/api/yield/trades",
        "/api/yield/briefings",
        "/api/yield/briefings/2026-12-06",
    ):
        assert client.get(path).status_code == 401, path


def test_unconfigured_routes_degrade_gracefully(client: TestClient) -> None:
    _login(client)
    for path in (
        "/api/yield/summary",
        "/api/yield/nav",
        "/api/yield/trades",
        "/api/yield/briefings",
    ):
        response = client.get(path)
        assert response.status_code == 200, path
        body = response.json()
        assert body["configured"] is False
        assert body["reachable"] is False
    assert client.get("/api/yield/briefings/2026-12-06").status_code == 503


def test_unreachable_upstream_degrades_gracefully(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure(monkeypatch)
    _login(client)

    def raise_oserror(base_url: str, path: str, timeout: float) -> tuple[int, Any]:
        raise OSError("upstream down")

    monkeypatch.setattr(yield_harvester, "_fetch_json", raise_oserror)
    monkeypatch.setattr(yield_harvester, "_fetch_text", raise_oserror)

    for path in (
        "/api/yield/summary",
        "/api/yield/nav",
        "/api/yield/trades",
        "/api/yield/briefings",
    ):
        response = client.get(path)
        assert response.status_code == 200, path
        body = response.json()
        assert body["configured"] is True
        assert body["reachable"] is False
        assert body["error"]
    assert client.get("/api/yield/briefings/2026-12-06").status_code == 503


def test_summary_aggregates_upstream_payloads(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure(monkeypatch)
    _login(client)

    def fake_fetch_json(base_url: str, path: str, timeout: float) -> tuple[int, Any]:
        payloads = {
            "/api/health": {"status": "ok"},
            "/api/briefing/latest": {"date": "2026-12-06"},
            "/api/scan/latest": {"opportunities": 3},
        }
        return 200, payloads[path]

    monkeypatch.setattr(yield_harvester, "_fetch_json", fake_fetch_json)
    response = client.get("/api/yield/summary")
    assert response.status_code == 200
    assert response.json() == {
        "configured": True,
        "reachable": True,
        "error": None,
        "health": {"status": "ok"},
        "briefing": {"date": "2026-12-06"},
        "scan": {"opportunities": 3},
    }


def test_summary_treats_missing_briefing_as_empty(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure(monkeypatch)
    _login(client)

    def fake_fetch_json(base_url: str, path: str, timeout: float) -> tuple[int, Any]:
        if path == "/api/briefing/latest":
            return 404, None
        if path == "/api/scan/latest":
            return 404, None
        return 200, {"status": "ok"}

    monkeypatch.setattr(yield_harvester, "_fetch_json", fake_fetch_json)
    response = client.get("/api/yield/summary")
    assert response.status_code == 200
    body = response.json()
    assert body["reachable"] is True
    assert body["briefing"] is None
    assert body["scan"] is None


def test_nav_days_filters_distinct_dates_not_rows(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure(monkeypatch)
    _login(client)
    portfolios = [f"mode_{letter}_5k" for letter in "abcde"]
    rows = [
        {"date": f"2026-12-0{day}", "portfolio_id": portfolio, "nav": 5000 + day}
        for day in range(1, 5)
        for portfolio in portfolios
    ]
    seen_paths: list[str] = []

    def fake_fetch_json(base_url: str, path: str, timeout: float) -> tuple[int, Any]:
        seen_paths.append(path)
        return 200, {"rows": rows}

    monkeypatch.setattr(yield_harvester, "_fetch_json", fake_fetch_json)
    response = client.get("/api/yield/nav?days=2")
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 10
    assert len(body["rows"]) == 10
    assert {row["date"] for row in body["rows"]} == {"2026-12-03", "2026-12-04"}
    assert {row["portfolio_id"] for row in body["rows"]} == set(portfolios)
    assert [row["date"] for row in body["rows"]] == sorted(
        row["date"] for row in body["rows"]
    )
    assert seen_paths == ["/api/ledger/nav?order=asc"]


def test_trades_forwards_filters_and_rejects_bad_portfolio(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure(monkeypatch)
    _login(client)
    seen_paths: list[str] = []

    def fake_fetch_json(base_url: str, path: str, timeout: float) -> tuple[int, Any]:
        seen_paths.append(path)
        return 200, {"rows": [{"id": 1, "portfolio_id": "mode_a_5k"}]}

    monkeypatch.setattr(yield_harvester, "_fetch_json", fake_fetch_json)
    response = client.get("/api/yield/trades?portfolio_id=mode_a_5k&limit=20")
    assert response.status_code == 200
    assert response.json()["count"] == 1
    assert seen_paths == [
        "/api/ledger/trades?limit=20&order=desc&portfolio_id=mode_a_5k"
    ]
    assert client.get("/api/yield/trades?portfolio_id=../bad").status_code == 400


def test_briefing_history_and_markdown_document(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure(monkeypatch)
    _login(client)

    def fake_fetch_json(base_url: str, path: str, timeout: float) -> tuple[int, Any]:
        return 200, {"dates": ["2026-12-05", "2026-12-06"]}

    def fake_fetch_text(base_url: str, path: str, timeout: float) -> tuple[int, str]:
        assert path == "/api/briefing/2026-12-06.md"
        return 200, "# Briefing\n\nBuy nothing."

    monkeypatch.setattr(yield_harvester, "_fetch_json", fake_fetch_json)
    monkeypatch.setattr(yield_harvester, "_fetch_text", fake_fetch_text)

    history = client.get("/api/yield/briefings")
    assert history.status_code == 200
    assert history.json()["dates"] == ["2026-12-05", "2026-12-06"]

    document = client.get("/api/yield/briefings/2026-12-06")
    assert document.status_code == 200
    assert document.json() == {
        "date": "2026-12-06",
        "markdown": "# Briefing\n\nBuy nothing.",
    }


def test_briefing_document_not_found_and_invalid_dates(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure(monkeypatch)
    _login(client)

    def fake_fetch_text(base_url: str, path: str, timeout: float) -> tuple[int, str]:
        return 404, ""

    monkeypatch.setattr(yield_harvester, "_fetch_text", fake_fetch_text)
    assert client.get("/api/yield/briefings/2026-12-06").status_code == 404
    assert client.get("/api/yield/briefings/2026-13-01").status_code == 400
    assert client.get("/api/yield/briefings/..%2Fsecret").status_code in {400, 404}


def test_summary_surfaces_failed_report_status(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure(monkeypatch)
    _login(client)

    def fake_fetch_json(base_url: str, path: str, timeout: float) -> tuple[int, Any]:
        if path == "/api/briefing/latest":
            return 500, None
        if path == "/api/scan/latest":
            return 404, None
        return 200, {"status": "ok"}

    monkeypatch.setattr(yield_harvester, "_fetch_json", fake_fetch_json)
    response = client.get("/api/yield/summary")
    assert response.status_code == 200
    body = response.json()
    assert body["reachable"] is True
    assert body["error"] == "upstream /api/briefing/latest returned HTTP 500"
    assert body["briefing"] is None


def test_fetch_json_converts_truncated_response_to_oserror(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class TruncatedResponse:
        status = 200

        def __enter__(self) -> "TruncatedResponse":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self) -> bytes:
            raise http.client.IncompleteRead(b"partial", 10)

    def fake_urlopen(*args: object, **kwargs: object) -> TruncatedResponse:
        return TruncatedResponse()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(OSError, match="truncated upstream response"):
        yield_harvester._fetch_json("http://yield-test", "/api/health", 1.0)
