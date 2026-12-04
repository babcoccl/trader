"""Pure weight-computation sleeves for the backtest engine.

``rules_on``, ``funding_downtrend_weights`` and
``regime_composite_weights`` live in ``trader.strategy.sleeves`` so the
backtester and the daily cycle call the exact same function; they are
re-exported here unchanged.
"""

from typing import Any, Literal, cast

import numpy as np
import pandas as pd

from trader.strategy import ensemble, regime, sizing
from trader.strategy.sleeves import (
    _regime_column as _regime_column,
)
from trader.strategy.sleeves import (
    funding_downtrend_weights as funding_downtrend_weights,
)
from trader.strategy.sleeves import (
    regime_composite_weights as _regime_composite_weights,
)
from trader.strategy.sleeves import (
    rules_on as rules_on,
)

BTC = "BTC-USD"

# Deribit's ``interest_8h`` is a rolling 8-hour funding rate;
# ``funding_daily.csv`` stores its daily mean, so the 24-hour funding
# cashflow is ``FUNDING_INTERVALS_PER_DAY * rate``.
FUNDING_INTERVALS_PER_DAY: float = 3.0


def regime_anchor(closes: pd.DataFrame) -> pd.Series:
    """The series regime labels are computed on: BTC-USD when present."""
    return closes["BTC-USD"] if "BTC-USD" in closes.columns else closes.iloc[:, 0]


def cross_sectional_momentum_weights(
    closes: pd.DataFrame,
    vol_target: float = 0.70,
    lookback_days: int = 30,
    top_k: int = 3,
    btc_gate: bool = True,
) -> pd.DataFrame:
    """Top-k risk-adjusted momentum weights per day.

    Score = ``close / close.shift(lookback_days) - 1`` divided by annualized
    vol. Assets with NaN score or non-positive momentum are ineligible. When
    ``btc_gate`` is set and BTC is in the frame, every weight is 0 on days
    BTC trades at or below its 50-day SMA. Selected assets share weight
    equally, scaled by ``min(1, vol_target / vol)``, gross capped at 1.
    """
    if lookback_days <= 0:
        raise ValueError(f"lookback_days must be positive, got {lookback_days}")
    symbols = list(closes.columns)
    rets = closes / closes.shift(lookback_days) - 1.0
    vols = pd.DataFrame(
        {s: sizing.annual_vol(closes[s]) for s in symbols}, index=closes.index
    )
    scores = rets / vols
    scores = scores.where((rets > 0) & scores.notna())

    if btc_gate and BTC in closes.columns:
        btc = closes[BTC]
        gate_ok = btc > btc.rolling(50).mean()
    else:
        gate_ok = pd.Series(True, index=closes.index)

    w = pd.DataFrame(0.0, index=closes.index, columns=symbols)
    for day in closes.index:
        if not gate_ok[day]:
            continue
        row = scores.loc[day].dropna()
        selected = row.nlargest(top_k)
        if selected.empty:
            continue
        share = 1.0 / len(selected)
        for s in selected.index:
            vol = vols.loc[day, s]
            scale = 1.0 if vol == 0 else min(1.0, vol_target / vol)
            w.loc[day, s] = share * scale
        gross = w.loc[day].sum()
        if gross > 1.0:
            w.loc[day] /= gross
    return w


