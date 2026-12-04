"""CFTC CME COT positioning indices and turn-of-month calendar flags."""

import numpy as np
import pandas as pd


def cot_rolling_index(
    weekly_net: pd.Series, lookback_weeks: int = 156, min_periods: int = 26
) -> pd.Series:
    """Rolling [0, 100] position index within a trailing COT window."""
    values = weekly_net.astype(float)
    lo = values.rolling(lookback_weeks, min_periods=min_periods).min()
    hi = values.rolling(lookback_weeks, min_periods=min_periods).max()
    span = (hi - lo).replace(0.0, np.nan)
    return 100.0 * (values - lo) / span


def cot_align_daily(
    weekly_values: pd.Series,
    release_dates: pd.DatetimeIndex,
    target_index: pd.DatetimeIndex,
    limit: int = 10,
) -> pd.Series:
    """Align weekly COT values to daily dates by publication date.

    Values are first visible on their normalized release date. The factor-board
    runner shifts non-causal factors by one day, so a Friday evening release is
    first tradable on Saturday.
    """
    release_index = pd.DatetimeIndex(release_dates).normalize()
    values = pd.Series(weekly_values.to_numpy(dtype=float), index=release_index)
    values = values[~values.index.duplicated(keep="last")].sort_index()
    return values.reindex(pd.DatetimeIndex(target_index)).ffill(limit=limit)


def tom_window_flag(
    dates: pd.DatetimeIndex,
    *,
    pre_month_end_days: int = 2,
    post_month_start_days: int = 4,
) -> pd.Series:
    """One inside the turn-of-month window, zero otherwise."""
    idx = pd.DatetimeIndex(dates)
    day = idx.day
    days_in_month = idx.days_in_month
    in_window = (day > days_in_month - pre_month_end_days) | (
        day <= post_month_start_days
    )
    return pd.Series(in_window.astype(float), index=idx, dtype=float)


def tom_window_series(
    close: pd.Series,
    *,
    pre_month_end_days: int = 2,
    post_month_start_days: int = 4,
) -> pd.Series:
    """Adapter for ``factors.py``'s ``calendar`` branch: ignores price values
    and returns ``tom_window_flag(pd.DatetimeIndex(close.index), ...)``."""
    return tom_window_flag(
        pd.DatetimeIndex(close.index),
        pre_month_end_days=pre_month_end_days,
        post_month_start_days=post_month_start_days,
    )
