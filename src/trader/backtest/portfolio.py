"""Multi-sleeve portfolio diagnostics: independent Half-Kelly sizing with a
worst-shock leverage cap (Chan), pairwise correlation audit, blended portfolio
metrics, and Davey's 180-day Monte Carlo live incubation performance cone.

Backtest-only analytics; nothing here allocates live capital.
"""

from __future__ import annotations

import math
from typing import Any, Literal

import numpy as np
import pandas as pd

from trader.backtest import stats as bt_stats

PERIODS_PER_YEAR: float = 365.0
CONE_CHECKPOINTS: tuple[int, ...] = (30, 60, 90, 120, 180)
RebalanceFreq = Literal["daily", "weekly", "monthly", "none"]


def independent_half_kelly(
    daily_returns: pd.Series,
    *,
    periods_per_year: float = PERIODS_PER_YEAR,
    max_weight: float = 1.0,
    max_single_day_loss: float = 0.20,
) -> dict[str, float]:
    """Independent per-sleeve Half-Kelly capped by worst historical 1-day shock (Chan).

    Returns: {"full_kelly": float, "half_kelly": float, "shock_cap": float,
    "recommended_weight": float}.
    """
    zeros = {
        "full_kelly": 0.0,
        "half_kelly": 0.0,
        "shock_cap": 0.0,
        "recommended_weight": 0.0,
    }
    r = daily_returns.dropna().to_numpy(dtype=float)
    r = r[np.isfinite(r)]
    if len(r) < 30:
        return zeros
    var_ann = float(np.var(r, ddof=1) * periods_per_year)
    if var_ann <= 1e-15:
        return zeros
    mu_ann = float(np.mean(r) * periods_per_year)
    full_kelly = max(0.0, mu_ann / var_ann)
    half_kelly = 0.5 * full_kelly
    worst_drop = abs(float(np.min(r)))
    shock_cap = (max_single_day_loss / worst_drop) if worst_drop > 1e-12 else max_weight
    recommended_weight = min(max_weight, half_kelly, shock_cap)
    return {
        "full_kelly": float(full_kelly),
        "half_kelly": float(half_kelly),
        "shock_cap": float(shock_cap),
        "recommended_weight": float(recommended_weight),
    }


def live_incubation_cone(
    daily_returns: pd.Series,
    *,
    horizon_days: int = 180,
    n_sims: int = 2500,
    seed: int = 42,
) -> dict[str, Any]:
    """Davey Monte Carlo performance cone (p05..p95) at day checkpoints
    [30, 60, 90, 120, 180] (clamped to ``horizon_days``) plus a 95th-percentile
    cone max drawdown (``cone_dd95``)."""
    r = daily_returns.dropna().to_numpy(dtype=float)
    r = r[np.isfinite(r)]
    empty: dict[str, Any] = {"checkpoints": [], "cone_dd95": 0.0, "n_sims": n_sims}
    if len(r) < 5 or horizon_days < 1 or n_sims < 1:
        return empty
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(r), size=(n_sims, horizon_days))
    sampled = r[idx]
    growth = np.maximum(1.0 + sampled, 1e-9)
    paths = np.concatenate([np.ones((n_sims, 1)), np.cumprod(growth, axis=1)], axis=1)
    peaks = np.maximum.accumulate(paths, axis=1)
    max_dds = (paths / peaks - 1.0).min(axis=1)
    checkpoints: list[dict[str, float]] = []
    for day in CONE_CHECKPOINTS:
        if day > horizon_days:
            continue
        level = paths[:, day] - 1.0
        checkpoints.append(
            {
                "day": float(day),
                "p05": float(np.quantile(level, 0.05)),
                "p25": float(np.quantile(level, 0.25)),
                "p50": float(np.quantile(level, 0.50)),
                "p75": float(np.quantile(level, 0.75)),
                "p95": float(np.quantile(level, 0.95)),
            }
        )
    return {
        "checkpoints": checkpoints,
        # 5th percentile of max drawdowns (more negative = worse): the cone's
        # 95% worst-case drawdown envelope.
        "cone_dd95": float(np.quantile(max_dds, 0.05)),
        "n_sims": float(n_sims),
    }


