"""P4.2: Regime-matched IBIT VRP options preset (vol_vrp_regime_options)."""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from trader.api.schemas import BacktestParams
from trader.backtest import options_chain, options_engine, service
from trader.backtest.costs import OptionsCostModel
from trader.backtest.options_pricing import (
    DEFAULT_SURFACE,
    OptionSide,
    bs_delta,
    bs_price,
    strike_for_delta,
    strike_iv,
)
from trader.backtest.sleeves import vol_vrp_regime_structure

EXPECTED_GATES = {
    "G1_OOS_SHARPE",
    "G2_NON_UPTREND",
    "G3_DD_LIMIT",
    "G4_ADV1_SURVIVAL",
    "G5_CADENCE",
    "G6_PLACEBO",
    "G7_DSR",
}

ZERO_COST = OptionsCostModel(
    spread_pct=0.0, min_half_spread_pct_spot=0.0, commission_pct_spot=0.0
)


def _inputs(
    n_days: int = 60,
) -> tuple[pd.Series, pd.Series, pd.DatetimeIndex]:
    dates = pd.bdate_range("2024-01-01", periods=n_days)
    rng = np.random.default_rng(11)
    rets = rng.normal(0.0, 0.008, len(dates))
    spot = pd.Series(100.0 * np.cumprod(1.0 + rets), index=dates, dtype=float)
    didx = pd.date_range(dates[0] - pd.Timedelta(days=3), dates[-1], freq="D")
    dvol = pd.Series(0.60, index=didx, dtype=float)
    return spot, dvol, dates


def _sig_true_on(didx: pd.DatetimeIndex, days: list[pd.Timestamp]) -> pd.Series:
    sig = pd.Series(False, index=didx, dtype=bool)
    for d in days:
        sig.loc[d] = True
    return sig


def test_structure_series_strict_one_day_lag() -> None:
    """Perturbing structure_series on day D never changes the day-D opening."""
    spot, dvol, dates = _inputs()
    didx = dvol.index
    x_day = dates[3]  # Thursday decision day; entry on the next weekday
    entry_day = dates[4]
    assert entry_day == x_day + pd.Timedelta(days=1)
    sig = _sig_true_on(didx, [x_day])

    cost = OptionsCostModel(spread_pct=0.06)
    base_struct = pd.Series(None, index=didx, dtype=object)
    base_struct.loc[x_day] = "put_credit"
    meta_a = options_engine.run_defined_risk_options(
        spot,
        dvol,
        sig,
        structure="put_credit",
        structure_series=base_struct,
        cost=cost,
        start=str(dates[0].date()),
        end=str(dates[-1].date()),
    )
    assert bool(meta_a.entry_mask.loc[entry_day])

    # Perturbation on the entry day itself must not change what opens that day.
    perturbed = base_struct.copy()
    perturbed.loc[entry_day] = "iron_condor"
    meta_b = options_engine.run_defined_risk_options(
        spot,
        dvol,
        sig,
        structure="put_credit",
        structure_series=perturbed,
        cost=cost,
        start=str(dates[0].date()),
        end=str(dates[-1].date()),
    )
    nav_a = meta_a.result.nav_equity
    nav_b = meta_b.result.nav_equity
    assert nav_a is not None and nav_b is not None
    pd.testing.assert_series_equal(nav_a, nav_b)
    pd.testing.assert_series_equal(meta_a.entry_mask, meta_b.entry_mask)

    # Control: perturbing the decision day DOES change the opening structure,
    # proving the equality assertions above are not vacuous.
    control = pd.Series(None, index=didx, dtype=object)
    control.loc[x_day] = "iron_condor"
    meta_c = options_engine.run_defined_risk_options(
        spot,
        dvol,
        sig,
        structure="put_credit",
        structure_series=control,
        cost=cost,
        start=str(dates[0].date()),
        end=str(dates[-1].date()),
    )
    nav_c = meta_c.result.nav_equity
    assert nav_c is not None
    assert not np.isclose(float(nav_c.loc[entry_day]), float(nav_a.loc[entry_day]))


