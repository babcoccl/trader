"""Multi-sleeve portfolio diagnostics: independent Half-Kelly sizing with a
worst-shock leverage cap (Chan), pairwise correlation audit, blended portfolio
metrics, and Davey's 180-day Monte Carlo live incubation performance cone.

Backtest-only analytics; nothing here allocates live capital.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from trader.backtest import stats as bt_stats

PERIODS_PER_YEAR: float = 365.0
CONE_CHECKPOINTS: tuple[int, ...] = (30, 60, 90, 120, 180)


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
    clock_start = span_start if span_start is not None else r_port.index[0]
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


def evaluate_portfolio(
    sleeve_equities: dict[str, pd.Series],
    weights: dict[str, float] | None = None,
    *,
    corr_warn_threshold: float = 0.30,
    seed: int = 42,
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

    w_vec = np.array([weights[n] for n in names], dtype=float)
    r_port = pd.Series(
        rets.to_numpy(dtype=float) @ w_vec, index=rets.index, name="portfolio"
    )

    span_start = pd.Timestamp(frame.index[0])
    per_sleeve: dict[str, Any] = {}
    for name in names:
        per_sleeve[name] = {
            "kelly": independent_half_kelly(rets[name]),
            "metrics": _series_metrics(rets[name].dropna(), span_start=span_start),
        }

    portfolio_metrics = _series_metrics(r_port, span_start=span_start)
    cone = live_incubation_cone(r_port, seed=seed)

    return {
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
    }
