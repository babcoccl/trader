"""P2.10a: Long-debit option structures in options_engine."""

import pandas as pd
import pytest

from trader.backtest import options_engine
from trader.backtest.costs import OptionsCostModel


def _daily_and_us(
    spot_vals: list[float], dvol_val: float = 0.60
) -> tuple[pd.Series, pd.Series, pd.Series]:
    idx = pd.bdate_range("2024-01-01", periods=len(spot_vals))
    spot = pd.Series(spot_vals, index=idx, dtype=float)
    didx = pd.date_range("2023-12-28", idx[-1], freq="D")
    dvol = pd.Series(dvol_val, index=didx, dtype=float)
    sig = pd.Series(False, index=didx)
    sig.loc[idx[1] - pd.Timedelta(days=1)] = True
    return spot, dvol, sig


def test_long_strangle_flat_expires_worthless_bounded_loss() -> None:
    """Flat spot expires worthless; loss bounded by max_loss_pct and 0 assignments."""
    spot, dvol, sig = _daily_and_us([100.0] * 12)
    meta = options_engine.run_defined_risk_options(
        spot,
        dvol,
        sig,
        structure="long_strangle",
        dte_days=7,
        short_delta=0.25,
        max_loss_pct=0.02,
        take_profit_pct=0.0,
        start="2024-01-01",
        end="2024-01-20",
    )
    assert meta.assignments == 0
    assert len(meta.cycle_returns) == 1
    ret = float(meta.cycle_returns.iloc[0])
    assert ret < 0.0
    assert ret >= -0.02 - 1e-6


def test_long_strangle_jump_profits_and_hits_early_tp() -> None:
    """+30% jump produces >2x max_loss_pct profit and triggers early TP."""
    vals = [100.0, 100.0, 100.0, 130.0] + [130.0] * 8
    spot, dvol, sig = _daily_and_us(vals)
    meta = options_engine.run_defined_risk_options(
        spot,
        dvol,
        sig,
        structure="long_strangle",
        dte_days=14,
        short_delta=0.25,
        max_loss_pct=0.02,
        take_profit_pct=1.0,
        start="2024-01-01",
        end="2024-01-20",
    )
    assert len(meta.cycle_returns) == 1
    ret = float(meta.cycle_returns.iloc[0])
    assert ret > 0.04
    exits = [t for t in meta.result.trades if t["side"] == "SELL"]
    assert len(exits) == 1
    assert exits[0]["date"] < spot.index[7]


def test_call_debit_caps_rally_payout_and_crash_loss() -> None:
    """+25% rally caps payout at spread width; -30% crash caps loss at max_loss_pct."""
    rally_vals = [100.0, 100.0, 100.0] + [125.0] * 9
    spot_r, dvol_r, sig_r = _daily_and_us(rally_vals)
    meta_r = options_engine.run_defined_risk_options(
        spot_r,
        dvol_r,
        sig_r,
        structure="call_debit",
        dte_days=7,
        short_delta=0.35,
        wing_delta=0.15,
        max_loss_pct=0.02,
        take_profit_pct=0.0,
        cost=OptionsCostModel(
            spread_pct=0.0, min_half_spread_pct_spot=0.0, commission_pct_spot=0.0
        ),
        start="2024-01-01",
        end="2024-01-20",
    )
    assert float(meta_r.cycle_returns.iloc[0]) > 0.0

    # Deep ITM short call cap keeps payout <= (K_short - K_long) * units
    # (no unbounded call payout).
    rally_huge = [100.0, 100.0, 100.0] + [250.0] * 9
    spot_h, dvol_h, sig_h = _daily_and_us(rally_huge)
    meta_h = options_engine.run_defined_risk_options(
        spot_h,
        dvol_h,
        sig_h,
        structure="call_debit",
        dte_days=7,
        short_delta=0.35,
        wing_delta=0.15,
        max_loss_pct=0.02,
        take_profit_pct=0.0,
        cost=OptionsCostModel(
            spread_pct=0.0, min_half_spread_pct_spot=0.0, commission_pct_spot=0.0
        ),
        start="2024-01-01",
        end="2024-01-20",
    )
    assert float(meta_h.cycle_returns.iloc[0]) == pytest.approx(
        float(meta_r.cycle_returns.iloc[0]), rel=5e-3
    )

    crash_vals = [100.0, 100.0, 100.0] + [70.0] * 9
    spot_c, dvol_c, sig_c = _daily_and_us(crash_vals)
    meta_c = options_engine.run_defined_risk_options(
        spot_c,
        dvol_c,
        sig_c,
        structure="call_debit",
        dte_days=7,
        short_delta=0.35,
        wing_delta=0.15,
        max_loss_pct=0.02,
        take_profit_pct=0.0,
        start="2024-01-01",
        end="2024-01-20",
    )
    assert float(meta_c.cycle_returns.iloc[0]) >= -0.02 - 1e-6