def trend_long_short_fut_weights(
    closes: pd.DataFrame,
    funding: pd.DataFrame | None = None,
    vol_target: float = 0.40,
    short_max_rules: int = 2,
    short_vol_target: float = 0.25,
    veto_neg_funding: bool = True,
    funding_window_days: int = 7,
) -> tuple[pd.DataFrame, pd.Series]:
    """Long trend leg plus a downtrend short leg; returns (weights, funding_cf).

    Long leg is the baseline trend sleeve at ``vol_target``. When the primary
    asset's rule count is at most ``short_max_rules`` — and, with
    ``veto_neg_funding``, the rolling funding mean is non-negative — each
    asset also carries a short of ``min(1, short_vol_target / vol) / n``.
    ``funding_cf`` is the daily funding cashflow of the short leg in
    normalized equity terms (shorts receive funding when it is positive):
    ``-short_weight * funding_rate`` summed over assets.
    """
    symbols = list(closes.columns)
    anchor = regime_anchor(closes)
    on = rules_on(anchor)
    vols = {s: sizing.annual_vol(closes[s]) for s in symbols}

    long_w = pd.DataFrame(index=closes.index, columns=symbols, dtype=float)
    # Full signal/vol histories computed once in O(N), not per day.
    sigs = {s: ensemble.signal(closes[s]) for s in symbols}
    for day in closes.index:
        sig = {s: float(sigs[s][day]) for s in symbols}
        long_w.loc[day] = sizing.target_weights(
            sig, {s: vols[s][day] for s in symbols}, vol_target
        )
    long_w = long_w.fillna(0.0)

    short_w = pd.DataFrame(0.0, index=closes.index, columns=symbols)
    n = len(symbols)
    for s in symbols:
        scale = (short_vol_target / vols[s]).clip(upper=1.0).fillna(0.0)
        short_w[s] = -scale / n
    veto = pd.Series(False, index=closes.index)
    if veto_neg_funding and funding is not None and anchor.name in funding.columns:
        veto = (
            (
                funding[anchor.name].rolling(funding_window_days, min_periods=1).mean()
                < 0
            )
            .reindex(closes.index)
            .fillna(False)
        )
    short_w[(on > short_max_rules) | veto] = 0.0

    funding_cf = pd.Series(0.0, index=closes.index)
    if funding is not None:
        for s in symbols:
            if s in funding.columns:
                funding_cf += -short_w[s] * funding[s].reindex(closes.index).fillna(0.0)

    return (long_w + short_w), funding_cf


def coinbase_premium_weights(
    closes: pd.DataFrame,
    external: pd.DataFrame,
    window: int = 3,
    lookback: int = 30,
    z_entry: float = 1.0,
    z_exit: float = 0.0,
    hold_days: int = 10,
    max_weight: float = 0.25,
    max_abs_premium: float = 0.03,
    regime_filter: str = "all",
    assets: list[str] | None = None,
    min_premium: float | None = None,
) -> pd.DataFrame:
    """Hold ``max_weight`` per asset while the Coinbase premium z-score is high.

    Premium = (Coinbase close - local close) / local close, smoothed over
    ``window`` days and z-scored against a ``lookback``-day rolling mean/std.
    Premiums beyond ``max_abs_premium`` are masked before smoothing so a
    de-peg glitch cannot fire a phantom entry. A day with a missing or
    masked premium can exit a position but never enters one on stale
    smoothed values. Entry needs the BTC-anchored regime allowed by
    ``regime_filter`` (``all``, ``non_uptrend``, ``downtrend``,
    ``not_downtrend`` or ``mixed``), z >= ``z_entry``, no cooldown and,
    when ``min_premium`` is set, a smoothed premium ``sm >= min_premium``
    (e.g. 0.0 blocks entries while Coinbase still trades below local);
    exits fire on a
    disallowed regime, z < ``z_exit``, or ``hold_days`` in position — a
    timeout exit while z is still high starts a cooldown until z resets
    below ``z_entry``, so the sleeve cannot churn the fee right back on.

    ``weights.loc[D]`` is the target decided at close D using only data
    <= D; ``engine.run_weights`` applies it at ``open[D+1]``.
    """
    if window < 1:
        raise ValueError(f"window must be >= 1, got {window}")
    if lookback < 2:
        raise ValueError(f"lookback must be >= 2, got {lookback}")
    if max_abs_premium <= 0:
        raise ValueError(f"max_abs_premium must be positive, got {max_abs_premium}")
    if hold_days < 0:
        raise ValueError(f"hold_days must be >= 0, got {hold_days}")
    if max_weight <= 0:
        raise ValueError(f"max_weight must be positive, got {max_weight}")
    if regime_filter not in (
        "all",
        "non_uptrend",
        "downtrend",
        "not_downtrend",
        "mixed",
    ):
        raise ValueError(f"unknown regime_filter {regime_filter!r}")

    symbols = assets or ["BTC", "ETH"]
    anchor = regime_anchor(closes)
    labels = rules_on(anchor).map(regime.trend)
    if regime_filter == "all":
        eligible = pd.Series(True, index=closes.index)
    elif regime_filter == "non_uptrend":
        eligible = labels.isin(("mixed", "downtrend"))
    elif regime_filter == "downtrend":
        eligible = labels == "downtrend"
    elif regime_filter == "not_downtrend":
        eligible = labels.isin(("uptrend", "mixed"))
    else:
        eligible = labels == "mixed"

    w = pd.DataFrame(0.0, index=closes.index, columns=closes.columns)
    for asset in symbols:
        col = f"{asset}-USD"
        ext_col = f"cb_{asset.lower()}_close"
        if col not in closes.columns or ext_col not in external.columns:
            continue
        cb = external[ext_col].astype(float).reindex(closes.index)
        prem = (cb - closes[col]) / closes[col]
        prem = prem.where(prem.abs() <= max_abs_premium)
        sm = prem.rolling(window, min_periods=1).mean()
        z = (sm - sm.rolling(lookback, min_periods=window).mean()) / sm.rolling(
            lookback, min_periods=2
        ).std()
        z = z.where(prem.notna())

        sm_np = sm.to_numpy()
        in_pos = False
        cooldown = False
        days_held = 0
        loc = cast(int, w.columns.get_loc(col))
        for i, zi in enumerate(z.to_numpy()):
            finite = bool(np.isfinite(zi))
            if in_pos:
                days_held += 1
                timed_out = False
                if not eligible.iloc[i] or (finite and zi < z_exit):
                    in_pos = False
                    days_held = 0
                elif hold_days > 0 and days_held >= hold_days:
                    in_pos = False
                    days_held = 0
                    timed_out = True
                if timed_out and finite and zi >= z_entry:
                    cooldown = True
            else:
                if not finite or zi < z_entry:
                    cooldown = False
                premium_ok = min_premium is None or (
                    np.isfinite(sm_np[i]) and sm_np[i] >= min_premium
                )
                if (
                    eligible.iloc[i]
                    and not cooldown
                    and finite
                    and zi >= z_entry
                    and premium_ok
                ):
                    in_pos = True
                    days_held = 0
            if in_pos:
                w.iat[i, loc] = max_weight
    return w