def _infer_periods_per_year(n_returns: int, elapsed_days: int) -> float:
    """Observations-per-year implied by the calendar span of a return series.

    ``n_returns`` returns cover exactly ``n_returns`` compounding intervals
    over ``elapsed_days`` calendar days. Weekday-only series (e.g. options
    session marks, which omit weekends) yield ~260 rather than 365, so
    annualized metrics are not exaggerated.
    """
    if n_returns < 1 or elapsed_days <= 0:
        return PERIODS_PER_YEAR
    return float(365.25 * n_returns / elapsed_days)


def _series_metrics(
    r_port: pd.Series, span_start: pd.Timestamp | None = None
) -> dict[str, float]:
    eq = (1.0 + r_port).cumprod()
    n = len(r_port)
    # The compounding clock starts one interval before the first return:
    # ``r_port`` is indexed by end-of-period dates, so without ``span_start``
    # (the date the first return accrues from) the first interval's time is
    # dropped, exaggerating annualized figures.
    clock_start = (
        span_start
        if span_start is not None
        else r_port.index[0]
        if n
        else pd.Timestamp("1970-01-01")
    )
    elapsed_days = (r_port.index[-1] - clock_start).days if n else 0
    periods_per_year = _infer_periods_per_year(n, elapsed_days)
    years = elapsed_days / 365.25
    total = float(eq.iloc[-1]) if n else 1.0
    cagr = float(total ** (1.0 / years) - 1.0) if years > 0 and total > 0 else -1.0
    # Anchor the equity curve at 1.0 so a loss on the very first day counts
    # toward max drawdown instead of setting the initial peak.
    eq_with_start = pd.concat([pd.Series([1.0]), eq], ignore_index=True)
    max_dd = float((eq_with_start / eq_with_start.cummax() - 1.0).min()) if n else 0.0
    calmar = cagr / abs(max_dd) if max_dd < -1e-15 else 0.0
    std = float(r_port.std(ddof=1)) if n > 1 else 0.0
    sharpe = (
        float(r_port.mean() / std * math.sqrt(periods_per_year)) if std > 1e-15 else 0.0
    )
    tail = bt_stats.tail_risk_metrics(r_port.to_numpy(dtype=float), periods_per_year)
    dsr = bt_stats.deflated_sharpe_ratio(r_port.to_numpy(dtype=float), n_trials=1)
    return {
        "cagr": cagr,
        "max_dd": max_dd,
        "calmar": float(calmar),
        "sharpe": sharpe,
        "sortino": tail["sortino"],
        "cvar_99": tail["cvar_99"],
        "dsr": dsr["dsr"],
    }


def cppi_drawdown_overlay(
    daily_returns: pd.Series,
    *,
    max_dd_floor: float = 0.25,
    multiplier: float = 1.0,
    span_start: pd.Timestamp | None = None,
) -> dict[str, Any]:
    """Shrink-only Chan CPPI drawdown cushion (exposure clamped to [0.0, 1.0])."""
    if not 0.0 < max_dd_floor < 1.0:
        raise ValueError("max_dd_floor must be strictly between 0 and 1")
    if multiplier <= 0.0:
        raise ValueError("multiplier must be positive")

    raw = daily_returns.to_numpy(dtype=float)
    raw = np.where(np.isfinite(raw), raw, 0.0)
    equity = 1.0
    peak = 1.0
    cppi_returns: list[float] = []
    exposures: list[float] = []
    for r_t in raw:
        floor_t = peak * (1.0 - max_dd_floor)
        cushion_frac = max(0.0, (equity - floor_t) / (peak * max_dd_floor))
        exposure_t = min(1.0, max(0.0, multiplier * cushion_frac))
        r_cppi_t = exposure_t * float(r_t)
        cppi_returns.append(r_cppi_t)
        exposures.append(exposure_t)
        equity = max(1e-9, equity * (1.0 + r_cppi_t))
        peak = max(peak, equity)

    r_cppi_series = pd.Series(cppi_returns, index=daily_returns.index, name="cppi")
    exp_series = pd.Series(exposures, index=daily_returns.index, name="exposure")
    metrics = _series_metrics(r_cppi_series, span_start=span_start)
    return {
        "returns": r_cppi_series,
        "exposure": exp_series,
        "max_dd_floor": float(max_dd_floor),
        "avg_exposure": float(exp_series.mean()) if len(exp_series) else 0.0,
        "min_exposure": float(exp_series.min()) if len(exp_series) else 0.0,
        "floor_breached": bool(metrics["max_dd"] < -max_dd_floor - 1e-9),
        "metrics": metrics,
    }