def test_put_debit_profits_on_drop_and_caps_loss_on_rally() -> None:
    """put_debit profits on -25% drop and caps loss at max_loss_pct on +30% rally."""
    drop_vals = [100.0, 100.0, 100.0] + [75.0] * 9
    spot_d, dvol_d, sig_d = _daily_and_us(drop_vals)
    meta_d = options_engine.run_defined_risk_options(
        spot_d,
        dvol_d,
        sig_d,
        structure="put_debit",
        dte_days=7,
        short_delta=0.35,
        wing_delta=0.15,
        max_loss_pct=0.02,
        take_profit_pct=0.0,
        start="2024-01-01",
        end="2024-01-20",
    )
    assert float(meta_d.cycle_returns.iloc[0]) > 0.0

    rally_vals = [100.0, 100.0, 100.0] + [130.0] * 9
    spot_r, dvol_r, sig_r = _daily_and_us(rally_vals)
    meta_r = options_engine.run_defined_risk_options(
        spot_r,
        dvol_r,
        sig_r,
        structure="put_debit",
        dte_days=7,
        short_delta=0.35,
        wing_delta=0.15,
        max_loss_pct=0.02,
        take_profit_pct=0.0,
        start="2024-01-01",
        end="2024-01-20",
    )
    assert float(meta_r.cycle_returns.iloc[0]) >= -0.02 - 1e-6


def test_long_strangle_strict_causality() -> None:
    """Mutating spot_us/dvol after t leaves nav_equity[:t] and trades<=t equal."""
    spot, dvol, sig = _daily_and_us([100.0, 101.0, 102.0, 104.0, 103.0] * 4)
    sig[:] = True
    meta_a = options_engine.run_defined_risk_options(
        spot,
        dvol,
        sig,
        structure="long_strangle",
        dte_days=7,
        short_delta=0.25,
        start="2024-01-01",
        end="2024-01-30",
    )
    cut = spot.index[8]
    spot_mut = spot.copy()
    dvol_mut = dvol.copy()
    spot_mut.loc[spot_mut.index > cut] *= 1.8
    dvol_mut.loc[dvol_mut.index > cut] = 1.5
    meta_b = options_engine.run_defined_risk_options(
        spot_mut,
        dvol_mut,
        sig,
        structure="long_strangle",
        dte_days=7,
        short_delta=0.25,
        start="2024-01-01",
        end="2024-01-30",
    )
    pd.testing.assert_series_equal(
        meta_a.result.nav_equity.loc[:cut],
        meta_b.result.nav_equity.loc[:cut],
    )
    assert [t for t in meta_a.result.trades if t["date"] <= cut] == [
        t for t in meta_b.result.trades if t["date"] <= cut
    ]


def test_debit_vertical_invalid_deltas_raises() -> None:
    spot, dvol, sig = _daily_and_us([100.0] * 12)
    with pytest.raises(ValueError, match="short_delta > wing_delta"):
        options_engine.run_defined_risk_options(
            spot,
            dvol,
            sig,
            structure="call_debit",
            short_delta=0.15,
            wing_delta=0.35,
            start="2024-01-01",
            end="2024-01-20",
        )