def vol_vrp_entry_signal(
    closes: pd.DataFrame,
    dvol: pd.DataFrame,
    *,
    symbol: str = "BTC-USD",
    allowed_regimes: tuple[str, ...] = ("mixed",),
    min_dvol: float = 0.45,
    min_dvol_pct: float | None = 0.50,
    dvol_pct_lookback: int = 252,
    max_vol_term_ratio: float | None = None,
    rv_short: int = 14,
    rv_long: int = 60,
) -> pd.Series:
    """Causal elevated-IV entry gate for defined-risk short-vol cycles.

    The value at close ``D`` uses only data through ``D``; the options
    engine shifts it one more day before opening a cycle.
    """
    labels = rules_on(regime_anchor(closes)).map(regime.trend)
    ok = labels.isin(allowed_regimes)
    dvol_col = dvol[f"{symbol}_dvol_close"].reindex(closes.index).astype(float)
    ok &= dvol_col >= min_dvol
    if min_dvol_pct is not None:
        pct = dvol_col.rolling(dvol_pct_lookback, min_periods=30).rank(pct=True)
        ok &= pct >= min_dvol_pct
    if max_vol_term_ratio is not None:
        close = closes[symbol].astype(float)
        rets = close.pct_change()
        rv_s = rets.rolling(rv_short).std() * float(np.sqrt(365.0))
        rv_l = rets.rolling(rv_long).std() * float(np.sqrt(365.0))
        ok &= (rv_s / rv_l) < max_vol_term_ratio
    return ok.fillna(False).astype(bool)


def vol_vrp_regime_structure(
    closes: pd.DataFrame,
    *,
    uptrend_structure: str = "put_credit",
    mixed_structure: str = "iron_condor",
) -> pd.Series:
    """Unshifted daily option structure mapped from BTC-anchored trend regime.
    ``uptrend`` -> ``uptrend_structure``, ``mixed`` -> ``mixed_structure``,
    ``downtrend`` -> None. Engine shifts by 1 for strict causality.
    """
    labels = rules_on(regime_anchor(closes)).map(regime.trend)
    out = pd.Series(None, index=closes.index, dtype=object)
    out[labels == "uptrend"] = uptrend_structure.strip()
    out[labels == "mixed"] = mixed_structure.strip()
    return out


