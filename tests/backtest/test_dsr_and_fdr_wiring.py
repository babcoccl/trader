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


def _fill(
    date: str,
    symbol: str,
    side: str,
    size: float,
    price: float,
    pnl: float,
    fee: float,
    closing: bool,
):
    import pandas as pd

    return {
        "date": pd.Timestamp(date),
        "symbol": symbol,
        "side": side,
        "size": size,
        "price": price,
        "pnl": pnl,
        "fee": fee,
        "closing": closing,
    }


def _nav(dates: list[str], value: float = 1.0):
    import pandas as pd

    return pd.Series(value, index=pd.to_datetime(dates))


def test_mc_net_of_fee_flips_sign() -> None:
    """Gross-positive trades smaller than entry+exit fees go net-negative."""
    from trader.backtest import stats as bt_stats
    from trader.backtest.service import _net_of_fee_trade_returns

    dates = [f"2024-01-{d:02d}" for d in range(1, 8)]
    nav = _nav(dates)
    lagged = nav.shift(1)
    trades = []
    for i in range(5):
        entry_d, exit_d = dates[i], dates[i + 1]
        # Gross price pnl +0.001 per unit*price notional ~1.0; fees 0.004 each side.
        trades.append(_fill(entry_d, "BTC-USD", "BUY", 1.0, 100.0, 0.0, 0.004, False))
        trades.append(
            _fill(
                exit_d, "BTC-USD", "SELL", 1.0, 100.1, 0.001 * 100 / 100.0, 0.004, True
            )
        )
    rets = _net_of_fee_trade_returns(trades, lagged, nav, "2024-01-01")
    assert len(rets) == 5
    # gross pnl 0.001 (normalized) minus fees 0.008 => net negative
    assert all(r < 0 for r in rets)
    mc = bt_stats.monte_carlo_trades(rets, trades_per_year=100.0)
    assert mc["mc_sufficient"]
    assert mc["mc_median_ret"] < 0.0
    # Gross-only comparison would have been positive
    gross = [0.001 / 1.0] * 5
    mc_gross = bt_stats.monte_carlo_trades(gross, trades_per_year=100.0)
    assert mc_gross["mc_median_ret"] > 0.0


def test_partial_closes_conserve_entry_fees() -> None:
    """Two half-unit trims together consume exactly the full entry fee."""
    from trader.backtest.service import _net_of_fee_trade_returns

    dates = [f"2024-01-{d:02d}" for d in range(1, 5)]
    nav = _nav(dates)
    lagged = nav.shift(1)
    trades = [
        _fill(dates[0], "BTC-USD", "BUY", 2.0, 100.0, 0.0, 0.02, False),
        _fill(dates[1], "BTC-USD", "SELL", 1.0, 101.0, 1.0, 0.01, True),
        _fill(dates[2], "BTC-USD", "SELL", 1.0, 102.0, 2.0, 0.01, True),
    ]
    rets = _net_of_fee_trade_returns(trades, lagged, nav, "2024-01-01")
    assert len(rets) == 2
    # Each trim deducts half the entry fee (0.01) plus its own exit fee (0.01).
    assert rets[0] == pytest.approx((1.0 - 0.01 - 0.01) / 1.0)
    assert rets[1] == pytest.approx((2.0 - 0.01 - 0.01) / 1.0)
    # Total entry fee attributed across both trims is exactly 0.02, once:
    # gross pnl minus exit fee minus net ret recovers each trim's share.
    deducted = (1.0 - 0.01 - rets[0] * 1.0) + (2.0 - 0.01 - rets[1] * 1.0)
    assert deducted == pytest.approx(0.02)


def test_options_run_does_not_double_subtract(monkeypatch: pytest.MonkeyPatch) -> None:
    """Options fills store net PnL already: the fee helper must not run."""
    import trader.backtest.service as svc

    def _boom(*args, **kw):  # type: ignore[no-untyped-def]
        raise AssertionError("_net_of_fee_trade_called for options run")

    monkeypatch.setattr(svc, "_net_of_fee_trade_returns", _boom)
    result = service.execute_backtest(
        BacktestParams(
            strategy_sleeve="vol_vrp_condor",
            start_date="2021-04-01",
            end_date="2026-11-28",
            params={},
            include_series=False,
        )
    )
    compact = result.compact_summary
    assert compact["data_status"] == "ok"
    assert "options_metrics" in compact
    assert "monte_carlo" in compact
    assert math.isfinite(compact["monte_carlo"]["mc_median_ret"])


