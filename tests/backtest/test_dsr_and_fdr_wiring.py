"""P4.0b: DSR / Monte Carlo / concentration wiring into service, factors, CLI."""

import math
import sys

import pytest

from trader.api.schemas import BacktestParams, FactorScoreRow
from trader.backtest import factors, service


def _params(**kw) -> BacktestParams:
    kw.setdefault("asset_universe", ["BTC-USD", "ETH-USD"])
    kw.setdefault("start_date", "2021-01-01")
    kw.setdefault("end_date", "2024-12-31")
    kw.setdefault("strategy_sleeve", "regime_composite")
    kw.setdefault("include_series", False)
    return BacktestParams(**kw)


def test_splits_and_compact_populated() -> None:
    result = service.execute_backtest(_params())
    oos = result.compact_summary["splits"]["oos_2022_plus"]
    for key in (
        "sortino",
        "cvar_99",
        "skewness",
        "excess_kurtosis",
        "top5_pnl_share",
    ):
        assert key in oos
        assert math.isfinite(oos[key])
    compact = result.compact_summary
    assert "dsr" in compact
    assert math.isfinite(compact["dsr"]["dsr"])
    assert "monte_carlo" in compact
    assert "mc_sufficient" in compact["monte_carlo"]
    assert "overfit_warnings" in compact
    assert isinstance(compact["overfit_warnings"], list)
    assert compact["gates"]["G7_DSR"] in ("PASS", "FAIL", "INFO")


def test_n_trials_gate_and_deflation() -> None:
    res_info = service.execute_backtest(_params(n_trials=1))
    assert res_info.compact_summary["gates"]["G7_DSR"] == "INFO"

    res_5 = service.execute_backtest(_params(n_trials=5))
    res_500 = service.execute_backtest(_params(n_trials=500))
    dsr_5 = res_5.compact_summary["dsr"]["dsr"]
    dsr_500 = res_500.compact_summary["dsr"]["dsr"]
    assert dsr_500 < dsr_5


def test_compact_report_lines() -> None:
    result = service.execute_backtest(_params())
    report = result.compact_report
    assert "forensics:" in report
    assert "monte_carlo:" in report


def test_factor_board_oos_p_and_q() -> None:
    rows = factors.run_board(assets=("BTC",), horizons=(5,))
    assert rows, "expected at least one scored row"
    for r in rows:
        assert "oos_p" in r
        assert "oos_q" in r
        FactorScoreRow(**r)
        if r["oos_q"] is not None and float(r["oos_q"]) > 0.10:
            assert r["verdict"] != "PASS"
    assert any(r["oos_p"] is not None for r in rows)
    assert any(r["oos_q"] is not None for r in rows)


def test_cli_n_trials_parses(monkeypatch: pytest.MonkeyPatch) -> None:
    from trader.backtest import __main__ as cli

    captured: dict[str, int] = {}
    real_execute = service.execute_backtest

    def spy(params: BacktestParams, **kw):  # type: ignore[no-untyped-def]
        captured["n_trials"] = params.n_trials
        return real_execute(params, **kw)

    monkeypatch.setattr(service, "execute_backtest", spy)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "trader.backtest",
            "--strategy",
            "regime_composite",
            "--start",
            "2021-01-01",
            "--end",
            "2024-12-31",
            "--n-trials",
            "100",
        ],
    )
    cli.main()
    assert captured["n_trials"] == 100