def vol_funding_call_debit_signal(
    closes: pd.DataFrame,
    funding: pd.DataFrame,
    *,
    symbol: str = "ETH-USD",
    allowed_regimes: tuple[str, ...] = ("downtrend",),
    funding_short: int = 3,
    funding_lookback: int = 30,
    max_funding_z: float = -1.5,
) -> pd.Series:
    """Causal downtrend + extreme negative funding gate for call debit spreads."""
    labels = rules_on(regime_anchor(closes)).map(regime.trend)
    ok = labels.isin(allowed_regimes)
    if symbol not in funding.columns:
        return pd.Series(False, index=closes.index, dtype=bool)
    f = funding[symbol].reindex(closes.index).astype(float)
    z = (
        f.rolling(funding_short, min_periods=1).mean()
        - f.rolling(funding_lookback, min_periods=funding_short).mean()
    ) / f.rolling(funding_lookback, min_periods=2).std()
    ok &= z <= max_funding_z
    return ok.fillna(False).astype(bool)


def vol_cheap_strangle_signal(
    closes: pd.DataFrame,
    dvol: pd.DataFrame,
    *,
    symbol: str = "BTC-USD",
    allowed_regimes: tuple[str, ...] = ("mixed",),
    max_dvol: float = 0.60,
    max_dvol_pct: float = 0.25,
    dvol_pct_lookback: int = 252,
) -> pd.Series:
    """Causal cheap-IV gate for long strangles (complement to vol_vrp_condor)."""
    labels = rules_on(regime_anchor(closes)).map(regime.trend)
    ok = labels.isin(allowed_regimes)
    dvol_col = dvol[f"{symbol}_dvol_close"].reindex(closes.index).astype(float)
    pct = dvol_col.rolling(dvol_pct_lookback, min_periods=30).rank(pct=True)
    ok &= (dvol_col <= max_dvol) & (pct <= max_dvol_pct)
    return ok.fillna(False).astype(bool)


def regime_composite_weights(
    closes: pd.DataFrame,
    funding: pd.DataFrame | None = None,
    rule_set: str = "50_200",
    vol_target: float = 0.40,
    mixed_mode: str = "dip",
    downtrend_mode: str = "funding",
    dip_z: float = 2.0,
    dip_hold_days: int = 5,
    dip_weight: float = 0.25,
    regime_symbol: str = "BTC",
    external: pd.DataFrame | None = None,
    premium_window: int = 3,
    premium_lookback: int = 30,
    premium_z_entry: float = 1.0,
    premium_z_exit: float = 0.0,
    premium_hold_days: int = 10,
    premium_weight: float = 0.25,
    premium_min: float | None = 0.0,
    premium_assets: list[str] | None = None,
) -> pd.DataFrame:
    """``trader.strategy.sleeves.regime_composite_weights`` plus
    ``mixed_mode="premium"``: on mixed-regime days the sleeve holds the
    Coinbase-premium position (``coinbase_premium_weights`` with
    ``regime_filter="mixed"``) instead of dip-buys, trend or cash.
    ``premium_assets`` defaults to every asset in ``closes``.
    """
    if mixed_mode != "premium":
        return _regime_composite_weights(
            closes,
            funding,
            rule_set=rule_set,
            vol_target=vol_target,
            mixed_mode=mixed_mode,
            downtrend_mode=downtrend_mode,
            dip_z=dip_z,
            dip_hold_days=dip_hold_days,
            dip_weight=dip_weight,
            regime_symbol=regime_symbol,
        )
    if external is None:
        raise ValueError("external_factors required for mixed_mode='premium'")
    w = _regime_composite_weights(
        closes,
        funding,
        rule_set=rule_set,
        vol_target=vol_target,
        mixed_mode="cash",
        downtrend_mode=downtrend_mode,
        dip_z=dip_z,
        dip_hold_days=dip_hold_days,
        dip_weight=dip_weight,
        regime_symbol=regime_symbol,
    )
    pw = coinbase_premium_weights(
        closes,
        external,
        window=premium_window,
        lookback=premium_lookback,
        z_entry=premium_z_entry,
        z_exit=premium_z_exit,
        hold_days=premium_hold_days,
        max_weight=premium_weight,
        min_premium=premium_min,
        regime_filter="mixed",
        assets=premium_assets
        or [c.split("-")[0].split("/")[0] for c in closes.columns],
    )
    # The composite's mixed days can differ from the premium leg's own
    # labels when rule_set="20_100": mask to the composite's regimes so
    # weight lands only on rows the composite calls mixed (flat in cash
    # mode), never on uptrend/downtrend rows.
    sma_periods = (50, 100, 200) if rule_set == "50_200" else (20, 50, 100)
    on = rules_on(closes[_regime_column(closes, regime_symbol)], sma_periods)
    pw.loc[on.map(regime.trend) != "mixed"] = 0.0
    w = w + pw
    gross = w.sum(axis=1)
    w.loc[gross > 1.0] = w.loc[gross > 1.0].div(gross.loc[gross > 1.0], axis=0)
    return w