def fitness_feedback_control(
    daily_returns: pd.Series,
    *,
    window: int = 60,
    phi_off: float = -0.5,
    phi_on: float = 0.25,
    quit_dd: float | None = None,
    span_start: pd.Timestamp | None = None,
) -> dict[str, Any]:
    """Durenard Fitness Feedback Control (FFC) shadow-simulator hysteresis."""
    if window < 5:
        raise ValueError("window must be at least 5")
    if phi_on <= phi_off:
        raise ValueError("phi_on must be greater than phi_off")

    values = daily_returns.to_numpy(dtype=float)
    values = np.where(np.isfinite(values), values, 0.0)
    r = pd.Series(values, index=daily_returns.index, name="raw")
    n = len(r)
    clock_start = (
        span_start
        if span_start is not None
        else r.index[0]
        if n
        else pd.Timestamp("1970-01-01")
    )
    elapsed_days = (r.index[-1] - clock_start).days if n else 0
    periods_per_year = _infer_periods_per_year(n, elapsed_days)
    roll_mean = r.rolling(window, min_periods=window).mean()
    roll_std = r.rolling(window, min_periods=window).std(ddof=1).replace(0.0, np.nan)
    fitness_lag = (roll_mean / roll_std * math.sqrt(periods_per_year)).shift(1)

    active = True
    live_eq = 1.0
    live_peak = 1.0
    switches = 0
    ffc_returns: list[float] = []
    active_values: list[bool] = []
    for t in range(n):
        live_dd = (live_eq / live_peak) - 1.0
        fit = float(fitness_lag.iloc[t])
        if active:
            if (math.isfinite(fit) and fit < phi_off) or (
                quit_dd is not None and live_dd <= quit_dd
            ):
                active = False
                switches += 1
        elif math.isfinite(fit) and fit > phi_on:
            active = True
            switches += 1
            live_peak = live_eq

        r_ffc_t = float(values[t]) if active else 0.0
        ffc_returns.append(r_ffc_t)
        active_values.append(active)
        live_eq = max(1e-9, live_eq * (1.0 + r_ffc_t))
        live_peak = max(live_peak, live_eq)

    r_ffc_series = pd.Series(ffc_returns, index=daily_returns.index, name="ffc")
    mask_series = pd.Series(active_values, index=daily_returns.index, name="active")
    return {
        "returns": r_ffc_series,
        "active_mask": mask_series,
        "switches": int(switches),
        "pct_active": float(mask_series.mean()) if len(mask_series) else 0.0,
        "metrics": _series_metrics(r_ffc_series, span_start=span_start),
    }


