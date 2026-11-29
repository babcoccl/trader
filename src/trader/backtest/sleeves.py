"""Pure weight-computation sleeves for the backtest engine.

``rules_on``, ``funding_downtrend_weights`` and
``regime_composite_weights`` live in ``trader.strategy.sleeves`` so the
backtester and the daily cycle call the exact same function; they are
re-exported here unchanged.
"""

from typing import Any

import pandas as pd

from trader.strategy import ensemble, sizing
from trader.strategy.sleeves import (
    funding_downtrend_weights as funding_downtrend_weights,
)
from trader.strategy.sleeves import (
    regime_composite_weights as regime_composite_weights,
)
from trader.strategy.sleeves import (
    rules_on as rules_on,
)

BTC = "BTC-USD"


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
    btc = symbols[0]
    on = rules_on(closes[btc])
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
    if veto_neg_funding and funding is not None and btc in funding.columns:
        veto = (
            (funding[btc].rolling(funding_window_days, min_periods=1).mean() < 0)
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
        },
        "bounds": {
            "rule_set": ["50_200", "20_100"],
            "rebalance_band": [0.05, 0.20],
            "mixed_mode": ["trend", "dip", "cash"],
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
}