def session_flow_signal(
    closes: pd.DataFrame,
    external: pd.DataFrame,
    *,
    mode: Literal["unconditional_long", "premium_cond", "etf_flow_cond"] = (
        "premium_cond"
    ),
    z_threshold: float = 0.5,
    allow_short: bool = True,
    regime_filter: str = "all",
) -> pd.DataFrame:
    """Daily signed US-session target weights in {-1, 0, +1} per symbol.

    Pure and causal: row ``D`` uses only data ``<= D``; the intraday engine
    applies ``shift(1)`` so day ``D``'s session reads strictly ``<= D-1``.
    ``premium_cond`` longs when the Coinbase premium z-score (3d smoothed,
    30d window — the ``coinbase_premium_z`` factor formula, inlined to keep
    this module import-free of ``factors``) reaches ``z_threshold`` and
    shorts its mirror when ``allow_short``; ``etf_flow_cond`` does the same
    on the 5d ETF flow streak z-score; ``unconditional_long`` is +1 on
    every regime-eligible day. ``regime_filter`` is one of ``all``,
    ``uptrend``, ``mixed``, ``downtrend``, ``non_uptrend``.
    """
    if mode not in ("unconditional_long", "premium_cond", "etf_flow_cond"):
        raise ValueError(f"unknown mode {mode!r}")
    allowed = {
        "all": ("uptrend", "mixed", "downtrend"),
        "uptrend": ("uptrend",),
        "mixed": ("mixed",),
        "downtrend": ("downtrend",),
        "non_uptrend": ("mixed", "downtrend"),
    }
    if regime_filter not in allowed:
        raise ValueError(f"unknown regime_filter {regime_filter!r}")

    labels = rules_on(regime_anchor(closes)).map(regime.trend)
    eligible = labels.isin(allowed[regime_filter])

    w = pd.DataFrame(0.0, index=closes.index, columns=closes.columns)
    for col in closes.columns:
        base = col.split("-")[0].lower()
        if mode == "unconditional_long":
            z = pd.Series(np.nan, index=closes.index)
        elif mode == "premium_cond":
            ext_col = f"cb_{base}_close"
            if ext_col not in external.columns:
                continue
            prem = (external[ext_col].astype(float) - closes[col]) / closes[col]
            sm = prem.rolling(3, min_periods=1).mean()
            z = (sm - sm.rolling(30, min_periods=3).mean()) / sm.rolling(
                30, min_periods=2
            ).std()
        else:
            ext_col = f"{base}_etf_flow_musd"
            if ext_col not in external.columns:
                continue
            ext = external[ext_col].astype(float)
            first = ext.first_valid_index()
            if first is None:
                continue
            flow = ext.fillna(0.0)
            flow[flow.index < first] = np.nan
            z = (
                flow.rolling(5, min_periods=1).sum()
                / flow.rolling(30, min_periods=5).std()
            )
        z = z.reindex(closes.index)
        sig = pd.Series(0.0, index=closes.index)
        sig[z >= z_threshold] = 1.0
        if allow_short:
            sig[z <= -z_threshold] = -1.0
        if mode == "unconditional_long":
            sig[:] = 1.0
        w[col] = sig
    w[~eligible] = 0.0
    return w