def cole_correlation_audit(
    returns_df: pd.DataFrame,
    *,
    active_eps: float = 1e-9,
) -> list[dict[str, Any]]:
    """Cole 3-point correlation audit per distinct sleeve pair."""
    audit: list[dict[str, Any]] = []
    columns = list(returns_df.columns)
    for i, a in enumerate(columns):
        for b in columns[i + 1 :]:
            ra = returns_df[a].to_numpy(dtype=float)
            rb = returns_df[b].to_numpy(dtype=float)
            act_a = np.abs(ra) > active_eps
            act_b = np.abs(rb) > active_eps
            both = act_a & act_b
            n_both = int(np.sum(both))
            overlap_pct = float(np.mean(both)) if len(ra) > 0 else 0.0
            directional_align_pct = (
                float(np.mean((ra[both] * rb[both]) > 0.0)) if n_both > 0 else 0.0
            )

            finite = both & np.isfinite(ra) & np.isfinite(rb)
            pnl_corr = 0.0
            if int(np.sum(finite)) > 1:
                fa = ra[finite]
                fb = rb[finite]
                if float(np.std(fa)) > 1e-15 and float(np.std(fb)) > 1e-15:
                    corr = float(np.corrcoef(fa, fb)[0, 1])
                    pnl_corr = corr if math.isfinite(corr) else 0.0

            flags: list[str] = []
            if overlap_pct > 0.40:
                flags.append("OVERLAP_GT_40PCT")
            if directional_align_pct > 0.60:
                flags.append("DIRECTIONAL_ALIGN_GT_60PCT")
            if abs(pnl_corr) > 0.30:
                flags.append("HIGH_PNL_CORR")
            if abs(pnl_corr) > 0.60 or (
                overlap_pct > 0.40 and directional_align_pct > 0.60
            ):
                verdict = "REDUNDANT"
            elif flags:
                verdict = "WATCH"
            else:
                verdict = "DIVERSIFIED"
            audit.append(
                {
                    "a": str(a),
                    "b": str(b),
                    "overlap_pct": overlap_pct,
                    "directional_align_pct": directional_align_pct,
                    "pnl_corr": pnl_corr,
                    "flags": flags,
                    "verdict": verdict,
                }
            )
    return audit


def rebalanced_portfolio_returns(
    returns_df: pd.DataFrame,
    weights: dict[str, float],
    *,
    rebalance_freq: RebalanceFreq = "daily",
) -> pd.Series:
    """Blended daily portfolio returns under periodic or no rebalancing."""
    if rebalance_freq not in ("daily", "weekly", "monthly", "none"):
        raise ValueError("rebalance_freq must be daily, weekly, monthly, or none")
    weight_sum = float(sum(weights.values()))
    if weight_sum <= 0.0:
        raise ValueError("sum of portfolio weights must be positive")

    columns = [str(c) for c in returns_df.columns]
    missing = [name for name in columns if name not in weights]
    if missing:
        raise ValueError(f"missing weights for sleeves: {missing}")
    rets_mat = returns_df.to_numpy(dtype=float)
    w_vec = np.array([weights[name] for name in columns], dtype=float)
    if rebalance_freq == "daily":
        return pd.Series(rets_mat @ w_vec, index=returns_df.index, name="portfolio")

    sleeve_vals = w_vec.copy()
    cash_val = 1.0 - weight_sum
    prev_total = 1.0
    r_port = np.zeros(len(returns_df), dtype=float)
    idx = pd.DatetimeIndex(returns_df.index)
    for t in range(len(returns_df)):
        if t > 0:
            current = idx[t]
            previous = idx[t - 1]
            if rebalance_freq == "weekly":
                boundary = (current.isocalendar().year, current.isocalendar().week) != (
                    previous.isocalendar().year,
                    previous.isocalendar().week,
                )
            elif rebalance_freq == "monthly":
                boundary = (current.year, current.month) != (
                    previous.year,
                    previous.month,
                )
            else:
                boundary = False
            if boundary:
                sleeve_vals = prev_total * w_vec
                cash_val = prev_total * (1.0 - weight_sum)

        sleeve_vals = sleeve_vals * (1.0 + rets_mat[t])
        new_total = float(np.sum(sleeve_vals) + cash_val)
        r_port[t] = (new_total / prev_total) - 1.0 if prev_total > 1e-12 else 0.0
        prev_total = max(1e-9, new_total)
    return pd.Series(r_port, index=returns_df.index, name="portfolio")


