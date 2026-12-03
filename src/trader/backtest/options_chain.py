"""Vendor-agnostic EOD option-chain replay & reconciliation validator.

Replays defined-risk option structures directly on historical EOD bid/ask
chains (e.g. ``IBIT`` / ``ETHA``) and reconciles realised performance and
effective half-spreads against ``options_engine.run_defined_risk_options``.
"""

import math
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import numpy as np
import pandas as pd

from trader.backtest import engine
from trader.backtest.options_engine import (
    _STRUCTURE_VALUES,
    OptionsRunMeta,
    Structure,
    is_debit_structure,
)
from trader.backtest.options_pricing import OptionSide, bs_delta, bs_price

REQUIRED_COLUMNS: tuple[str, ...] = (
    "date",
    "expiry",
    "side",
    "strike",
    "bid",
    "ask",
    "delta",
    "iv",
    "spot",
)


@dataclass
class _ChainLeg:
    side: OptionSide
    is_short: bool
    strike: float
    iv_entry: float


@dataclass
class _ChainPosition:
    entry_date: pd.Timestamp
    expiry: pd.Timestamp
    legs: list[_ChainLeg]
    units: float
    width: float
    credit_per_unit: float
    entry_fee: float
    entry_equity: float
    close_debit_per_unit: float = 0.0


def load_chain(path: Path) -> pd.DataFrame:
    """Load and sanitize a canonical EOD option-chain CSV."""
    df = pd.read_csv(path)
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"chain CSV missing required columns: {missing}")

    out = df.copy()
    out["date"] = pd.to_datetime(out["date"], errors="coerce").dt.normalize()
    out["expiry"] = pd.to_datetime(out["expiry"], errors="coerce").dt.normalize()
    out["side"] = out["side"].astype(str).str.strip().str.lower()
    for col in ("strike", "bid", "ask", "delta", "iv", "spot"):
        out[col] = pd.to_numeric(out[col], errors="coerce").astype(float)

    valid = (
        out["date"].notna()
        & out["expiry"].notna()
        & (out["expiry"] >= out["date"])
        & out["side"].isin(("call", "put"))
        & np.isfinite(out["strike"])
        & np.isfinite(out["spot"])
        & np.isfinite(out["bid"])
        & np.isfinite(out["ask"])
        & np.isfinite(out["delta"])
        & (out["strike"] > 0.0)
        & (out["spot"] > 0.0)
        & (out["bid"] >= 0.0)
        & (out["ask"] > 0.0)
        & (out["ask"] >= out["bid"])
    )
    out = out.loc[valid].sort_values(["date", "expiry", "side", "strike"])
    return cast(pd.DataFrame, out.reset_index(drop=True))


def _structure_roles(
    structure: Structure, short_delta: float, wing_delta: float
) -> list[tuple[OptionSide, bool, float]]:
    if structure == "iron_condor":
        return [
            ("put", True, short_delta),
            ("put", False, wing_delta),
            ("call", True, short_delta),
            ("call", False, wing_delta),
        ]
    if structure == "put_credit":
        return [("put", True, short_delta), ("put", False, wing_delta)]
    if structure == "call_credit":
        return [("call", True, short_delta), ("call", False, wing_delta)]
    if structure == "call_debit":
        return [("call", False, short_delta), ("call", True, wing_delta)]
    if structure == "put_debit":
        return [("put", False, short_delta), ("put", True, wing_delta)]
    return [("put", False, short_delta), ("call", False, short_delta)]