def test_structure_series_selects_per_entry_structure_and_skips_none() -> None:
    """put_credit bars open the scalar put_credit cycle, iron_condor bars the
    scalar iron_condor cycle, and None bars skip opening entirely."""
    spot, dvol, dates = _inputs()
    didx = dvol.index
    x1, x2 = dates[3], dates[32]
    e1, e2 = dates[4], dates[33]
    sig = _sig_true_on(didx, [x1, x2])
    window = {"start": str(dates[0].date()), "end": str(dates[-1].date())}

    struct = pd.Series(None, index=didx, dtype=object)
    struct.loc[x1] = "put_credit"
    struct.loc[x2] = "iron_condor"
    mixed = options_engine.run_defined_risk_options(
        spot,
        dvol,
        sig,
        structure_series=struct,
        cost=ZERO_COST,
        **window,  # type: ignore[arg-type]
    )
    scalar_pc = options_engine.run_defined_risk_options(
        spot,
        dvol,
        sig,
        structure="put_credit",
        cost=ZERO_COST,
        **window,  # type: ignore[arg-type]
    )
    scalar_ic = options_engine.run_defined_risk_options(
        spot,
        dvol,
        sig,
        structure="iron_condor",
        cost=ZERO_COST,
        **window,  # type: ignore[arg-type]
    )

    assert bool(mixed.entry_mask.loc[e1])
    assert bool(mixed.entry_mask.loc[e2])
    assert float(mixed.cycle_returns.loc[e1]) == pytest.approx(
        float(scalar_pc.cycle_returns.loc[e1]), rel=1e-9
    )
    assert float(mixed.cycle_returns.loc[e2]) == pytest.approx(
        float(scalar_ic.cycle_returns.loc[e2]), rel=1e-9
    )
    assert float(scalar_pc.cycle_returns.loc[e1]) != pytest.approx(
        float(scalar_ic.cycle_returns.loc[e1]), rel=1e-6
    )

    # None on the decision day skips the opening even when the signal fires.
    none_struct = pd.Series(None, index=didx, dtype=object)
    none_struct.loc[x2] = "iron_condor"
    skipped = options_engine.run_defined_risk_options(
        spot,
        dvol,
        sig,
        structure_series=none_struct,
        cost=ZERO_COST,
        **window,  # type: ignore[arg-type]
    )
    assert not bool(skipped.entry_mask.loc[e1])
    assert bool(skipped.entry_mask.loc[e2])


def _two_expiry_chain(spot: pd.Series, dvol_val: float = 0.60) -> pd.DataFrame:
    """Synthetic chain with exactly two expiries (7 and 8 days out) per date."""
    rows: list[dict[str, object]] = []
    for d in spot.index:
        s = float(spot.loc[d])
        for dte in (7, 8):
            exp = d + pd.Timedelta(days=dte)
            t_years = dte / 365.0
            for side in ("put", "call"):
                opt_side: OptionSide = side
                for target_d in (0.10, 0.20):
                    k = strike_for_delta(
                        s, t_years, dvol_val, target_d, opt_side, DEFAULT_SURFACE
                    )
                    iv = strike_iv(dvol_val, s, k, dte, DEFAULT_SURFACE)
                    mid = max(bs_price(s, k, t_years, iv, opt_side), 1e-4)
                    delta = bs_delta(s, k, t_years, iv, opt_side)
                    rows.append(
                        {
                            "date": d,
                            "expiry": exp,
                            "side": opt_side,
                            "strike": round(k, 4),
                            "bid": mid * 0.97,
                            "ask": mid * 1.03,
                            "delta": delta,
                            "iv": iv,
                            "spot": s,
                        }
                    )
    df = pd.DataFrame(rows)
    return df.sort_values(["date", "expiry", "side", "strike"]).reset_index(drop=True)


