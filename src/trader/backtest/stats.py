"""Pure-math backtest statistics: DSR, moments, tail risk, trade concentration,
Davey Monte Carlo trade reshuffling, and Benjamini-Hochberg FDR.

Zero third-party dependencies beyond numpy; all distribution math uses the
Python 3.12 stdlib ``statistics.NormalDist``. These are backtest simulation
metrics only — the Davey ``-0.40`` Monte Carlo ruin threshold is strictly a
simulation parameter, not a live risk limit.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from statistics import NormalDist

import numpy as np

EULER_MASCHERONI: float = 0.5772156649015329
DEFAULT_N_TRIALS: int = 60
DEFAULT_MC_SIMS: int = 2500
# Davey 40% backtest MC ruin threshold (not live halt)
DEFAULT_MC_RUIN_DD: float = -0.40

_STD_NORM = NormalDist(0.0, 1.0)


def _finite_array(values: Sequence[float] | np.ndarray) -> np.ndarray:
    arr = np.asarray(values, dtype=np.float64).ravel()
    return arr[np.isfinite(arr)]


def return_moments(returns: Sequence[float] | np.ndarray) -> dict[str, float]:
    """Skewness and excess kurtosis of a return series (population moments)."""
    r = _finite_array(returns)
    n = len(r)
    if n < 4 or float(np.std(r, ddof=0)) <= 1e-15:
        return {"n_obs": float(n), "skewness": 0.0, "excess_kurtosis": 0.0}
    z = (r - r.mean()) / np.std(r, ddof=0)
    return {
        "n_obs": float(n),
        "skewness": float(np.mean(z**3)),
        "excess_kurtosis": float(np.mean(z**4) - 3.0),
    }


def tail_risk_metrics(
    returns: Sequence[float] | np.ndarray, periods_per_year: float
) -> dict[str, float]:
    """Annualized Sortino ratio and CVaR-99 (expected shortfall at 1%)."""
    r = _finite_array(returns)
    if len(r) < 2 or periods_per_year <= 0:
        return {"sortino": 0.0, "cvar_99": 0.0}
    downside_dev = float(np.sqrt(np.mean(np.minimum(r, 0.0) ** 2)))
    sortino = (
        float(np.mean(r) / downside_dev * math.sqrt(periods_per_year))
        if downside_dev > 1e-15
        else 0.0
    )
    cutoff = float(np.quantile(r, 0.01))
    cvar_99 = float(np.mean(r[r <= cutoff]))
    if not math.isfinite(sortino):
        sortino = 0.0
    if not math.isfinite(cvar_99):
        cvar_99 = 0.0
    return {"sortino": sortino, "cvar_99": cvar_99}


def deflated_sharpe_ratio(
    returns: Sequence[float] | np.ndarray,
    n_trials: int = DEFAULT_N_TRIALS,
    trial_sr_std: float | None = None,
) -> dict[str, float]:
    """Bailey & López de Prado Deflated Sharpe Ratio.

    Per-period (non-annualized) probabilistic Sharpe ratio deflated against the
    expected maximum Sharpe of ``n_trials`` independent trials.
    """
    if n_trials < 1:
        raise ValueError("n_trials must be >= 1")
    r = _finite_array(returns)
    t = len(r)
    base = {
        "dsr": 0.0,
        "sr_hat": 0.0,
        "sr_star": 0.0,
        "skewness": 0.0,
        "excess_kurtosis": 0.0,
        "n_obs": float(t),
        "n_trials": float(n_trials),
    }
    if t < 4:
        return base
    s = float(np.std(r, ddof=1))
    if s <= 1e-15:
        return base
    sr_hat = float(np.mean(r) / s)
    m = return_moments(r)
    skew = m["skewness"]
    ex_kurt = m["excess_kurtosis"]
    if n_trials == 1:
        sr_star = 0.0
    else:
        sigma_sr = (
            float(trial_sr_std)
            if (trial_sr_std is not None and trial_sr_std > 0)
            else 1.0 / math.sqrt(t)
        )
        sr_star = sigma_sr * (
            (1.0 - EULER_MASCHERONI) * _STD_NORM.inv_cdf(1.0 - 1.0 / n_trials)
            + EULER_MASCHERONI * _STD_NORM.inv_cdf(1.0 - 1.0 / (n_trials * math.e))
        )
    denom_var = max(1e-12, 1.0 - skew * sr_hat + ((ex_kurt + 2.0) / 4.0) * (sr_hat**2))
    z = (sr_hat - sr_star) * math.sqrt(t - 1) / math.sqrt(denom_var)
    dsr = float(_STD_NORM.cdf(z))
    return {
        "dsr": dsr,
        "sr_hat": sr_hat,
        "sr_star": sr_star,
        "skewness": skew,
        "excess_kurtosis": ex_kurt,
        "n_obs": float(t),
        "n_trials": float(n_trials),
    }


def trade_concentration(closing_pnls: Sequence[float]) -> dict[str, float]:
    """Share of net PnL attributable to the top-5 / single largest winning trades.

    ``top5_pnl_share`` is intentionally unclamped: values ``> 1.0`` flag
    strategies whose top 5 wins subsidize net losses elsewhere.
    """
    pnls = [float(p) for p in closing_pnls if math.isfinite(p)]
    total_net = float(sum(pnls))
    pos = sorted((p for p in pnls if p > 0.0), reverse=True)
    if not pos or total_net <= 0.0:
        return {"top5_pnl_share": 0.0, "max_trade_pnl_share": 0.0}
    return {
        "top5_pnl_share": float(sum(pos[:5]) / total_net),
        "max_trade_pnl_share": float(pos[0] / total_net),
    }


def monte_carlo_trades(
    trade_returns: Sequence[float],
    trades_per_year: float,
    *,
    n_sims: int = DEFAULT_MC_SIMS,
    ruin_dd: float = DEFAULT_MC_RUIN_DD,
    hist_max_dd: float = 0.0,
    seed: int = 42,
) -> dict[str, float | bool]:
    """Davey-style Monte Carlo: reshuffle per-trade returns with replacement over
    one year of trades, tracking max drawdown distribution, ruin probability, and
    a live retirement quit-point drawdown limit."""
    tr = _finite_array(trade_returns)
    insufficient: dict[str, float | bool] = {
        "mc_sufficient": False,
        "mc_median_ret": 0.0,
        "mc_median_dd": 0.0,
        "mc_dd95": 0.0,
        "mc_ruin_prob": 0.0,
        "mc_ret_dd": 0.0,
        "quit_dd_limit": 0.0,
    }
    if len(tr) < 5 or trades_per_year <= 0.0 or n_sims < 1:
        return insufficient
    steps = max(1, int(round(trades_per_year)))
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(tr), size=(n_sims, steps))
    sampled = tr[idx]
    growth = np.maximum(1.0 + sampled, 1e-9)
    paths = np.concatenate([np.ones((n_sims, 1)), np.cumprod(growth, axis=1)], axis=1)
    peaks = np.maximum.accumulate(paths, axis=1)
    max_dds = (paths / peaks - 1.0).min(axis=1)  # negative floats
    end_rets = paths[:, -1] - 1.0
    mc_median_ret = float(np.median(end_rets))
    mc_median_dd = float(np.median(max_dds))
    mc_dd95 = float(np.quantile(max_dds, 0.05))
    mc_ruin_prob = float(np.mean(max_dds <= ruin_dd))
    mc_ret_dd = float(mc_median_ret / abs(mc_median_dd)) if mc_median_dd < 0.0 else 0.0
    if hist_max_dd < 0.0:
        quit_dd_limit = -min(1.5 * abs(hist_max_dd), abs(mc_dd95))
    else:
        quit_dd_limit = mc_dd95
    return {
        "mc_sufficient": True,
        "mc_median_ret": mc_median_ret,
        "mc_median_dd": mc_median_dd,
        "mc_dd95": mc_dd95,
        "mc_ruin_prob": mc_ruin_prob,
        "mc_ret_dd": mc_ret_dd,
        "quit_dd_limit": quit_dd_limit,
    }


def two_sided_normal_p(t_stat: float) -> float:
    """Two-sided p-value of a t/z statistic against the standard normal."""
    if not math.isfinite(t_stat):
        return float("nan")
    return 2.0 * (1.0 - _STD_NORM.cdf(abs(t_stat)))


def benjamini_hochberg_fdr(p_values: Sequence[float | None]) -> list[float | None]:
    """Benjamini-Hochberg FDR q-values. ``None``/non-finite inputs stay ``None``."""
    valid = [
        (i, float(p))
        for i, p in enumerate(p_values)
        if p is not None and math.isfinite(p)
    ]
    result: list[float | None] = [None for _ in p_values]
    m = len(valid)
    if m == 0:
        return result
    valid.sort(key=lambda t: t[1])
    raw = [p_k * m / (k + 1) for k, (_, p_k) in enumerate(valid)]
    q = list(raw)
    for k in range(m - 2, -1, -1):
        q[k] = min(raw[k], q[k + 1])
    for k, (orig_idx, _) in enumerate(valid):
        result[orig_idx] = min(1.0, max(0.0, q[k]))
    return result