def select_chain_legs(
    day_chain: pd.DataFrame,
    *,
    structure: Structure,
    dte_days: int,
    short_delta: float,
    wing_delta: float,
    dte_tolerance: int = 3,
) -> tuple[pd.Timestamp, list[pd.Series]] | None:
    """Choose the target expiry and closest-delta quotes for ``structure``."""
    if day_chain.empty:
        return None
    day_date = cast(pd.Timestamp, day_chain["date"].iloc[0])
    dte = (day_chain["expiry"] - day_date).dt.days
    candidates = day_chain[dte >= 1]
    if candidates.empty:
        return None

    cand_dte = dte.loc[candidates.index]
    in_band = candidates[
        (cand_dte >= dte_days - dte_tolerance) & (cand_dte <= dte_days + dte_tolerance)
    ]
    if not in_band.empty:
        exp_pool = in_band
        exp_dte = cand_dte.loc[exp_pool.index]
        best_pos = int(np.argmin((exp_dte - dte_days).abs().to_numpy()))
        chosen_expiry = cast(pd.Timestamp, exp_pool["expiry"].iloc[best_pos])
    else:
        ge = candidates[cand_dte >= dte_days]
        if ge.empty:
            return None
        best_pos = int(np.argmin(cand_dte.loc[ge.index].to_numpy()))
        chosen_expiry = cast(pd.Timestamp, ge["expiry"].iloc[best_pos])

    exp_slice = candidates[candidates["expiry"] == chosen_expiry]
    roles = _structure_roles(structure, short_delta, wing_delta)
    selected: list[pd.Series] = []
    for side, is_short, target_delta in roles:
        pool = exp_slice[exp_slice["side"] == side]
        if is_short:
            pos_bid = pool[pool["bid"] > 0.0]
            if not pos_bid.empty:
                pool = pos_bid
        if pool.empty:
            return None
        best_pos = int(np.argmin((pool["delta"].abs() - target_delta).abs().to_numpy()))
        selected.append(pool.iloc[best_pos])

    # Ensure vertical spreads have strictly ordered strikes (never collapsed).
    if structure == "iron_condor":
        if float(selected[1]["strike"]) >= float(selected[0]["strike"]):
            return None
        if float(selected[2]["strike"]) >= float(selected[3]["strike"]):
            return None
    elif structure == "put_credit":
        if float(selected[1]["strike"]) >= float(selected[0]["strike"]):
            return None
    elif structure == "call_credit":
        if float(selected[0]["strike"]) >= float(selected[1]["strike"]):
            return None
    elif structure == "call_debit":
        if float(selected[0]["strike"]) >= float(selected[1]["strike"]):
            return None
    elif structure == "put_debit":
        if float(selected[1]["strike"]) >= float(selected[0]["strike"]):
            return None

    return chosen_expiry, selected


def _fill_price(bid: float, ask: float, is_sell: bool, frac: float) -> float:
    mid = 0.5 * (bid + ask)
    spread = ask - bid
    return max(0.0, mid - frac * spread if is_sell else mid + frac * spread)


def _spread_width(legs: list[_ChainLeg]) -> float:
    puts = sorted(leg.strike for leg in legs if leg.side == "put")
    calls = sorted(leg.strike for leg in legs if leg.side == "call")
    w = 0.0
    if len(puts) == 2:
        w = max(w, puts[1] - puts[0])
    if len(calls) == 2:
        w = max(w, calls[1] - calls[0])
    return w