# Preset metadata exposed to the API/UI: default params plus UI bounds.
# ``requires`` names the extra datasets a preset needs beyond daily OHLCV.
CANDIDATE_PRESETS: dict[str, dict[str, Any]] = {
    "funding_downtrend": {
        "label": "Funding downtrend carry (spot)",
        "kind": "daily",
        "requires": ["funding"],
        "defaults": {
            "max_rules": 2,
            "funding_window_days": 7,
            "funding_threshold": 0.0,
            "funding_zscore": None,
            "funding_zscore_lookback": 30,
            "max_weight": 0.25,
            "assets": ["BTC", "ETH"],
        },
        "bounds": {
            "max_rules": [0, 9],
            "funding_window_days": [1, 3, 7],
            "max_weight": [0.0, 1.0],
        },
    },
    "regime_composite": {
        "label": "Regime composite H/H+ (spot)",
        "kind": "daily",
        "requires": ["funding"],
        "defaults": {
            "rule_set": "50_200",
            "rebalance_band": 0.20,
            "vol_target": 0.40,
            "mixed_mode": "dip",
            "downtrend_mode": "funding",
            "dip_z": 2.0,
            "dip_hold_days": 5,
            "dip_weight": 0.25,
            "idle_cash_apy": 0.0,
            "premium_window": 3,
            "premium_lookback": 30,
            "premium_z_entry": 1.0,
            "premium_z_exit": 0.0,
            "premium_hold_days": 10,
            "premium_weight": 0.25,
            "premium_min": 0.0,
            "premium_assets": None,
        },
        "bounds": {
            "rule_set": ["50_200", "20_100"],
            "rebalance_band": [0.05, 0.20],
            "mixed_mode": ["trend", "dip", "cash", "premium"],
            "downtrend_mode": ["cash", "funding"],
            "idle_cash_apy": [0.0, 0.05],
        },
    },
    "intraday_flush_mr": {
        "label": "Intraday flush mean-reversion (spot)",
        "kind": "intraday",
        "requires": ["intraday"],
        "defaults": {
            "bar_tf": "4h",
            "atr_period": 14,
            "entry_atr_mult": 2.5,
            "target_atr_mult": 1.0,
            "max_hold_hours": 24,
            "crash_veto_24h": -0.12,
            "max_weight": 0.25,
            "trade_through_bps": 5.0,
        },
        "bounds": {
            "bar_tf": ["1h", "4h"],
            "entry_atr_mult": [2.0, 3.0],
            "max_hold_hours": [24, 48],
        },
    },
    "intraday_flush_perp": {
        "label": "Intraday flush/squeeze mean-reversion (perp)",
        "kind": "intraday",
        "requires": ["intraday", "funding"],
        "default_fee_tier": "adv2_fut",
        "defaults": {
            "bar_tf": "4h",
            "atr_period": 14,
            "entry_atr_mult": 2.5,
            "target_atr_mult": 1.0,
            "stop_atr_mult": 2.0,
            "max_hold_hours": 24,
            "crash_veto_24h": -0.12,
            "pump_veto_24h": 0.12,
            "max_weight": 0.25,
            "trade_through_bps": 5.0,
            "allow_short": True,
            "regime_filter": "all",
        },
        "bounds": {
            "bar_tf": ["1h", "4h"],
            "entry_atr_mult": [2.0, 3.0],
            "stop_atr_mult": [1.0, 4.0],
            "max_hold_hours": [24, 48],
            "regime_filter": ["all", "non_uptrend", "mixed", "downtrend"],
        },
    },
    "intraday_vol_breakout_perp": {
        "label": "Intraday 4h vol-expansion breakout (perp)",
        "kind": "intraday",
        "requires": ["intraday", "funding"],
        "default_fee_tier": "adv2_fut",
        "default_execution_mode": "taker",
        "defaults": {
            "bar_tf": "4h",
            "entry_mode": "intrabar_stop",
            "exit_mode": "fixed_tp",
            "allow_short": True,
            "atr_period": 14,
            "entry_atr_mult": 2.5,
            "target_atr_mult": 2.0,
            "stop_atr_mult": 1.0,
            "trail_atr_mult": 1.5,
            "max_hold_hours": 24,
            "max_weight": 0.25,
            "risk_per_trade": None,
            "entry_slippage_bps": 5.0,
            "regime_filter": "all",
        },
        "bounds": {
            "bar_tf": ["1h", "4h"],
            "entry_mode": ["intrabar_stop", "close_confirm"],
            "exit_mode": ["fixed_tp", "trailing_stop"],
            "entry_atr_mult": [2.0, 3.0],
            "target_atr_mult": [1.0, 4.0],
            "stop_atr_mult": [0.5, 2.5],
            "trail_atr_mult": [0.5, 4.0],
            "max_hold_hours": [24, 72],
            "regime_filter": ["all", "non_uptrend", "mixed", "downtrend"],
        },
    },
    "intraday_session_flow": {
        "label": "US session-flow / ETF-window (perp)",
        "kind": "intraday",
        "requires": ["intraday", "external_factors"],
        "default_fee_tier": "adv2_fut",
        "default_execution_mode": "taker",
        "defaults": {
            "mode": "premium_cond",
            "z_threshold": 0.5,
            "allow_short": True,
            "regime_filter": "all",
            "entry_hour_utc": 13,
            "exit_hour_utc": 21,
            "max_weight": 0.50,
            "weekdays_only": True,
        },
        "bounds": {
            "mode": ["unconditional_long", "premium_cond", "etf_flow_cond"],
            "z_threshold": [0.0, 3.0],
            "regime_filter": [
                "all",
                "uptrend",
                "mixed",
                "downtrend",
                "non_uptrend",
            ],
            "entry_hour_utc": [0, 23],
            "exit_hour_utc": [1, 24],
            "max_weight": [0.0, 1.0],
        },
    },
    "coinbase_premium": {
        "label": "Coinbase premium flow (spot)",
        "kind": "daily",
        "requires": ["external_factors"],
        "defaults": {
            "window": 3,
            "lookback": 30,
            "z_entry": 1.0,
            "z_exit": 0.0,
            "hold_days": 10,
            "max_weight": 0.25,
            "max_abs_premium": 0.03,
            "regime_filter": "all",
            "min_premium": None,
            "assets": ["BTC", "ETH"],
            "rebalance_band": 0.15,
        },
        "bounds": {
            "window": [1, 7],
            "lookback": [20, 60],
            "z_entry": [0.0, 3.0],
            "z_exit": [-2.0, 1.5],
            "hold_days": [0, 30],
            "max_weight": [0.05, 0.50],
            "max_abs_premium": [0.005, 0.10],
            "min_premium": [-0.01, 0.01],
        },
    },
    "trend_long_short_fut": {
        "label": "Trend long/short (perp futures)",
        "kind": "daily",
        "requires": ["funding"],
        "defaults": {
            "vol_target": 0.40,
            "rebalance_band": 0.20,
            "short_max_rules": 2,
            "short_vol_target": 0.25,
            "veto_neg_funding": True,
            "include_funding_pnl": True,
        },
        "bounds": {
            "short_max_rules": [0, 9],
            "short_vol_target": [0.25, 0.40],
        },
        "default_fee_tier": "adv2_fut",
    },
    "vol_vrp_condor": {
        "label": "Regime-gated VRP iron condor (options)",
        "kind": "options",
        "requires": ["intraday", "vol_index"],
        "defaults": {
            "structure": "iron_condor",
            "dte_days": 7,
            "short_delta": 0.20,
            "wing_delta": 0.10,
            "max_loss_pct": 0.02,
            "take_profit_pct": 0.50,
            "allowed_regimes": "mixed",
            "min_dvol": 0.45,
            "min_dvol_pct": 0.50,
            "dvol_pct_lookback": 252,
            "max_vol_term_ratio": None,
            "spread_pct": 0.06,
            "collateral_apy": 0.0,
            "macro_veto_pre_days": None,
            "macro_veto_post_days": 0,
        },
        "bounds": {
            "structure": ["iron_condor", "put_credit", "call_credit"],
            "dte_days": [7, 14],
            "short_delta": [0.15, 0.30],
            "wing_delta": [0.05, 0.15],
            "max_loss_pct": [0.01, 0.05],
            "min_dvol": [0.25, 0.70],
            "min_dvol_pct": [0.0, 0.90],
            "dvol_pct_lookback": [60, 504],
            "max_vol_term_ratio": [0.90, 1.50],
            "collateral_apy": [0.0, 0.05],
            "macro_veto_pre_days": [0, 2],
            "macro_veto_post_days": [0, 2],
        },
    },
    "vol_vrp_regime_options": {
        "label": "Regime-matched VRP options (put credit / iron condor)",
        "kind": "options",
        "requires": ["intraday", "vol_index"],
        "defaults": {
            "uptrend_structure": "put_credit",
            "mixed_structure": "iron_condor",
            "allowed_regimes": "uptrend,mixed",
            "dte_days": 7,
            "short_delta": 0.20,
            "wing_delta": 0.10,
            "max_loss_pct": 0.05,
            "take_profit_pct": 0.50,
            "min_dvol": 0.45,
            "min_dvol_pct": 0.50,
            "dvol_pct_lookback": 252,
            "max_vol_term_ratio": None,
            "spread_pct": 0.06,
            "collateral_apy": 0.04,
            "macro_veto_pre_days": None,
            "macro_veto_post_days": 0,
        },
        "bounds": {
            "uptrend_structure": ["put_credit", "iron_condor", "call_credit"],
            "mixed_structure": ["iron_condor", "put_credit", "call_credit"],
            "dte_days": [7, 14],
            "short_delta": [0.15, 0.30],
            "wing_delta": [0.05, 0.15],
            "max_loss_pct": [0.01, 0.05],
            "min_dvol": [0.25, 0.70],
            "min_dvol_pct": [0.0, 0.90],
            "dvol_pct_lookback": [60, 504],
            "max_vol_term_ratio": [0.90, 1.50],
            "collateral_apy": [0.0, 0.05],
            "macro_veto_pre_days": [0, 2],
            "macro_veto_post_days": [0, 2],
        },
    },
    "vol_funding_call_debit": {
        "label": "Downtrend negative-funding call debit (options)",
        "kind": "options",
        "requires": ["intraday", "vol_index", "funding"],
        "defaults": {
            "structure": "call_debit",
            "dte_days": 7,
            "short_delta": 0.35,
            "wing_delta": 0.15,
            "max_loss_pct": 0.02,
            "take_profit_pct": 1.0,
            "allowed_regimes": "downtrend",
            "funding_short": 3,
            "funding_lookback": 30,
            "max_funding_z": -1.5,
            "spread_pct": 0.06,
            "collateral_apy": 0.0,
        },
        "bounds": {
            "structure": ["call_debit", "put_debit", "long_strangle"],
            "dte_days": [7, 14],
            "short_delta": [0.20, 0.50],
            "wing_delta": [0.05, 0.25],
            "max_loss_pct": [0.01, 0.05],
            "max_funding_z": [-3.0, 0.0],
            "collateral_apy": [0.0, 0.05],
        },
    },
    "vol_cheap_strangle": {
        "label": "Mixed-regime cheap-IV long strangle (options)",
        "kind": "options",
        "requires": ["intraday", "vol_index"],
        "defaults": {
            "structure": "long_strangle",
            "dte_days": 14,
            "short_delta": 0.25,
            "wing_delta": 0.10,
            "max_loss_pct": 0.02,
            "take_profit_pct": 1.0,
            "allowed_regimes": "mixed",
            "max_dvol": 0.60,
            "max_dvol_pct": 0.25,
            "dvol_pct_lookback": 252,
            "spread_pct": 0.06,
            "collateral_apy": 0.0,
        },
        "bounds": {
            "structure": ["long_strangle", "call_debit", "put_debit"],
            "dte_days": [7, 21],
            "short_delta": [0.15, 0.40],
            "max_loss_pct": [0.01, 0.05],
            "max_dvol": [0.35, 1.00],
            "max_dvol_pct": [0.10, 0.50],
            "collateral_apy": [0.0, 0.05],
        },
    },
}