def test_real_chain_structure_series_selects_legs() -> None:
    """Synthetic 2-expiry chain: structure_series picks the 2-leg put spread
    vs the 4-leg iron condor exactly as the scalar structure runs do."""
    spot, dvol, dates = _inputs(n_days=40)
    chain = _two_expiry_chain(spot)
    didx = dvol.index
    x1, x2 = dates[3], dates[22]
    e1, e2 = dates[4], dates[23]
    sig = _sig_true_on(didx, [x1, x2])

    struct = pd.Series(None, index=didx, dtype=object)
    struct.loc[x1] = "put_credit"
    struct.loc[x2] = "iron_condor"
    mixed, _ = options_chain.run_real_chain_options(
        chain,
        sig,
        structure="put_credit",
        structure_series=struct,
        commission_per_contract=0.0,
    )
    scalar_pc, _ = options_chain.run_real_chain_options(
        chain, sig, structure="put_credit", commission_per_contract=0.0
    )
    scalar_ic, _ = options_chain.run_real_chain_options(
        chain, sig, structure="iron_condor", commission_per_contract=0.0
    )

    assert bool(mixed.entry_mask.loc[e1])
    assert bool(mixed.entry_mask.loc[e2])
    pc_ret = scalar_pc.cycle_returns
    ic_ret = scalar_ic.cycle_returns
    assert float(mixed.cycle_returns.loc[e1]) == pytest.approx(
        float(pc_ret.loc[e1]), rel=1e-9
    )
    assert float(mixed.cycle_returns.loc[e2]) == pytest.approx(
        float(ic_ret.loc[e2]), rel=1e-9
    )
    # The iron condor collects call-side premium the put spread never touches.
    assert float(pc_ret.loc[e1]) != pytest.approx(float(ic_ret.loc[e1]), rel=1e-6)


def test_vol_vrp_regime_structure_mapping() -> None:
    """Helper maps uptrend/mixed/downtrend to the configured structures."""
    idx = pd.date_range("2021-01-01", periods=400, freq="D")
    closes = pd.DataFrame({"BTC-USD": np.linspace(100.0, 200.0, len(idx))}, index=idx)
    out = vol_vrp_regime_structure(closes)
    assert out.index.equals(closes.index)
    values = set(out.dropna().unique())
    assert values <= {"put_credit", "iron_condor"}
    custom = vol_vrp_regime_structure(
        closes, uptrend_structure="iron_condor", mixed_structure="put_credit"
    )
    assert set(custom.dropna().unique()) <= {"put_credit", "iron_condor"}


@pytest.fixture(scope="module")
def regime_vrp_result() -> SimpleNamespace:
    return service.execute_backtest(
        BacktestParams(
            strategy_sleeve="vol_vrp_regime_options",
            asset_universe=["BTC-USD"],
            start_date="2021-04-01",
            end_date="2026-11-28",
            params={},
            combine_core=True,
            include_series=False,
        )
    )


def test_regime_vrp_end_to_end_gates(regime_vrp_result: SimpleNamespace) -> None:
    compact = regime_vrp_result.compact_summary
    assert compact is not None
    assert compact["data_status"] == "ok"
    gates = compact["gates"]
    assert set(gates) == EXPECTED_GATES
    assert gates["G1_OOS_SHARPE"] == "PASS"
    assert gates["G3_DD_LIMIT"] == "PASS"
    assert gates["G4_ADV1_SURVIVAL"] == "PASS"
    assert gates["G6_PLACEBO"] == "PASS"
    assert compact["monte_carlo"]["mc_ruin_prob"] < 0.10


def test_regime_vrp_placebo_and_core_blend(regime_vrp_result: SimpleNamespace) -> None:
    compact = regime_vrp_result.compact_summary
    assert compact is not None
    metrics = compact["options_metrics"]
    assert metrics["p_gate"] <= 0.05
    blend = compact["combined_core"]
    assert blend["oos_corr"] < 0.30
    assert blend["calmar_delta"] > 0.0