def run_real_chain_options(
    chain: pd.DataFrame,
    entry_signal: pd.Series,
    *,
    symbol: str = "IBIT",
    structure: Structure = "iron_condor",
    structure_series: pd.Series | None = None,
    dte_days: int = 7,
    short_delta: float = 0.20,
    wing_delta: float = 0.10,
    max_loss_pct: float = 0.02,
    take_profit_pct: float = 0.50,
    fill_slippage_frac: float = 0.50,
    commission_per_contract: float = 0.65,
    early_assign_delta: float = 0.85,
    start: str | None = None,
    end: str | None = None,
) -> tuple[OptionsRunMeta, dict[str, float]]:
    """Replay defined-risk option cycles on real EOD option-chain quotes."""
    if chain.empty:
        raise ValueError("option chain is empty")

    all_dates = pd.DatetimeIndex(sorted(chain["date"].unique()))
    if start is not None:
        all_dates = all_dates[all_dates >= pd.Timestamp(start)]
    if end is not None:
        all_dates = all_dates[all_dates <= pd.Timestamp(end)]
    if len(all_dates) == 0:
        raise ValueError("no chain dates in requested window")

    sig = entry_signal.shift(1).reindex(all_dates).fillna(False).astype(bool)
    struct_s = (
        structure_series.shift(1).reindex(all_dates)
        if structure_series is not None
        else None
    )
    by_date = {
        cast(pd.Timestamp, d): grp for d, grp in chain.groupby("date", sort=False)
    }
    comm_per_unit = commission_per_contract / 100.0

    nav_equity = pd.Series(index=all_dates, dtype=float)
    exposure = pd.Series(0.0, index=all_dates)
    turnover = pd.Series(0.0, index=all_dates)
    entry_mask = pd.Series(False, index=all_dates)
    cycle_returns: dict[pd.Timestamp, float] = {}
    trades: list[engine.TradeFill] = []
    assignments = 0
    cycles_opened = 0
    cycles_skipped_missing_quote = 0
    credit_pct_spots: list[float] = []
    half_spreads_pct_mid: list[float] = []

    nav = 1.0
    cash = 1.0
    pos: _ChainPosition | None = None

    for idx_i, t in enumerate(all_dates):
        day_chain = by_date[t]
        spot = float(day_chain["spot"].iloc[0])

        if pos is not None:
            rem_days = max(0, (pos.expiry - t).days)
            at_expiry = t >= pos.expiry
            if at_expiry:
                close_vals = [
                    bs_price(spot, leg.strike, 0.0, 0.0, leg.side) for leg in pos.legs
                ]
                pos.close_debit_per_unit = sum(
                    v if leg.is_short else -v
                    for leg, v in zip(pos.legs, close_vals, strict=True)
                )
                reason: str | None = "expiry"
                exit_comm = sum(comm_per_unit for v in close_vals if v > 0.0)
            else:
                exp_slice = day_chain[day_chain["expiry"] == pos.expiry]
                close_vals = []
                mtm_vals = []
                deltas: list[float] = []
                for leg in pos.legs:
                    match = exp_slice[
                        (exp_slice["side"] == leg.side)
                        & ((exp_slice["strike"] - leg.strike).abs() <= 1e-6)
                    ]
                    if not match.empty:
                        row = match.iloc[0]
                        bid = float(row["bid"])
                        ask = float(row["ask"])
                        mtm_vals.append(0.5 * (bid + ask))
                        # Closing a short buys at ask; closing a long sells at bid.
                        close_vals.append(
                            _fill_price(
                                bid,
                                ask,
                                is_sell=not leg.is_short,
                                frac=fill_slippage_frac,
                            )
                        )
                        deltas.append(float(row["delta"]))
                    else:
                        fb = bs_price(
                            spot, leg.strike, rem_days / 365.0, leg.iv_entry, leg.side
                        )
                        mtm_vals.append(fb)
                        close_vals.append(fb)
                        deltas.append(
                            bs_delta(
                                spot,
                                leg.strike,
                                rem_days / 365.0,
                                leg.iv_entry,
                                leg.side,
                            )
                        )
                mtm_debit = sum(
                    v if leg.is_short else -v
                    for leg, v in zip(pos.legs, mtm_vals, strict=True)
                )
                exec_debit = sum(
                    v if leg.is_short else -v
                    for leg, v in zip(pos.legs, close_vals, strict=True)
                )
                pos.close_debit_per_unit = mtm_debit

                deep_short = any(
                    leg.is_short and abs(d) >= early_assign_delta
                    for leg, d in zip(pos.legs, deltas, strict=True)
                )
                full_comm = len(pos.legs) * comm_per_unit
                reason = None
                exit_comm = 0.0
                if rem_days <= 2 and deep_short:
                    reason = "early_assign"
                    pos.close_debit_per_unit = exec_debit
                    exit_comm = full_comm
                elif take_profit_pct > 0.0 and (
                    (
                        pos.credit_per_unit > 0.0
                        and pos.credit_per_unit - exec_debit - full_comm
                        >= take_profit_pct * pos.credit_per_unit
                    )
                    or (
                        pos.credit_per_unit < 0.0
                        and (-exec_debit) - (-pos.credit_per_unit) - full_comm
                        >= take_profit_pct * (-pos.credit_per_unit)
                    )
                ):
                    reason = "take_profit"
                    pos.close_debit_per_unit = exec_debit
                    exit_comm = full_comm

            if reason is not None:
                exit_fee = pos.units * exit_comm
                realized_pnl = (
                    pos.units * (pos.credit_per_unit - pos.close_debit_per_unit)
                    - pos.entry_fee
                    - exit_fee
                )
                cash += pos.units * (-pos.close_debit_per_unit) - exit_fee
                if reason == "early_assign":
                    assignments += 1
                trades.append(
                    engine.TradeFill(
                        date=t,
                        symbol=symbol,
                        side="SELL",
                        size=pos.units,
                        price=spot,
                        pnl=realized_pnl,
                        fee=exit_fee,
                        closing=True,
                    )
                )
                cycle_returns[pos.entry_date] = realized_pnl / pos.entry_equity
                turnover.iloc[idx_i] = float(
                    turnover.iloc[idx_i]
                ) + pos.units * pos.width / max(cash, 1e-9)
                pos = None
                nav = cash

        eff_structure: Structure | None = structure
        if struct_s is not None:
            raw_struct = struct_s[t]
            if not isinstance(raw_struct, str):
                eff_structure = None
            else:
                raw_struct = raw_struct.strip()
                if raw_struct == "":
                    eff_structure = None
                elif raw_struct in _STRUCTURE_VALUES:
                    eff_structure = cast(Structure, raw_struct)

        if pos is None and bool(sig[t]) and eff_structure is not None:
            is_debit = is_debit_structure(eff_structure)
            picked = select_chain_legs(
                day_chain,
                structure=eff_structure,
                dte_days=dte_days,
                short_delta=short_delta,
                wing_delta=wing_delta,
            )
            if picked is None:
                cycles_skipped_missing_quote += 1
            else:
                expiry, quote_rows = picked
                roles = _structure_roles(eff_structure, short_delta, wing_delta)
                legs: list[_ChainLeg] = []
                entry_prices: list[float] = []
                for (side, is_short, _), row in zip(roles, quote_rows, strict=True):
                    bid = float(row["bid"])
                    ask = float(row["ask"])
                    mid = 0.5 * (bid + ask)
                    if mid > 0.0:
                        half_spreads_pct_mid.append((ask - bid) / (2.0 * mid))
                    iv_val = float(row["iv"]) if math.isfinite(row["iv"]) else 0.60
                    legs.append(
                        _ChainLeg(
                            side=side,
                            is_short=is_short,
                            strike=float(row["strike"]),
                            iv_entry=max(iv_val, 0.15),
                        )
                    )
                    entry_prices.append(
                        _fill_price(bid, ask, is_sell=is_short, frac=fill_slippage_frac)
                    )

                credit_per_unit = sum(
                    p if leg.is_short else -p
                    for leg, p in zip(legs, entry_prices, strict=True)
                )
                entry_comm_per_unit = len(legs) * comm_per_unit
                debit_per_unit = -credit_per_unit
                eligible = (
                    debit_per_unit > 0.0
                    if is_debit
                    else credit_per_unit > entry_comm_per_unit
                )
                if eligible:
                    if is_debit:
                        width = debit_per_unit
                        max_loss_per_unit = max(
                            debit_per_unit + entry_comm_per_unit, 1e-9
                        )
                        units = min(
                            (max_loss_pct * nav) / max_loss_per_unit,
                            nav / max_loss_per_unit,
                        )
                    else:
                        width = _spread_width(legs)
                        max_loss_per_unit = max(
                            width - (credit_per_unit - entry_comm_per_unit), 1e-9
                        )
                        units = min(
                            (max_loss_pct * nav) / max_loss_per_unit,
                            nav / max(width, 1e-9),
                        )
                    entry_fee = units * entry_comm_per_unit
                    cash += units * credit_per_unit - entry_fee
                    pos = _ChainPosition(
                        entry_date=t,
                        expiry=expiry,
                        legs=legs,
                        units=units,
                        width=width,
                        credit_per_unit=credit_per_unit,
                        entry_fee=entry_fee,
                        entry_equity=nav,
                        close_debit_per_unit=credit_per_unit,
                    )
                    entry_mask.iloc[idx_i] = True
                    cycles_opened += 1
                    credit_pct_spots.append(credit_per_unit / spot)
                    turnover.iloc[idx_i] = float(
                        turnover.iloc[idx_i]
                    ) + units * width / max(nav, 1e-9)
                    trades.append(
                        engine.TradeFill(
                            date=t,
                            symbol=symbol,
                            side="BUY",
                            size=units,
                            price=spot,
                            pnl=0.0,
                            fee=entry_fee,
                            closing=False,
                        )
                    )

        nav_val = cash - (
            pos.units * pos.close_debit_per_unit if pos is not None else 0.0
        )
        nav_equity.iloc[idx_i] = nav_val
        if pos is not None and nav_val > 0.0:
            exposure.iloc[idx_i] = pos.units * pos.width / nav_val
        nav = float(nav_val)

    equity = nav_equity.copy()
    weights = pd.DataFrame({symbol: exposure}, index=all_dates)
    result = engine.BacktestResult(
        equity=equity,
        weights=weights,
        turnover=turnover,
        exposure=exposure,
        trades=trades,
        nav_equity=nav_equity,
        held_weights=weights,
        gross_exposure=exposure,
    )
    diagnostics = {
        "cycles_opened": float(cycles_opened),
        "cycles_skipped_missing_quote": float(cycles_skipped_missing_quote),
        "median_credit_pct_spot": (
            float(np.median(credit_pct_spots)) if credit_pct_spots else 0.0
        ),
        "median_effective_half_spread_pct_mid": (
            float(np.median(half_spreads_pct_mid)) if half_spreads_pct_mid else 0.0
        ),
        "assignments": float(assignments),
    }
    return (
        OptionsRunMeta(
            result=result,
            entry_mask=entry_mask,
            cycle_returns=pd.Series(cycle_returns, dtype=float),
            assignments=assignments,
        ),
        diagnostics,
    )


