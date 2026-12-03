"""Pre-backtest stationarity & half-life gate (pure-NumPy ADF, Hurst, OU).

Zero third-party dependencies beyond numpy/pandas; all math uses the Python
3.12 stdlib ``math`` plus numpy linear algebra. A spread or relative-value
hypothesis must pass this screen (``adf_t <= -2.86``, ``hurst < 0.50``,
practical OU half-life) before it is allowed to spend a backtest trial.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np
import pandas as pd

ADF_CRIT_1PCT: float = -3.43
ADF_CRIT_5PCT: float = -2.86
ADF_CRIT_10PCT: float = -2.57


def _finite_array(values: Sequence[float] | np.ndarray) -> np.ndarray:
    arr = np.asarray(values, dtype=np.float64).ravel()
    return arr[np.isfinite(arr)]


def adf_test(
    series: Sequence[float] | np.ndarray, lags: int = 1
) -> dict[str, float | bool]:
    """Augmented Dickey-Fuller t-statistic on the level coefficient.

    Regresses ``dy_t`` on a constant, ``y_{t-1}`` and ``lags`` lagged
    differences. ``adf_t`` is the t-statistic of the gamma coefficient on
    ``y_{t-1}``; compare against ``ADF_CRIT_*`` (negative is stationary).
    """
    y = _finite_array(series)
    n = len(y)
    if n < max(20, lags + 10):
        return {
            "adf_t": 0.0,
            "gamma": 0.0,
            "is_stationary_5pct": False,
            "n_obs": float(n),
        }
    dy = np.diff(y)
    target = dy[lags:]
    level = y[lags:-1]
    columns = [np.ones_like(target), level]
    for k in range(1, lags + 1):
        columns.append(dy[lags - k : len(dy) - k])
    x = np.column_stack(columns)
    beta, _, _, _ = np.linalg.lstsq(x, target, rcond=None)
    resid = target - x @ beta
    dof = len(target) - x.shape[1]
    s2 = float((resid @ resid) / max(dof, 1))
    cov = s2 * np.linalg.pinv(x.T @ x)
    gamma = float(beta[1])
    se_gamma = math.sqrt(max(float(cov[1, 1]), 1e-18))
    adf_t = gamma / se_gamma
    return {
        "adf_t": float(adf_t),
        "gamma": gamma,
        "is_stationary_5pct": bool(adf_t <= ADF_CRIT_5PCT),
        "n_obs": float(n),
    }


def hurst_exponent(series: Sequence[float] | np.ndarray, max_lag: int = 20) -> float:
    """Hurst exponent via Chan's variance-scaling log-log slope.

    ``tau(lag) = std(y[lag:] - y[:-lag])``; the slope of ``log(tau)`` on
    ``log(lag)`` is ~0.5 for a random walk, < 0.5 mean-reverting, > 0.5
    trending.
    """
    y = _finite_array(series)
    if len(y) < max_lag * 3:
        return 0.5
    valid_lags: list[int] = []
    valid_taus: list[float] = []
    for lag in range(2, max_lag + 1):
        tau = float(np.std(y[lag:] - y[:-lag]))
        if tau > 1e-15:
            valid_lags.append(lag)
            valid_taus.append(tau)
    if len(valid_lags) < 3:
        # Degenerate zero-variance differences: a non-constant series whose
        # increments are constant is a perfect linear trend (maximally
        # persistent), so report Hurst 1.0 instead of the random-walk default.
        if float(np.std(y)) > 1e-15 and float(np.std(np.diff(y))) <= 1e-15:
            return 1.0
        return 0.5
    slope = float(
        np.polyfit(np.log(np.asarray(valid_lags)), np.log(np.asarray(valid_taus)), 1)[0]
    )
    return slope


def ou_half_life(series: Sequence[float] | np.ndarray) -> float:
    """Ornstein-Uhlenbeck half-life in periods from the AR(1) coefficient.

    OLS of ``dy = y[1:] - y[:-1]`` on ``[1, y[:-1]]``; half-life is
    ``-log(2) / lambda`` where ``lambda`` is the slope. ``inf`` when the
    series does not mean-revert.
    """
    y = _finite_array(series)
    if len(y) < 3:
        return float("inf")
    dy = y[1:] - y[:-1]
    x = np.column_stack([np.ones_like(dy), y[:-1]])
    beta, _, _, _ = np.linalg.lstsq(x, dy, rcond=None)
    lam = float(beta[1])
    if lam >= -1e-12:
        return float("inf")
    return float(-math.log(2.0) / lam)


def stationarity_screen(
    series: pd.Series,
    *,
    name: str = "spread",
    lags: int = 1,
    max_lag: int = 20,
    min_half_life: float = 2.0,
    max_half_life: float = 60.0,
) -> dict[str, Any]:
    """Pre-backtest gate: PASS only when the series is stationary at 5%,
    mean-reverting by Hurst, and has a practical OU half-life window."""
    values = (
        series.to_numpy(dtype=np.float64)
        if isinstance(series, pd.Series)
        else np.asarray(series, dtype=np.float64)
    )
    adf = adf_test(values, lags=lags)
    hurst = hurst_exponent(values, max_lag=max_lag)
    # ``ou_half_life`` is in bar units; the pass window is in days, so convert
    # using the median bar spacing when the index carries timestamps.
    bar_days = 1.0
    if (
        isinstance(series, pd.Series)
        and isinstance(series.index, pd.DatetimeIndex)
        and len(series.index) >= 2
    ):
        spacing = (
            float(series.index.to_series().diff().dt.total_seconds().median()) / 86400.0
        )
        if math.isfinite(spacing) and spacing > 0:
            bar_days = spacing
    half_life_bars = ou_half_life(values)
    half_life = (
        half_life_bars * bar_days if math.isfinite(half_life_bars) else float("inf")
    )
    passed = bool(
        adf["is_stationary_5pct"]
        and hurst < 0.50
        and min_half_life <= half_life <= max_half_life
    )
    return {
        "name": name,
        "verdict": "PASS" if passed else "FAIL",
        "adf_t": adf["adf_t"],
        "gamma": adf["gamma"],
        "is_stationary_5pct": adf["is_stationary_5pct"],
        "adf_crit_5pct": ADF_CRIT_5PCT,
        "hurst": hurst,
        "half_life": half_life,
        "half_life_bars": half_life_bars,
        "bar_days": bar_days,
        "n_obs": adf["n_obs"],
        "min_half_life": min_half_life,
        "max_half_life": max_half_life,
    }
