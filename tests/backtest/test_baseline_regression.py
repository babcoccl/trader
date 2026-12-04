"""P5.0: Permanent Golden Baseline Regression Guard.

Locks the three deployed/shadow champions (``regime_composite`` with
``downtrend_mode="cash"``, ``vol_vrp_condor``, ``vol_vrp_regime_options``)
to exact golden numbers (``abs=1e-9``) so no future PR can introduce
silent drift. Uses only bundled git-tracked fixtures; never depends on
local uncommitted CSVs. NEVER loosen tolerances or edit golden numbers
to hide drift.
"""

import pytest

from trader.api.schemas import BacktestParams
from trader.backtest import service

START = "2018-04-01"
END = "2026-11-19"

CASES = [
    (
        "regime_composite",
        ["BTC-USD", "ETH-USD"],
        {"downtrend_mode": "cash"},
        "oos_2022_plus",
        {
            "cagr": 0.21211622848874256,
            "sharpe": 1.0893341018217495,
            "max_dd": -0.22187220766128835,
            "sortino": 1.7552244184196635,
            "trades": 257,
            "placebo_p": 0.029850746268656716,
        },
    ),
    (
        "vol_vrp_condor",
        ["BTC-USD"],
        {},
        "oos_2024_plus",
        {
            "cagr": 0.013738316028015785,
            "sharpe": 0.84856727687182,
            "max_dd": -0.019620712460451273,
            "sortino": 1.3011602266155882,
            "trades": 40,
            "placebo_p": 0.08383233532934131,
        },
    ),
    (
        "vol_vrp_regime_options",
        ["BTC-USD"],
        {},
        "oos_2024_plus",
        {
            "cagr": 0.06082045014703086,
            "sharpe": 1.0529599973500408,
            "max_dd": -0.05718692589115859,
            "sortino": 1.4753321040608014,
            "trades": 109,
            "placebo_p": 0.005988023952095809,
        },
    ),
]


@pytest.mark.parametrize(
    "sleeve,universe,params,split,expected",
    CASES,
    ids=[c[0] for c in CASES],
)
def test_champion_golden_baseline(
    sleeve: str,
    universe: list[str],
    params: dict[str, object],
    split: str,
    expected: dict[str, object],
) -> None:
    result = service.execute_backtest(
        BacktestParams(
            strategy_sleeve=sleeve,
            asset_universe=universe,
            start_date=START,
            end_date=END,
            params=params,
            include_series=False,
        )
    )
    compact = result.compact_summary
    assert compact is not None
    assert compact["data_status"] == "ok"
    stats = compact["splits"][split]
    assert stats["cagr"] == pytest.approx(expected["cagr"], abs=1e-9)
    assert stats["sharpe"] == pytest.approx(expected["sharpe"], abs=1e-9)
    assert stats["max_dd"] == pytest.approx(expected["max_dd"], abs=1e-9)
    assert stats["sortino"] == pytest.approx(expected["sortino"], abs=1e-9)
    assert stats["trades"] == expected["trades"]
    assert compact["placebo_p"] == pytest.approx(expected["placebo_p"], abs=1e-9)