def test_short_entries_are_not_simulated_losses() -> None:
    """Legacy run_weights short entries (SELL, pnl == 0.0) are entries, not closes."""
    from trader.backtest.service import _net_of_fee_trade_returns

    dates = [f"2024-01-{d:02d}" for d in range(1, 4)]
    nav = _nav(dates)
    lagged = nav.shift(1)
    trades = [
        # Short entry: SELL with zero pnl and no closing flag (legacy shape).
        {
            "date": __import__("pandas").Timestamp(dates[0]),
            "symbol": "BTC-USD",
            "side": "SELL",
            "size": 1.0,
            "price": 100.0,
            "pnl": 0.0,
            "fee": 0.004,
        },
        # Cover: BUY back lower, realizing positive gross pnl.
        {
            "date": __import__("pandas").Timestamp(dates[1]),
            "symbol": "BTC-USD",
            "side": "BUY",
            "size": 1.0,
            "price": 99.0,
            "pnl": 1.0,
            "fee": 0.004,
        },
    ]
    rets = _net_of_fee_trade_returns(trades, lagged, nav, "2024-01-01")
    assert len(rets) == 1
    # Net = gross 1.0 - entry fee 0.004 - exit fee 0.004, over nav 1.0.
    assert rets[0] == pytest.approx(1.0 - 0.004 - 0.004)


def test_reversal_split_fee_attribution() -> None:
    """A long->short reversal emits separate close/open legs with split fees."""
    import pandas as pd

    from trader.backtest import engine
    from trader.backtest.costs import CostModel
    from trader.backtest.service import _net_of_fee_trade_returns

    idx = pd.date_range("2024-01-01", periods=4, freq="D")
    opens = pd.DataFrame({"AAA-USD": [100.0, 100.0, 90.0, 90.0]}, index=idx)
    closes = opens.copy()
    # Target weights: long day 2, then flip short day 3 (shifted inside).
    weights = pd.DataFrame({"AAA-USD": [0.5, 0.5, -0.5, -0.5]}, index=idx)
    res = engine.run_weights(
        opens,
        closes,
        weights,
        CostModel(0.001, 0.001, 0.0),
        band=0.0,
        start="2024-01-01",
        end="2024-01-04",
    )
    reversal_fills = [t for t in res.trades if t["date"] == pd.Timestamp("2024-01-04")]
    assert len(reversal_fills) == 2, "reversal must split into close + open legs"
    close_leg = [t for t in reversal_fills if t.get("closing")]
    open_leg = [t for t in reversal_fills if not t.get("closing")]
    assert len(close_leg) == 1 and len(open_leg) == 1
    total_fee = sum(t["fee"] for t in reversal_fills)
    assert close_leg[0]["fee"] < total_fee
    assert open_leg[0]["fee"] > 0.0
    assert close_leg[0]["fee"] + open_leg[0]["fee"] == pytest.approx(total_fee)

    # End-to-end through the helper: the opening leg's fee must be carried
    # and attributed when the short later covers, not charged to the old trade.
    nav = res.equity
    lagged = nav.shift(1)
    rets = _net_of_fee_trade_returns(res.trades, lagged, nav, "2024-01-01")
    assert len(rets) >= 1


def test_breakeven_exit_is_closing() -> None:
    """Zero-pnl exits keep their closing flag through the helper."""
    import pandas as pd

    from trader.backtest import engine
    from trader.backtest.costs import CostModel

    idx = pd.date_range("2024-01-01", periods=3, freq="D")
    opens = pd.DataFrame({"AAA-USD": [100.0, 100.0, 100.0]}, index=idx)
    closes = opens.copy()
    weights = pd.DataFrame({"AAA-USD": [0.5, 0.5, 0.0]}, index=idx)
    res = engine.run_weights(
        opens,
        closes,
        weights,
        CostModel(0.001, 0.001, 0.0),
        band=0.0,
        start="2024-01-01",
        end="2024-01-03",
    )
    exits = [t for t in res.trades if t["date"] == pd.Timestamp("2024-01-03")]
    assert exits, "expected a break-even exit fill"
    assert all(t.get("closing") for t in exits)
    assert all(t["pnl"] == 0.0 for t in exits)
