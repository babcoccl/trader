"""Pure on-chain, macro-market, and volatility change-point factors."""

import math
from typing import cast

import numpy as np
import pandas as pd


def metcalfe_addr_chg(active_addresses: pd.Series, window: int = 30) -> pd.Series:
    """Percent change in smoothed active addresses over ``window`` days."""
    return (
        active_addresses.rolling(7, min_periods=1)
        .mean()
        .pct_change(window, fill_method=None)
    )


def nvt_zscore(
    market_cap: pd.Series, tx_vol_usd: pd.Series, smooth: int = 14, lookback: int = 180
) -> pd.Series:
    """Rolling z-score of log network-value-to-transactions ratio."""
    tx_sm = tx_vol_usd.rolling(smooth, min_periods=1).mean()
    raw = cast(
        pd.Series,
        np.log((market_cap / tx_sm.replace(0.0, np.nan)).where(lambda s: s > 0)),
    )
    return (raw - raw.rolling(lookback, min_periods=30).mean()) / raw.rolling(
        lookback, min_periods=30
    ).std().replace(0.0, np.nan)


def hash_ribbon_ratio(
    hash_rate: pd.Series, short: int = 30, long: int = 60
) -> pd.Series:
    """Short-over-long hash-rate moving-average ratio minus one."""
    s = hash_rate.rolling(short, min_periods=short).mean()
    long_ma = hash_rate.rolling(long, min_periods=long).mean()
    return s / long_ma.replace(0.0, np.nan) - 1.0


def miner_rev_zscore(miners_revenue: pd.Series, lookback: int = 365) -> pd.Series:
    """Log miner revenue relative to its rolling mean."""
    ma = miners_revenue.rolling(lookback, min_periods=60).mean()
    return cast(
        pd.Series,
        np.log((miners_revenue / ma.replace(0.0, np.nan)).where(lambda s: s > 0)),
    )


def macro_ffill(
    series: pd.Series, target_index: pd.DatetimeIndex, limit: int = 3
) -> pd.Series:
    """Reindex a macro series and bridge at most ``limit`` missing days."""
    return series.reindex(target_index).ffill(limit=limit)


def vix_level_z(vix: pd.Series, lookback: int = 60) -> pd.Series:
    """Rolling z-score of the VIX level."""
    return (vix - vix.rolling(lookback, min_periods=20).mean()) / vix.rolling(
        lookback, min_periods=20
    ).std().replace(0.0, np.nan)


def us10y_chg(us10y: pd.Series, window: int = 20) -> pd.Series:
    """Absolute change in the 10-year yield over ``window`` days."""
    return us10y - us10y.shift(window)


def dxy_chg(dxy: pd.Series, window: int = 20) -> pd.Series:
    """Percent change in the dollar index over ``window`` days."""
    return dxy.pct_change(window, fill_method=None)


def hyg_mom(hyg: pd.Series, window: int = 20) -> pd.Series:
    """Percent momentum in high-yield credit over ``window`` days."""
    return hyg.pct_change(window, fill_method=None)


def cusum_vol_shift(close: pd.Series, window: int = 60) -> pd.Series:
    """Lai-Xing rolling variance change-point statistic for log returns.

    The statistic is the maximum absolute centered cumulative sum of squared
    log returns in the trailing window, normalized by ``sqrt(window)`` times
    the within-window standard deviation.
    """
    sq = cast(pd.Series, np.log(close / close.shift(1))) ** 2
    vals = sq.to_numpy(dtype=float)
    out = np.full(len(vals), np.nan, dtype=float)
    for end in range(window - 1, len(vals)):
        w = vals[end - window + 1 : end + 1]
        if len(w) != window or not np.all(np.isfinite(w)):
            continue
        std = float(np.std(w, ddof=0))
        if std <= 1e-15:
            continue
        centered = np.cumsum(w - float(np.mean(w)))
        out[end] = float(np.max(np.abs(centered)) / (math.sqrt(window) * std))
    return pd.Series(out, index=close.index, dtype=float)
