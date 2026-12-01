"""P2.11: Real EOD option-chain replay & reconciliation tests (synthetic)."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from trader.backtest import options_chain, options_engine
from trader.backtest.costs import OptionsCostModel
from trader.backtest.options_pricing import (
    DEFAULT_SURFACE,
    OptionSide,
    bs_delta,
    bs_price,
    strike_for_delta,
    strike_iv,
)


def _synthetic_chain(
    spot_series: pd.Series,
    dvol_val: float = 0.60,
    half_spread: float = 0.06,
    *,
    crash_day: pd.Timestamp | None = None,
) -> pd.DataFrame:
    """Build a realistic 40-day EOD option chain using bs_price + skew."""
    dates = spot_series.index
    # Weekday expiries matching 7-day rolls from any entry weekday.
    expiries = list(pd.bdate_range(dates[0], dates[-1] + pd.Timedelta(days=14)))
    rows: list[dict[str, object]] = []
    for d in dates:
        s = float(spot_series.loc[d])
        for exp in expiries:
            dte = (exp - d).days
            if dte < 1 or dte > 10:
                continue
            t_years = dte / 365.0
            for side in ("put", "call"):
                opt_side: OptionSide = side
                for target_d in (0.10, 0.20, 0.35):
                    k = strike_for_delta(
                        s, t_years, dvol_val, target_d, opt_side, DEFAULT_SURFACE
                    )
                    iv = strike_iv(dvol_val, s, k, dte, DEFAULT_SURFACE)
                    mid = max(bs_price(s, k, t_years, iv, opt_side), 1e-4)
                    delta = bs_delta(s, k, t_years, iv, opt_side)
                    bid = mid * (1.0 - half_spread)
                    ask = mid * (1.0 + half_spread)
                    rows.append(
                        {
                            "date": d.date().isoformat(),
                            "expiry": exp.date().isoformat(),
                            "side": opt_side,
                            "strike": round(k, 4),
                            "bid": bid,
                            "ask": ask,
                            "delta": delta,
                            "iv": iv,
                            "spot": s,
                        }
                    )
    df = pd.DataFrame(rows)
    if crash_day is not None:
        # Leave chain intact; spot_series itself carries the crash.
        pass
    df["date"] = pd.to_datetime(df["date"])
    df["expiry"] = pd.to_datetime(df["expiry"])
    return df.sort_values(["date", "expiry", "side", "strike"]).reset_index(drop=True)


def test_reconcile_synthetic_chain_vs_model_high_corr_and_spread() -> None:
    """40-day synthetic chain with 6% half-spread reconciles tightly with model."""
    dates = pd.bdate_range("2024-01-01", periods=40)
    rng = np.random.default_rng(7)
    rets = rng.normal(0.0, 0.008, len(dates))
    spot = pd.Series(100.0 * np.cumprod(1.0 + rets), index=dates, dtype=float)
    chain = _synthetic_chain(spot, dvol_val=0.60, half_spread=0.06)

    didx = pd.date_range("2023-12-28", dates[-1], freq="D")
    dvol = pd.Series(0.60, index=didx, dtype=float)
    sig = pd.Series(True, index=didx, dtype=bool)

    chain_meta, diag = options_chain.run_real_chain_options(
        chain,
        sig,
        symbol="IBIT",
        structure="iron_condor",
        dte_days=7,
        short_delta=0.20,
        wing_delta=0.10,
        max_loss_pct=0.02,
        take_profit_pct=0.50,
        fill_slippage_frac=0.50,
        commission_per_contract=0.0,
    )
    model_meta = options_engine.run_defined_risk_options(
        spot,
        dvol,
        sig,
        symbol="IBIT",
        structure="iron_condor",
        dte_days=7,
        short_delta=0.20,
        wing_delta=0.10,
        max_loss_pct=0.02,
        take_profit_pct=0.50,
        cost=OptionsCostModel(
            spread_pct=0.06, min_half_spread_pct_spot=0.0, commission_pct_spot=0.0
        ),
        start="2024-01-01",
        end=str(dates[-1].date()),
    )
    rec = options_chain.reconcile_model_vs_chain(chain_meta, model_meta, diag)
    assert diag["cycles_opened"] >= 4
    assert rec["median_effective_half_spread_pct_mid"] == pytest.approx(0.06, abs=0.005)
    assert rec["cycle_return_corr"] > 0.95


def test_spread_slippage_strictly_lowers_final_nav() -> None:
    dates = pd.bdate_range("2024-01-01", periods=25)
    spot = pd.Series(100.0, index=dates, dtype=float)
    chain = _synthetic_chain(spot, dvol_val=0.60, half_spread=0.08)
    sig = pd.Series(True, index=pd.date_range("2023-12-28", dates[-1], freq="D"))

    meta_mid, _ = options_chain.run_real_chain_options(
        chain, sig, fill_slippage_frac=0.0, commission_per_contract=0.0
    )
    meta_cross, _ = options_chain.run_real_chain_options(
        chain, sig, fill_slippage_frac=0.50, commission_per_contract=0.0
    )
    assert float(meta_cross.result.nav_equity.iloc[-1]) < float(
        meta_mid.result.nav_equity.iloc[-1]
    )


def test_load_chain_drops_crossed_and_missing_quotes(tmp_path: Path) -> None:
    dates = pd.bdate_range("2024-01-01", periods=10)
    spot = pd.Series(100.0, index=dates, dtype=float)
    chain = _synthetic_chain(spot)
    # Inject crossed market (ask < bid) and zero ask on day 0.
    bad = chain.iloc[:2].copy()
    bad.loc[bad.index[0], "bid"] = 5.0
    bad.loc[bad.index[0], "ask"] = 4.0
    bad.loc[bad.index[1], "ask"] = 0.0
    csv_path = tmp_path / "dirty_chain.csv"
    pd.concat([chain, bad], ignore_index=True).to_csv(csv_path, index=False)

    cleaned = options_chain.load_chain(csv_path)
    assert (cleaned["ask"] >= cleaned["bid"]).all()
    assert (cleaned["ask"] > 0.0).all()

    # Empty day quotes / missing expiry safely skip without crashing.
    sparse = cleaned[cleaned["date"] != dates[1]].copy()
    sig = pd.Series(True, index=pd.date_range("2023-12-28", dates[-1], freq="D"))
    meta, diag = options_chain.run_real_chain_options(sparse, sig)
    assert len(meta.result.nav_equity) == len(sparse["date"].unique())
    assert diag["cycles_opened"] >= 0


def test_defined_risk_bound_on_40pct_crash() -> None:
    dates = pd.bdate_range("2024-01-01", periods=15)
    vals = [100.0, 100.0, 100.0] + [60.0] * 12
    spot = pd.Series(vals, index=dates, dtype=float)
    chain = _synthetic_chain(spot, dvol_val=0.60, half_spread=0.06)
    sig = pd.Series(False, index=pd.date_range("2023-12-28", dates[-1], freq="D"))
    sig.loc[dates[1] - pd.Timedelta(days=1)] = True

    meta, _ = options_chain.run_real_chain_options(
        chain,
        sig,
        max_loss_pct=0.02,
        take_profit_pct=0.0,
        commission_per_contract=0.0,
    )
    assert len(meta.cycle_returns) == 1
    assert float(meta.cycle_returns.iloc[0]) >= -0.02 - 1e-6


def test_real_chain_strict_causality() -> None:
    dates = pd.bdate_range("2024-01-01", periods=25)
    spot = pd.Series(100.0 + np.arange(len(dates)) * 0.2, index=dates, dtype=float)
    chain = _synthetic_chain(spot)
    sig = pd.Series(True, index=pd.date_range("2023-12-28", dates[-1], freq="D"))

    meta_a, _ = options_chain.run_real_chain_options(chain, sig)
    cut = dates[10]
    chain_mut = chain.copy()
    chain_mut.loc[chain_mut["date"] > cut, ["bid", "ask"]] *= 3.0
    sig_mut = sig.copy()
    sig_mut.loc[sig_mut.index > cut] = False

    meta_b, _ = options_chain.run_real_chain_options(chain_mut, sig_mut)
    pd.testing.assert_series_equal(
        meta_a.result.nav_equity.loc[:cut],
        meta_b.result.nav_equity.loc[:cut],
    )
