"""Tier 1 volatility/surface/macro factors for the Factor Board.

Strictly causal, non-OHLC-indicator inputs: Barndorff-Nielsen & Shephard
realized variance vs. Bipower Variation jump share from 1h bars, daily
range-volatility spike from OHLC, real OPRA ``IBIT`` 25-delta skew and
ATM term-structure slope, and scheduled macro-event window flags.
"""

import math

import numpy as np
import pandas as pd


def daily_bipower_jump_ratio(bars: pd.DataFrame, window: int = 3) -> pd.Series:
    """Daily jump share of realized variance, smoothed over ``window`` days.

    ``bars`` has a ``close`` column and a UTC ``DatetimeIndex`` of 1h bars.
    For each UTC calendar day with ``m >= 12`` hourly log returns:
    ``rv = sum(r^2)``, ``bv = (pi/2) * (m/(m-1)) * sum(|r_t| * |r_{t-1}|)``,
    ``jump_ratio = max(0, rv - bv) / rv``. Days with fewer returns are
    omitted. The runner applies ``.shift(1)`` for strict causality.
    """
    close = bars["close"].astype(float)
    ratio = close / close.shift(1)
    r = pd.Series(np.log(ratio.to_numpy(dtype=float)), index=ratio.index)
    r = r.loc[np.isfinite(r.to_numpy(dtype=float))]
    if r.empty:
        return pd.Series(dtype=float)
    day_index = pd.DatetimeIndex(r.index).normalize()
    grouped = r.groupby(day_index)
    days: dict[pd.Timestamp, float] = {}
    for day, vals_s in grouped:
        vals = vals_s.to_numpy(dtype=float)
        m = len(vals)
        if m < 12:
            continue
        rv = float(np.sum(vals**2))
        bv = float(
            (math.pi / 2.0)
            * (m / (m - 1))
            * np.sum(np.abs(vals[1:]) * np.abs(vals[:-1]))
        )
        days[pd.Timestamp(day)] = max(0.0, rv - bv) / rv if rv > 1e-12 else 0.0
    daily_jr = pd.Series(days, dtype=float).sort_index()
    return daily_jr.rolling(window, min_periods=1).mean()


def daily_range_vol_spike(
    highs: pd.Series, lows: pd.Series, closes: pd.Series, window: int = 20
) -> pd.Series:
    """True range relative to its trailing ``window``-day mean.

    ``tr = max(|high - low|, |high - prev_close|, |low - prev_close|)``;
    the spike is ``tr / rolling_mean(tr, window)``. The runner applies
    ``.shift(1)`` for strict causality.
    """
    prev = closes.shift(1)
    tr = pd.concat(
        [(highs - lows).abs(), (highs - prev).abs(), (lows - prev).abs()], axis=1
    ).max(axis=1)
    denom = tr.rolling(window, min_periods=window).mean()
    return tr / denom.replace(0.0, np.nan)


def _valid_quotes(chain: pd.DataFrame) -> pd.DataFrame:
    q = chain.copy()
    mask = (
        (q["bid"] > 0)
        & (q["ask"] >= q["bid"])
        & (q["iv"] >= 0.05)
        & (q["iv"] <= 5.0)
        & np.isfinite(q["delta"].astype(float))
    )
    return q.loc[mask]


def _pick_expiry(day: pd.DataFrame, lo: int, hi: int) -> pd.DataFrame:
    """Rows of the nearest expiry whose DTE falls in ``[lo, hi]``."""
    expiries = sorted(day.loc[(day["dte"] >= lo) & (day["dte"] <= hi), "dte"].unique())
    if not expiries:
        return day.iloc[0:0]
    rows: pd.DataFrame = day.loc[day["dte"] == expiries[0]]
    return rows


def _nearest_delta(rows: pd.DataFrame, target: float, lo: float, hi: float) -> float:
    """IV of the row in the delta band closest to ``target``; NaN if none."""
    band = rows.loc[(rows["delta"] >= lo) & (rows["delta"] <= hi)]
    if band.empty:
        return float("nan")
    deltas = band["delta"].to_numpy(dtype=float)
    ivs = band["iv"].to_numpy(dtype=float)
    pos = int(np.argmin(np.abs(deltas - target)))
    return float(ivs[pos])


def _atm_iv(expiry_rows: pd.DataFrame) -> float:
    """Mean of the call/put IVs nearest 50-delta; whichever side exists."""
    call_iv = _nearest_delta(
        expiry_rows.loc[expiry_rows["side"] == "call"], 0.50, 0.35, 0.65
    )
    put_iv = _nearest_delta(
        expiry_rows.loc[expiry_rows["side"] == "put"], -0.50, -0.65, -0.35
    )
    parts = [v for v in (call_iv, put_iv) if np.isfinite(v)]
    if not parts:
        return float("nan")
    return float(np.mean(parts))


