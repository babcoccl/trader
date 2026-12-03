"""P2.10b: Family B long-convexity presets and core-blend collateral fix."""

import pandas as pd
import pytest

from trader.api.schemas import BacktestParams
from trader.backtest import engine, service
from trader.backtest.sleeves import (
    vol_cheap_strangle_signal,
    vol_funding_call_debit_signal,
)

EXPECTED_GATES = {
    "G1_OOS_SHARPE",
    "G2_NON_UPTREND",
    "G3_DD_LIMIT",
    "G4_ADV1_SURVIVAL",
    "G5_CADENCE",
    "G6_PLACEBO",
    "G7_DSR",
}


def test_family_b_signals_are_strictly_causal() -> None:
    _, closes = engine.load_fixture(str(service.FIXTURE))
    funding = service.load_funding()
    vol = service.load_vol_index()
    assert funding is not None and vol is not None

    cutoff = pd.Timestamp("2024-06-28")
    sig_f = vol_funding_call_debit_signal(closes, funding, symbol="ETH-USD")
    closes_mut = closes.copy()
    funding_mut = funding.copy()
    closes_mut.loc[closes_mut.index > cutoff] *= 2.0
    funding_mut.loc[funding_mut.index > cutoff] = -0.01
    sig_f_mut = vol_funding_call_debit_signal(closes_mut, funding_mut, symbol="ETH-USD")
    pd.testing.assert_series_equal(sig_f.loc[:cutoff], sig_f_mut.loc[:cutoff])

    sig_s = vol_cheap_strangle_signal(closes, vol, symbol="BTC-USD")
    vol_mut = vol.copy()
    vol_mut.loc[vol_mut.index > cutoff, "BTC-USD_dvol_close"] = 0.20
    sig_s_mut = vol_cheap_strangle_signal(closes_mut, vol_mut, symbol="BTC-USD")
    pd.testing.assert_series_equal(sig_s.loc[:cutoff], sig_s_mut.loc[:cutoff])


@pytest.mark.parametrize(
    ("sleeve", "universe"),
    [
        ("vol_funding_call_debit", ["ETH-USD"]),
        ("vol_cheap_strangle", ["BTC-USD"]),
    ],
)
def test_family_b_presets_execute_end_to_end(sleeve: str, universe: list[str]) -> None:
    res = service.execute_backtest(
        BacktestParams(
            strategy_sleeve=sleeve,
            asset_universe=universe,
            start_date="2021-04-01",
            end_date="2026-11-28",
            combine_core=True,
            include_series=False,
        )
    )
    c = res.compact_summary
    assert c is not None
    assert c["data_status"] == "ok"
    assert set(c["gates"]) == EXPECTED_GATES
    assert "options_metrics" in c
    assert "combined_core" in c


def test_collateral_apy_affects_combined_core_not_ex_yield_splits() -> None:
    base = service.execute_backtest(
        BacktestParams(
            strategy_sleeve="vol_cheap_strangle",
            asset_universe=["BTC-USD"],
            start_date="2021-04-01",
            end_date="2026-11-28",
            params={"collateral_apy": 0.0},
            combine_core=True,
            include_series=False,
        )
    )
    with_yield = service.execute_backtest(
        BacktestParams(
            strategy_sleeve="vol_cheap_strangle",
            asset_universe=["BTC-USD"],
            start_date="2021-04-01",
            end_date="2026-11-28",
            params={"collateral_apy": 0.04},
            combine_core=True,
            include_series=False,
        )
    )
    assert base.compact_summary is not None and with_yield.compact_summary is not None
    assert with_yield.compact_summary["splits"]["oos_2024_plus"][
        "cagr"
    ] == pytest.approx(base.compact_summary["splits"]["oos_2024_plus"]["cagr"])
    assert (
        with_yield.compact_summary["combined_core"]["oos_cagr"]
        > base.compact_summary["combined_core"]["oos_cagr"]
    )
