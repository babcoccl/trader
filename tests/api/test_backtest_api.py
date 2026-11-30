"""Contract tests for POST /api/backtests/run (real engine)."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from trader.api.schemas import BacktestResult
from trader.core.config import get_settings

PASSWORD = "test-dashboard-password"


@pytest.fixture()
def client(monkeypatch) -> Iterator[TestClient]:
    monkeypatch.setenv("TRADER_DASHBOARD_PASSWORD", PASSWORD)
    get_settings.cache_clear()
    from trader.api.app import app

    yield TestClient(app)
    get_settings.cache_clear()


def _login(client: TestClient) -> None:
    r = client.post("/api/login", json={"password": PASSWORD})
    assert r.status_code == 200


def test_run_requires_login(client: TestClient) -> None:
    assert client.post("/api/backtests/run", json={}).status_code == 401


def test_run_ok(client: TestClient) -> None:
    _login(client)
    r = client.post("/api/backtests/run", json={"starting_capital": 5000.0})
    assert r.status_code == 200
    result = BacktestResult.model_validate(r.json())
    assert result.timeseries_data
    # First point is marked at day-1 close: near, but not exactly, capital
    assert 3500.0 < float(result.timeseries_data[0].equity) < 7000.0


def test_run_defaults(client: TestClient) -> None:
    _login(client)
    r = client.post("/api/backtests/run", json={})
    assert r.status_code == 200
    result = BacktestResult.model_validate(r.json())
    assert 7000.0 < float(result.timeseries_data[0].equity) < 14000.0


def test_run_bad_payload_422(client: TestClient) -> None:
    _login(client)
    for body in (
        {"starting_capital": "lots"},
        {"starting_capital": 0},
        {"starting_capital": -100},
        {"starting_capital": "Infinity"},
        {"start_date": "not-a-date"},
        {"start_date": "2024-12-31", "end_date": "2024-01-01"},
    ):
        r = client.post("/api/backtests/run", json=body)
        assert r.status_code == 422, body


def test_run_real_engine_btc_eth_2024(client: TestClient) -> None:
    _login(client)
    r = client.post(
        "/api/backtests/run",
        json={
            "asset_universe": ["BTC-USD", "ETH-USD"],
            "start_date": "2024-01-01",
            "end_date": "2024-12-31",
            "starting_capital": 10000.0,
        },
    )
    assert r.status_code == 200
    result = BacktestResult.model_validate(r.json())
    # ~365 daily points, all schema-validated
    assert len(result.timeseries_data) > 300
    m = result.summary_metrics
    for value in (m.cagr, m.benchmark_cagr, m.max_drawdown, m.win_rate):
        assert value == pytest.approx(value)  # finite numbers
    assert -1.0 < m.cagr < 10.0
    assert -1.0 < m.benchmark_cagr < 10.0
    assert 0.0 <= m.max_drawdown <= 1.0
    assert 0.0 <= m.win_rate <= 1.0
    assert m.total_fees_paid >= 0
    assert m.total_trades >= 0
    assert all(t.asset in ("BTC-USD", "ETH-USD") for t in result.trade_log)


def test_run_fee_tier_changes_total_fees(client: TestClient) -> None:
    _login(client)
    fees = {}
    for tier in ("coinbase_tier_1", "coinbase_tier_3"):
        r = client.post(
            "/api/backtests/run",
            json={
                "asset_universe": ["BTC-USD", "ETH-USD"],
                "start_date": "2024-01-01",
                "end_date": "2024-12-31",
                "assumed_fee_tier": tier,
            },
        )
        assert r.status_code == 200, tier
        fees[tier] = float(
            BacktestResult.model_validate(r.json()).summary_metrics.total_fees_paid
        )
    # 40bps vs 15bps per side (plus shared 1bp slippage): ~2.56x, same trades
    assert fees["coinbase_tier_1"] > fees["coinbase_tier_3"] * 2
    assert fees["coinbase_tier_1"] < fees["coinbase_tier_3"] * 3


def test_run_unavailable_asset_400(client: TestClient) -> None:
    _login(client)
    r = client.post(
        "/api/backtests/run",
        json={"asset_universe": ["FAKE-USD", "NOPE-USD"]},
    )
    assert r.status_code == 400
    assert "assets" in r.json()["detail"]


def test_run_partial_universe_graceful(client: TestClient) -> None:
    _login(client)
    r = client.post(
        "/api/backtests/run",
        json={"asset_universe": ["BTC-USD", "DOGE-USD"]},
    )
    assert r.status_code == 200
    result = BacktestResult.model_validate(r.json())
    assert result.timeseries_data


def test_run_duplicate_assets_ok(client: TestClient) -> None:
    _login(client)
    dup = client.post(
        "/api/backtests/run",
        json={"asset_universe": ["BTC-USD", "BTC-USD", "ETH-USD"]},
    )
    assert dup.status_code == 200
    deduped = client.post(
        "/api/backtests/run",
        json={"asset_universe": ["BTC-USD", "ETH-USD"]},
    )
    assert deduped.status_code == 200
    # Dedupe makes the requests identical end to end
    assert dup.json() == deduped.json()


def test_run_multi_asset_2023_2024(client: TestClient) -> None:
    _login(client)
    r = client.post(
        "/api/backtests/run",
        json={
            "asset_universe": ["BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD"],
            "start_date": "2023-01-01",
            "end_date": "2024-12-31",
        },
    )
    assert r.status_code == 200
    result = BacktestResult.model_validate(r.json())
    assert len(result.timeseries_data) > 700
    assets = {t.asset for t in result.trade_log}
    assert assets <= {"BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD"}
    assert len(assets) > 1


def test_run_nonpositive_vol_target_400(client: TestClient) -> None:
    _login(client)
    for vt in (0, -0.4):
        r = client.post("/api/backtests/run", json={"vol_target": vt})
        assert r.status_code == 400, vt


def test_run_unknown_fee_tier_400(client: TestClient) -> None:
    _login(client)
    r = client.post(
        "/api/backtests/run",
        json={"assumed_fee_tier": "free_money"},
    )
    assert r.status_code == 400


def test_run_cross_sectional_momentum(client: TestClient) -> None:
    _login(client)
    r = client.post(
        "/api/backtests/run",
        json={
            "strategy_sleeve": "cross_sectional_momentum",
            "asset_universe": [
                "BTC-USD",
                "ETH-USD",
                "SOL-USD",
                "XRP-USD",
                "DOGE-USD",
                "ADA-USD",
            ],
            "start_date": "2023-01-01",
            "end_date": "2024-12-31",
        },
    )
    assert r.status_code == 200
    result = BacktestResult.model_validate(r.json())
    assert len(result.timeseries_data) > 700
    m = result.summary_metrics
    assert -1.0 < m.cagr < 10.0
    assert 0.0 <= m.max_drawdown <= 1.0


def test_run_ping_pong_subsidy(client: TestClient) -> None:
    _login(client)
    r = client.post(
        "/api/backtests/run",
        json={
            "strategy_sleeve": "ping_pong_subsidy",
            "asset_universe": ["BTC-USD", "ETH-USD", "SOL-USD"],
            "start_date": "2023-01-01",
            "end_date": "2024-12-31",
            "starting_capital": 10000.0,
            "extra_params": {"target_tier_volume": 10000.0},
        },
    )
    assert r.status_code == 200
    result = BacktestResult.model_validate(r.json())
    assert len(result.timeseries_data) > 700
    m = result.summary_metrics
    assert -1.0 < m.cagr < 10.0
    assert 0.0 <= m.max_drawdown <= 1.0
    assert m.total_fees_paid >= 0
    # Booster summary rows (size 0) stay in the trade log and fees, but do
    # not enter the win-rate denominator.
    sells = [t for t in result.trade_log if t.side == "SELL" and t.size > 0]
    wins = sum(1 for t in sells if t.pnl > 0)
    assert m.win_rate == (round(wins / len(sells), 6) if sells else 0.0)


def test_factor_presets_endpoint(client: TestClient) -> None:
    _login(client)
    r = client.get("/api/backtest/factors/presets")
    assert r.status_code == 200
    body = r.json()
    assert "vol_compression_pct" in body["factors"]
    assert "bounds" in body["factors"]["vol_compression_pct"]
    assert body["default_horizons"] == [1, 3, 5, 10]
    assert body["assets"] == ["BTC", "ETH"]
    assert body["regimes"] == ["all", "uptrend", "mixed", "downtrend"]
    for name in ("daily", "funding", "external_factors"):
        assert name in body["data_availability"]


def test_factor_board_endpoint(client: TestClient) -> None:
    _login(client)
    r = client.post(
        "/api/backtest/factors",
        json={
            "assets": ["BTC"],
            "horizons": [1, 5],
            "regime_filter": "downtrend",
            "factors": ["vol_compression_pct"],
            "param_overrides": {"vol_compression_pct": {"window": 30}},
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["compact_report"]
    assert body["data_range"]["start"] and body["data_range"]["end"]
    assert "external_factors" in body["data_availability"]
    assert len(body["rows"]) == 2
    for row in body["rows"]:
        assert row["factor"] == "vol_compression_pct"
        assert row["asset"] == "BTC"
        assert row["h"] in (1, 5)
        assert row["verdict"] in ("PASS", "WATCH", "FAIL", "insufficient")


def test_factor_board_param_overrides_422(client: TestClient) -> None:
    _login(client)
    r = client.post(
        "/api/backtest/factors",
        json={
            "assets": ["BTC"],
            "param_overrides": {"stablecoin_supply_chg": {"window": -30}},
        },
    )
    assert r.status_code == 422


def test_factor_presets_daily_matches_board_range(client: TestClient) -> None:
    _login(client)
    presets = client.get("/api/backtest/factors/presets").json()
    board = client.post("/api/backtest/factors", json={"assets": ["BTC"]}).json()
    assert presets["data_availability"]["daily"]["end"] == board["data_range"]["end"]


def test_factor_board_requires_login(client: TestClient) -> None:
    assert client.get("/api/backtest/factors/presets").status_code == 401
    assert client.post("/api/backtest/factors", json={}).status_code == 401


def test_run_unknown_strategy_sleeve_400(client: TestClient) -> None:
    _login(client)
    r = client.post(
        "/api/backtests/run",
        json={"strategy_sleeve": "not_a_sleeve"},
    )
    assert r.status_code == 400
