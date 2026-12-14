"""P2.11: Real EOD option-chain replay & reconciliation tests (synthetic)."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from trader.backtest import engine, options_chain, options_engine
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


def _selection_quote(
    day: pd.Timestamp,
    expiry: pd.Timestamp,
    side: str,
    strike: float,
    delta: float,
    bid: float = 1.0,
) -> dict[str, object]:
    return {
        "date": day,
        "expiry": expiry,
        "side": side,
        "strike": strike,
        "bid": bid,
        "ask": bid + 0.2,
        "delta": delta,
        "iv": 0.5,
        "spot": 100.0,
    }


def _selection_day_chain(
    day: pd.Timestamp,
    expiry: pd.Timestamp,
    *,
    put_quotes: tuple[tuple[float, float], ...] = ((95.0, 0.20), (90.0, 0.10)),
    call_quotes: tuple[tuple[float, float], ...] = ((105.0, 0.20), (110.0, 0.10)),
) -> pd.DataFrame:
    rows = [
        _selection_quote(day, expiry, "put", strike, delta)
        for strike, delta in put_quotes
    ]
    rows += [
        _selection_quote(day, expiry, "call", strike, delta)
        for strike, delta in call_quotes
    ]
    return pd.DataFrame(rows)


@pytest.mark.parametrize(
    ("structure", "leg_count"),
    [
        ("iron_condor", 4),
        ("put_credit", 2),
        ("call_credit", 2),
        ("call_debit", 2),
        ("put_debit", 2),
        ("long_strangle", 2),
    ],
)
def test_select_chain_legs_supports_every_structure(
    structure: options_engine.Structure, leg_count: int
) -> None:
    day = pd.Timestamp("2024-01-02")
    expiry = pd.Timestamp("2024-01-09")
    chain = _selection_day_chain(day, expiry)

    selected = options_chain.select_chain_legs(
        chain,
        structure=structure,
        dte_days=7,
        short_delta=0.20,
        wing_delta=0.10,
    )

    assert selected is not None
    chosen_expiry, legs = selected
    assert chosen_expiry == expiry
    assert len(legs) == leg_count


def test_select_chain_legs_expiry_fallback_and_empty_inputs() -> None:
    day = pd.Timestamp("2024-01-02")
    expiry = day + pd.Timedelta(days=10)
    chain = _selection_day_chain(day, expiry)

    selected = options_chain.select_chain_legs(
        chain,
        structure="iron_condor",
        dte_days=7,
        short_delta=0.20,
        wing_delta=0.10,
        dte_tolerance=1,
    )
    assert selected is not None
    assert selected[0] == expiry

    empty = chain.iloc[:0]
    assert (
        options_chain.select_chain_legs(
            empty,
            structure="iron_condor",
            dte_days=7,
            short_delta=0.20,
            wing_delta=0.10,
        )
        is None
    )

    same_day = _selection_day_chain(day, day)
    assert (
        options_chain.select_chain_legs(
            same_day,
            structure="iron_condor",
            dte_days=7,
            short_delta=0.20,
            wing_delta=0.10,
        )
        is None
    )

    too_near = _selection_day_chain(day, day + pd.Timedelta(days=5))
    assert (
        options_chain.select_chain_legs(
            too_near,
            structure="iron_condor",
            dte_days=7,
            short_delta=0.20,
            wing_delta=0.10,
            dte_tolerance=1,
        )
        is None
    )


def test_select_chain_legs_requires_each_quote_side() -> None:
    day = pd.Timestamp("2024-01-02")
    chain = _selection_day_chain(day, pd.Timestamp("2024-01-09"))
    missing_call_wing = chain[~((chain["side"] == "call") & (chain["delta"] == 0.10))]

    assert (
        options_chain.select_chain_legs(
            missing_call_wing,
            structure="iron_condor",
            dte_days=7,
            short_delta=0.20,
            wing_delta=0.10,
        )
        is None
    )


@pytest.mark.parametrize(
    "structure", ["put_credit", "call_credit", "call_debit", "put_debit"]
)
def test_select_chain_legs_rejects_inverted_vertical_strikes(
    structure: options_engine.Structure,
) -> None:
    day = pd.Timestamp("2024-01-02")
    chain = _selection_day_chain(
        day,
        pd.Timestamp("2024-01-09"),
        put_quotes=((90.0, 0.20), (95.0, 0.10)),
        call_quotes=((110.0, 0.20), (105.0, 0.10)),
    )

    assert (
        options_chain.select_chain_legs(
            chain,
            structure=structure,
            dte_days=7,
            short_delta=0.20,
            wing_delta=0.10,
        )
        is None
    )


def test_select_chain_legs_avoids_zero_bid_short_quote() -> None:
    day = pd.Timestamp("2024-01-02")
    expiry = pd.Timestamp("2024-01-09")
    chain = _selection_day_chain(day, expiry, put_quotes=((90.0, 0.10),))
    zero_bid = _selection_quote(day, expiry, "put", 96.0, 0.20, bid=0.0)
    positive_bid = _selection_quote(day, expiry, "put", 94.0, 0.19, bid=1.0)
    chain = pd.concat(
        [chain, pd.DataFrame([zero_bid, positive_bid])], ignore_index=True
    )

    selected = options_chain.select_chain_legs(
        chain,
        structure="put_credit",
        dte_days=7,
        short_delta=0.20,
        wing_delta=0.10,
    )

    assert selected is not None
    assert float(selected[1][0]["strike"]) == 94.0


def test_load_chain_requires_required_columns(tmp_path: Path) -> None:
    path = tmp_path / "chain.csv"
    pd.DataFrame({"date": ["2024-01-02"]}).to_csv(path, index=False)

    with pytest.raises(ValueError, match="missing required columns"):
        options_chain.load_chain(path)


def test_run_real_chain_options_rejects_empty_or_out_of_window_chain() -> None:
    empty = pd.DataFrame(columns=options_chain.REQUIRED_COLUMNS)
    signal = pd.Series(True, index=pd.date_range("2024-01-01", periods=3, freq="D"))
    with pytest.raises(ValueError, match="option chain is empty"):
        options_chain.run_real_chain_options(empty, signal)

    day = pd.Timestamp("2024-01-02")
    chain = _selection_day_chain(day, pd.Timestamp("2024-01-09"))
    with pytest.raises(ValueError, match="no chain dates in requested window"):
        options_chain.run_real_chain_options(
            chain, signal, start="2024-01-03", end="2024-01-04"
        )


def _options_meta(
    index: pd.DatetimeIndex,
    *,
    with_nav: bool = True,
    cycle_returns: pd.Series | None = None,
) -> options_engine.OptionsRunMeta:
    equity = pd.Series(1.0, index=index, dtype=float)
    result = engine.BacktestResult(
        equity=equity,
        weights=pd.DataFrame(index=index),
        turnover=pd.Series(0.0, index=index),
        exposure=pd.Series(0.0, index=index),
        nav_equity=equity if with_nav else None,
    )
    return options_engine.OptionsRunMeta(
        result=result,
        entry_mask=pd.Series(False, index=index),
        cycle_returns=(
            pd.Series(dtype=float) if cycle_returns is None else cycle_returns
        ),
        assignments=0,
    )


def test_reconcile_model_vs_chain_validates_nav_and_overlap() -> None:
    idx = pd.date_range("2024-01-01", periods=3, freq="D")
    meta = _options_meta(idx)
    no_nav = _options_meta(idx, with_nav=False)

    with pytest.raises(ValueError, match="must carry nav_equity"):
        options_chain.reconcile_model_vs_chain(no_nav, meta, {})

    other_idx = pd.date_range("2024-02-01", periods=3, freq="D")
    with pytest.raises(ValueError, match="insufficient overlapping dates"):
        options_chain.reconcile_model_vs_chain(meta, _options_meta(other_idx), {})


def test_reconcile_model_vs_chain_degenerate_cycle_corr_is_zero() -> None:
    idx = pd.date_range("2024-01-01", periods=4, freq="D")
    constant_cycles = pd.Series([0.0, 0.0], index=idx[:2])
    chain_meta = _options_meta(idx, cycle_returns=constant_cycles)
    model_meta = _options_meta(idx, cycle_returns=constant_cycles)

    rec = options_chain.reconcile_model_vs_chain(chain_meta, model_meta, {})
    assert rec["cycle_return_corr"] == 0.0

    no_shared = options_chain.reconcile_model_vs_chain(
        _options_meta(idx), _options_meta(idx), {}
    )
    assert no_shared["cycle_return_corr"] == 0.0


def test_select_chain_legs_returns_none_when_role_side_absent() -> None:
    day = pd.Timestamp("2024-01-02")
    chain = _selection_day_chain(day, pd.Timestamp("2024-01-09"))
    puts_only = chain[chain["side"] == "put"]

    assert (
        options_chain.select_chain_legs(
            puts_only,
            structure="iron_condor",
            dte_days=7,
            short_delta=0.20,
            wing_delta=0.10,
        )
        is None
    )


def test_select_chain_legs_rejects_inverted_iron_condor_wings() -> None:
    day = pd.Timestamp("2024-01-02")
    expiry = pd.Timestamp("2024-01-09")
    inverted_put = _selection_day_chain(
        day,
        expiry,
        put_quotes=((90.0, 0.20), (95.0, 0.10)),
    )
    inverted_call = _selection_day_chain(
        day,
        expiry,
        call_quotes=((110.0, 0.20), (105.0, 0.10)),
    )

    for chain in (inverted_put, inverted_call):
        assert (
            options_chain.select_chain_legs(
                chain,
                structure="iron_condor",
                dte_days=7,
                short_delta=0.20,
                wing_delta=0.10,
            )
            is None
        )


def _repeat_put_credit_chain(
    dates: pd.DatetimeIndex, expiry: pd.Timestamp
) -> pd.DataFrame:
    rows = []
    for day in dates:
        rows.extend(
            [
                _selection_quote(day, expiry, "put", 95.0, 0.20, bid=1.0),
                _selection_quote(day, expiry, "put", 90.0, 0.10, bid=0.5),
            ]
        )
    return pd.DataFrame(rows)


def test_real_chain_marks_quotes_in_cycle_and_settles_at_expiry() -> None:
    dates = pd.date_range("2024-01-01", periods=8, freq="D")
    expiry = pd.Timestamp("2024-01-08")
    chain = _repeat_put_credit_chain(dates, expiry)
    sig = pd.Series(True, index=pd.date_range("2023-12-31", periods=2, freq="D"))

    meta, diag = options_chain.run_real_chain_options(
        chain,
        sig,
        structure="put_credit",
        dte_days=7,
        take_profit_pct=0.0,
        commission_per_contract=0.0,
    )

    assert diag["cycles_opened"] == 1.0
    closing = [t for t in meta.result.trades if t["closing"]]
    assert len(closing) == 1
    assert closing[0]["date"] == expiry
    assert dates[1] in meta.result.nav_equity.index
    assert meta.result.nav_equity.notna().all()


def test_real_chain_counts_unselectable_quote_as_missing() -> None:
    day = pd.Timestamp("2024-01-02")
    expiry = pd.Timestamp("2024-01-09")
    chain = pd.DataFrame([_selection_quote(day, expiry, "put", 95.0, 0.20, bid=1.0)])
    sig = pd.Series([True, False], index=[day - pd.Timedelta(days=1), day])

    meta, diag = options_chain.run_real_chain_options(
        chain, sig, structure="put_credit", commission_per_contract=0.0
    )

    assert diag["cycles_opened"] == 0.0
    assert diag["cycles_skipped_missing_quote"] == 1.0
    assert meta.result.trades == []


def test_real_chain_debit_sizing_uses_debit_plus_commission_as_max_loss() -> None:
    day = pd.Timestamp("2024-01-02")
    expiry = pd.Timestamp("2024-01-09")
    long_call = _selection_quote(day, expiry, "call", 105.0, 0.20, bid=2.0)
    long_call["ask"] = 2.2
    short_call = _selection_quote(day, expiry, "call", 110.0, 0.10, bid=1.0)
    short_call["ask"] = 1.1
    chain = pd.DataFrame([long_call, short_call])
    sig = pd.Series([True, False], index=[day - pd.Timedelta(days=1), day])

    meta, diag = options_chain.run_real_chain_options(
        chain,
        sig,
        structure="call_debit",
        dte_days=7,
        max_loss_pct=0.02,
        commission_per_contract=0.65,
        fill_slippage_frac=0.5,
    )

    assert diag["cycles_opened"] == 1.0
    entry = meta.result.trades[0]
    debit = 2.2 - 1.0
    max_loss = debit + 2 * 0.65 / 100.0
    assert entry["size"] == pytest.approx(0.02 / max_loss)


def _chain_run_inputs() -> tuple[pd.DataFrame, pd.Series, pd.DatetimeIndex]:
    dates = pd.bdate_range("2024-01-01", periods=30)
    spot = pd.Series(100.0, index=dates)
    chain = _synthetic_chain(spot)
    daily = pd.date_range("2023-12-28", dates[-1], freq="D")
    sig = pd.Series(True, index=daily, dtype=bool)
    return chain, sig, daily


def test_real_chain_empty_structure_series_never_opens() -> None:
    chain, sig, daily = _chain_run_inputs()
    struct = pd.Series("", index=daily, dtype=object)

    meta, diag = options_chain.run_real_chain_options(
        chain, sig, structure_series=struct, commission_per_contract=0.0
    )

    assert diag["cycles_opened"] == 0.0
    assert meta.result.trades == []


def test_real_chain_unknown_structure_series_falls_back_to_scalar() -> None:
    chain, sig, daily = _chain_run_inputs()
    struct = pd.Series("unknown", index=daily, dtype=object)

    meta, diag = options_chain.run_real_chain_options(
        chain, sig, structure_series=struct, commission_per_contract=0.0
    )

    assert diag["cycles_opened"] > 0.0
    assert meta.result.trades


def test_real_chain_call_credit_uses_call_spread_width() -> None:
    chain, sig, _ = _chain_run_inputs()

    meta, diag = options_chain.run_real_chain_options(
        chain, sig, structure="call_credit", commission_per_contract=0.0
    )

    assert diag["cycles_opened"] > 0.0
    assert meta.result.trades


def test_real_chain_zero_mid_quotes_are_ineligible() -> None:
    chain, sig, _ = _chain_run_inputs()
    chain["bid"] = 0.0
    chain["ask"] = 0.0

    meta, diag = options_chain.run_real_chain_options(
        chain, sig, commission_per_contract=0.0
    )

    assert diag["cycles_opened"] == 0.0
    assert meta.result.trades == []