def ibit_surface_metrics(chain: pd.DataFrame) -> pd.DataFrame:
    """Per-date ``ibit_rr25`` and ``ibit_iv_slope`` from an OPRA option chain.

    ``chain`` columns: ``date, expiry, side, strike, bid, ask, delta, iv,
    spot``. ``ibit_rr25`` = 25-delta put IV minus 25-delta call IV at the
    nearest expiry with 5..14 DTE (fallback 3..21). ``ibit_iv_slope`` =
    front (5..14 DTE) ATM IV minus back (21..45 DTE) ATM IV; positive is
    an inverted term structure.
    """
    q = _valid_quotes(chain)
    q["dte"] = (q["expiry"] - q["date"]).dt.days
    rows: dict[pd.Timestamp, dict[str, float]] = {}
    for date in sorted(q["date"].unique()):
        day = q.loc[q["date"] == date]
        front = _pick_expiry(day, 5, 14)
        if front.empty:
            front = _pick_expiry(day, 3, 21)
        if front.empty:
            rr25 = float("nan")
        else:
            put_iv = _nearest_delta(
                front.loc[front["side"] == "put"], -0.25, -0.40, -0.10
            )
            call_iv = _nearest_delta(
                front.loc[front["side"] == "call"], 0.25, 0.10, 0.40
            )
            rr25 = (
                put_iv - call_iv
                if np.isfinite(put_iv) and np.isfinite(call_iv)
                else float("nan")
            )
        # The 3..21 DTE fallback applies to the skew leg only; the slope
        # requires a true front expiry or no front-vs-back pair exists.
        slope_front = _pick_expiry(day, 5, 14)
        front_atm = _atm_iv(slope_front) if not slope_front.empty else float("nan")
        back = _pick_expiry(day, 21, 45)
        back_atm = _atm_iv(back) if not back.empty else float("nan")
        slope = (
            front_atm - back_atm
            if np.isfinite(front_atm) and np.isfinite(back_atm)
            else float("nan")
        )
        rows[pd.Timestamp(date)] = {"ibit_rr25": rr25, "ibit_iv_slope": slope}
    out = pd.DataFrame.from_dict(
        rows, orient="index", columns=["ibit_rr25", "ibit_iv_slope"]
    )
    out.index = pd.DatetimeIndex(out.index)
    return out.sort_index()


def macro_event_flag(
    dates: pd.DatetimeIndex,
    events: pd.DataFrame,
    pre_days: int = 0,
    post_days: int = 0,
) -> pd.Series:
    """1.0 on scheduled event days (plus ``pre``/``post`` padding), else 0.0.

    Events are scheduled macro dates (FOMC/CPI/NFP) known in advance, so
    the flag is causal without an extra shift.
    """
    event_days = pd.DatetimeIndex(events["date"]).normalize().unique()
    expanded = {
        d + pd.Timedelta(days=offset)
        for d in event_days
        for offset in range(-pre_days, post_days + 1)
    }
    normalized = pd.DatetimeIndex(dates).normalize()
    return pd.Series(
        [1.0 if d in expanded else 0.0 for d in normalized],
        index=dates,
        dtype=float,
    )


def apply_macro_entry_veto(
    signal: pd.Series,
    events: pd.DataFrame,
    *,
    pre_days: int = 0,
    post_days: int = 0,
) -> pd.Series:
    """Mask out unshifted daily option entry signals whose next-day opening
    falls inside ``[event - pre_days, event + post_days]``.

    ``options_engine.run_defined_risk_options`` shifts ``entry_signal`` by
    +1 calendar day (so decision day ``D - 1`` opens on US session ``D``).
    Because scheduled FOMC/CPI/NFP calendars are published months in
    advance, mapping blocked entry days ``D`` back onto decision day
    ``D - 1`` via ``shift(-1, fill_value=False)`` is strictly causal.
    """
    if pre_days < 0 or post_days < 0:
        raise ValueError("pre_days and post_days must be non-negative")
    entry_blocked = (
        macro_event_flag(
            pd.DatetimeIndex(signal.index),
            events,
            pre_days=pre_days,
            post_days=post_days,
        )
        > 0.5
    )
    decision_blocked = entry_blocked.shift(-1, fill_value=False).astype(bool)
    return (signal.fillna(False).astype(bool) & (~decision_blocked)).astype(bool)