def evaluate_portfolio(
    sleeve_equities: dict[str, pd.Series],
    weights: dict[str, float] | None = None,
    *,
    corr_warn_threshold: float = 0.30,
    seed: int = 42,
    rebalance_freq: RebalanceFreq = "daily",
    cppi_max_dd: float | None = None,
) -> dict[str, Any]:
    """Align sleeves on their shared overlap, compute the correlation matrix and
    high-correlation warnings, per-sleeve Half-Kelly, blended portfolio metrics,
    and the 180-day Davey live incubation cone."""
    names = list(sleeve_equities)
    if not names:
        raise ValueError("evaluate_portfolio needs at least one sleeve")
    # Normalize every sleeve to one observation per calendar date: intraday
    # sleeves emit multiple bars per date-only timestamp, which would make the
    # outer alignment fail on duplicate labels.
    normed: dict[str, pd.Series] = {}
    for key, series in sleeve_equities.items():
        s = series.copy()
        s.index = pd.DatetimeIndex(s.index).normalize()
        normed[key] = s.groupby(level=0).last()
    # Restrict to the shared overlap [max_start, min_end] before ffill so a
    # sleeve that ends early is not treated as flat beyond its coverage.
    overlap_start = max(s.index.min() for s in normed.values())
    overlap_end = min(s.index.max() for s in normed.values())
    frame = pd.DataFrame(normed).sort_index().ffill()
    frame = frame.loc[overlap_start:overlap_end].dropna()
    if len(frame) < 2:
        raise ValueError(
            "sleeves share no overlapping dates: need at least two overlapping "
            "equity marks to compute returns"
        )
    rets = frame.pct_change().dropna()

    if weights is None:
        weights = {name: 1.0 / len(names) for name in names}
    missing = [n for n in names if n not in weights]
    if missing:
        raise ValueError(f"missing weights for sleeves: {missing}")
    total_weight = float(sum(weights.values()))
    if total_weight <= 0.0:
        raise ValueError("sum of portfolio weights must be positive")

    corr = rets.corr()
    corr_mat = corr.to_numpy(dtype=float)
    pos = {name: i for i, name in enumerate(corr.columns)}
    high_corr_pairs: list[dict[str, Any]] = []
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            value = float(corr_mat[pos[a], pos[b]])
            if abs(value) > corr_warn_threshold:
                high_corr_pairs.append({"a": a, "b": b, "corr": value})

    r_port = rebalanced_portfolio_returns(rets, weights, rebalance_freq=rebalance_freq)

    span_start = pd.Timestamp(frame.index[0])
    per_sleeve: dict[str, Any] = {}
    for name in names:
        per_sleeve[name] = {
            "kelly": independent_half_kelly(rets[name]),
            "metrics": _series_metrics(rets[name].dropna(), span_start=span_start),
        }

    portfolio_metrics = _series_metrics(r_port, span_start=span_start)
    cone = live_incubation_cone(r_port, seed=seed)
    result: dict[str, Any] = {
        "sleeves": names,
        "weights": {n: float(weights[n]) for n in names},
        "start": str(rets.index[0].date()),
        "end": str(rets.index[-1].date()),
        "n_days": int(len(rets)),
        "correlation": {
            a: {b: float(corr_mat[pos[a], pos[b]]) for b in names} for a in names
        },
        "high_corr_pairs": high_corr_pairs,
        "per_sleeve": per_sleeve,
        "portfolio": portfolio_metrics,
        "incubation_cone": cone,
        "rebalance_freq": rebalance_freq,
        "cole_audit": cole_correlation_audit(rets),
    }
    if cppi_max_dd is not None:
        cppi = cppi_drawdown_overlay(
            r_port, max_dd_floor=cppi_max_dd, span_start=span_start
        )
        result["cppi"] = {
            "max_dd_floor": cppi["max_dd_floor"],
            "avg_exposure": cppi["avg_exposure"],
            "min_exposure": cppi["min_exposure"],
            "floor_breached": cppi["floor_breached"],
            "metrics": cppi["metrics"],
        }
    return result