def _overlap_stats(series: pd.Series) -> dict[str, float]:
    norm = series / float(series.iloc[0])
    rets = norm.pct_change().dropna()
    span_secs = float((norm.index[-1] - norm.index[0]).total_seconds())
    years = max(span_secs / (engine.ANN * 86400.0), 1.0 / engine.ANN)
    ppy = len(rets) * engine.ANN * 86400.0 / span_secs if span_secs > 0 else 252.0
    cagr = float(norm.iloc[-1] ** (1.0 / years) - 1.0)
    std = float(rets.std()) if len(rets) > 1 else 0.0
    sharpe = float(rets.mean() / std * math.sqrt(ppy)) if std > 0.0 else 0.0
    max_dd = float((norm / norm.cummax() - 1.0).min())
    return {"cagr": cagr, "sharpe": sharpe, "max_dd": max_dd}


def reconcile_model_vs_chain(
    chain_meta: OptionsRunMeta,
    model_meta: OptionsRunMeta,
    chain_diag: dict[str, float],
) -> dict[str, float]:
    """Compare real-chain replay against the parametric options model."""
    c_nav = chain_meta.result.nav_equity
    m_nav = model_meta.result.nav_equity
    if c_nav is None or m_nav is None:
        raise ValueError("both OptionsRunMeta objects must carry nav_equity")
    overlap = c_nav.index.intersection(m_nav.index)
    if len(overlap) < 2:
        raise ValueError("insufficient overlapping dates for reconciliation")

    cs = _overlap_stats(c_nav.loc[overlap])
    ms = _overlap_stats(m_nav.loc[overlap])

    shared_cycles = chain_meta.cycle_returns.index.intersection(
        model_meta.cycle_returns.index
    )
    if len(shared_cycles) >= 2:
        corr = float(
            chain_meta.cycle_returns.loc[shared_cycles].corr(
                model_meta.cycle_returns.loc[shared_cycles]
            )
        )
        if not np.isfinite(corr):
            corr = 0.0
    else:
        corr = 0.0

    return {
        "overlap_days": float(len(overlap)),
        "model_cagr": ms["cagr"],
        "chain_cagr": cs["cagr"],
        "model_sharpe": ms["sharpe"],
        "chain_sharpe": cs["sharpe"],
        "model_max_dd": ms["max_dd"],
        "chain_max_dd": cs["max_dd"],
        "cycle_return_corr": corr,
        "median_credit_pct_spot": float(chain_diag.get("median_credit_pct_spot", 0.0)),
        "median_effective_half_spread_pct_mid": float(
            chain_diag.get("median_effective_half_spread_pct_mid", 0.0)
        ),
    }
