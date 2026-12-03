"""Sleeve selector (spec G2).

The daily cycle gets its target from a selector that adds up the sleeves
allowed to trade in each asset's regime. The registry holds exactly one
sleeve that trades — the trend sleeve, allowed in every regime — so every
target is the same number as before. Later specs add sleeves to the
registry in shadow mode; no setting, variable or route can change it.
"""

import math
from dataclasses import dataclass
from typing import Literal

import pandas as pd

from trader.strategy import ensemble, regime, rules, sizing
from trader.strategy.regime import Regime

ALL_TRENDS: frozenset[str] = frozenset({"uptrend", "mixed", "downtrend"})


@dataclass(frozen=True)
class SleeveSpec:
    name: str  # "trend"
    title: str  # "Trend rules"
    mode: Literal["active", "shadow"]
    trends: frozenset[str]  # trend states in which it may hold a position
    needs_sideways: bool  # True: also needs regime.sideways is True
    max_weight: float  # most it may hold in one asset, fraction of the account


SLEEVES: tuple[SleeveSpec, ...] = (
    SleeveSpec("trend", "Trend rules", "active", ALL_TRENDS, False, 1.0),
    # Spec G3: shadow mode — records a hypothetical book, never trades.
    SleeveSpec(
        "dip",
        "Dip-buying in a mixed regime",
        "shadow",
        frozenset({"mixed"}),
        False,
        0.25,
    ),
    # Spec G4: shadow mode — records a hypothetical book, never trades.
    SleeveSpec(
        "funding",
        "Negative funding while the trend is off",
        "shadow",
        frozenset({"downtrend"}),
        False,
        0.25,
    ),
    # Spec G5: shadow mode — records a hypothetical book, never trades.
    SleeveSpec(
        "grid",
        "Grid while the market reads sideways",
        "shadow",
        ALL_TRENDS,
        True,
        0.5,
    ),
    # Spec P3.3: shadow mode — records hypothetical IBIT/BTC iron condors, never trades.
    SleeveSpec(
        "vrp_condor",
        "IBIT/BTC VRP iron condor in mixed high-DVOL",
        "shadow",
        frozenset({"mixed"}),
        False,
        0.05,
    ),
    # Spec P4.2b: shadow mode — regime-matched VRP options, never trades.
    SleeveSpec(
        "vrp_regime_options",
        "IBIT/BTC regime-matched VRP options (put credit up, condor mixed)",
        "shadow",
        frozenset({"uptrend", "mixed"}),
        False,
        0.05,
    ),
)


@dataclass(frozen=True)
class SleevePart:
    name: str
    allowed: bool
    proposed: float
    weight: float


@dataclass(frozen=True)
class Combined:
    weights: dict[str, float]  # symbol -> target weight
    parts: dict[str, list[SleevePart]]  # symbol -> one entry per active sleeve


def get(name: str) -> SleeveSpec:
    """The registry entry named ``name``; ``KeyError`` when absent."""
    for spec in SLEEVES:
        if spec.name == name:
            return spec
    raise KeyError(name)


def active() -> tuple[SleeveSpec, ...]:
    """The sleeves that trade (mode ``active``), in registry order."""
    return tuple(spec for spec in SLEEVES if spec.mode == "active")


def allowed(spec: SleeveSpec, regime: Regime | None) -> bool:
    """May ``spec`` hold a position in ``regime``?

    With no regime, True only for a sleeve allowed in every trend with no
    sideways requirement: an unknown regime never blocks the trend sleeve.
    """
    if regime is None:
        return spec.trends == ALL_TRENDS and not spec.needs_sideways
    if spec.needs_sideways and regime.sideways is not True:
        return False
    return regime.trend in spec.trends


def combine(
    proposals: dict[str, dict[str, float]],  # sleeve name -> symbol -> weight
    regimes: dict[str, Regime | None],  # symbol -> regime
) -> Combined:
    """Sum the active sleeves' proposals into per-symbol target weights.

    ``ValueError`` when ``proposals`` names a sleeve not in ``SLEEVES`` or
    a shadow sleeve, or when an active sleeve is missing. A symbol's
    weight is the sum of its sleeves' allowed, capped weights; totals
    above 1.0 are scaled down so nothing is short or leveraged.
    """
    known = {spec.name for spec in SLEEVES}
    for name in proposals:
        if name not in known:
            raise ValueError(f"unknown sleeve {name!r}")
        if get(name).mode != "active":
            raise ValueError(f"sleeve {name!r} does not trade (mode shadow)")
    missing = [spec.name for spec in active() if spec.name not in proposals]
    if missing:
        raise ValueError(f"no proposal for active sleeve(s): {', '.join(missing)}")

    weights: dict[str, float] = {}
    parts: dict[str, list[SleevePart]] = {}
    for symbol, rg in regimes.items():
        total = 0.0
        rows: list[SleevePart] = []
        for spec in active():
            proposed = proposals[spec.name].get(symbol, 0.0)
            ok = allowed(spec, rg)
            if not ok or math.isnan(proposed) or proposed < 0:
                weight = 0.0
            else:
                weight = min(proposed, spec.max_weight)
            rows.append(
                SleevePart(name=spec.name, allowed=ok, proposed=proposed, weight=weight)
            )
            total += weight
        weights[symbol] = total
        parts[symbol] = rows

    gross = sum(weights.values())
    if gross > 1.0 + 1e-12:
        weights = {symbol: w / gross for symbol, w in weights.items()}
        parts = {
            symbol: [
                SleevePart(
                    name=p.name,
                    allowed=p.allowed,
                    proposed=p.proposed,
                    weight=p.weight / gross,
                )
                for p in rows
            ]
            for symbol, rows in parts.items()
        }
    return Combined(weights=weights, parts=parts)


# Canonical regime-composite weights, shared by the backtester and the
# daily cycle so the two can never drift. ``backtest.sleeves`` re-exports
# these for backwards compatibility.


def rules_on(
    close: pd.Series, sma_periods: tuple[int, ...] = (50, 100, 200)
) -> pd.Series:
    """Count of the nine trend rules that are on, per day (0-9)."""
    r = {f"sma{n}": rules.sma(close, n) for n in sma_periods}
    r.update({f"momentum{n}": rules.momentum(close, n) for n in rules.MOMENTUM_PERIODS})
    r.update({f"breakout{n}": rules.breakout(close, n) for n in rules.BREAKOUT_PERIODS})
    return sum((v.fillna(0.0) for v in r.values()), pd.Series(0.0, index=close.index))


def funding_downtrend_weights(
    closes: pd.DataFrame,
    funding: pd.DataFrame,
    max_rules: int = 2,
    funding_window_days: int = 7,
    funding_threshold: float = 0.0,
    funding_zscore: float | None = None,
    funding_zscore_lookback: int = 30,
    max_weight: float = 0.25,
    assets: list[str] | None = None,
    gate_column: str | None = None,
    sma_periods: tuple[int, ...] = (50, 100, 200),
) -> pd.DataFrame:
    """Hold ``max_weight`` per asset in BTC/ETH downtrends with soft funding.

    An asset is held on day D when the primary asset's rule count (day D,
    applied at D+1 open by the engine) is at most ``max_rules`` and that
    asset's rolling mean daily funding is below ``funding_threshold`` — or,
    when ``funding_zscore`` is set, when the z-score of the
    ``funding_window_days`` rolling mean against a ``funding_zscore_lookback``
    rolling mean/std is below it. ``gate_column`` picks which column's rule
    count gates entries; the default is BTC-USD when present, else the
    first column. ``sma_periods`` picks which SMA trio the gate's rule count
    uses; callers pick it to match their regime labels.
    """
    # The engine loads rates as Decimal; strategy math is float.
    funding = funding.astype(float)
    symbols = assets or [c.split("-")[0] for c in closes.columns]
    cols = [f"{a}-USD" for a in symbols if f"{a}-USD" in closes.columns]
    gate_col = gate_column or (_regime_column(closes, "BTC") if cols else None)
    gate = (
        gate_col is not None and rules_on(closes[gate_col], sma_periods) <= max_rules
        if cols
        else pd.Series(False, index=closes.index)
    )
    w = pd.DataFrame(0.0, index=closes.index, columns=closes.columns)
    for c in cols:
        if c not in funding.columns:
            continue
        roll = funding[c].rolling(funding_window_days, min_periods=1).mean()
        if funding_zscore is not None:
            # Z-score of the signal-window mean vs a longer lookback window.
            mean = (
                funding[c]
                .rolling(
                    funding_zscore_lookback,
                    min_periods=min(14, funding_zscore_lookback),
                )
                .mean()
            )
            std = funding[c].rolling(funding_zscore_lookback, min_periods=2).std()
            ok = ((roll - mean) / std) < funding_zscore
        else:
            ok = roll < funding_threshold
        w.loc[gate & ok.reindex(closes.index).fillna(False), c] = max_weight
    return w


def _dip_state(close: pd.Series, dip_z: float, dip_hold_days: int) -> pd.Series:
    """1.0 for dip_hold_days after a Z-score < -dip_z dip, else 0.0."""
    z = (close - close.rolling(20).mean()) / close.rolling(20).std()
    state = pd.Series(0.0, index=close.index)
    hold = 0
    for i, zi in enumerate(z):
        if pd.notna(zi) and zi < -dip_z:
            hold = dip_hold_days
        state.iloc[i] = 1.0 if hold > 0 else 0.0
        hold = max(0, hold - 1)
    return state


def _regime_column(closes: pd.DataFrame, regime_symbol: str) -> str:
    """The column anchoring the regime: the asset whose base ticker matches
    ``regime_symbol`` (``BTC`` matches ``BTC-USD`` or ``BTC/USD``,
    case-insensitive). Falls back to the first column."""
    want = regime_symbol.split("-")[0].split("/")[0].upper()
    for c in closes.columns:
        if c.split("-")[0].split("/")[0].upper() == want:
            return c
    return closes.columns[0]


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
) -> pd.DataFrame:
    """Variant H/H+ composite: trend in uptrend, dip-buy or cash in mixed,
    cash or funding carry in downtrend.

    ``rule_set`` picks the SMA trio the regime counts: ``"50_200"`` uses
    50/100/200-day means, ``"20_100"`` the faster 20/50/100 set. The regime
    is anchored on ``regime_symbol`` (BTC by default, matching Check 1),
    not on column order. The last row is the live target: callers that
    need stateless ``dip_hold_days`` tracking evaluate the whole trailing
    window and read it.
    """
    sma_periods = (50, 100, 200) if rule_set == "50_200" else (20, 50, 100)
    btc = _regime_column(closes, regime_symbol)
    on = rules_on(closes[btc], sma_periods)
    labels = on.map(regime.trend)

    trend_w = pd.DataFrame(index=closes.index, columns=closes.columns, dtype=float)
    vols = {s: sizing.annual_vol(closes[s]) for s in closes.columns}
    # Full signal/vol histories computed once in O(N), not per day.
    sigs = {s: ensemble.signal(closes[s]) for s in closes.columns}
    for day in closes.index:
        if labels[day] != "uptrend" and mixed_mode != "trend":
            trend_w.loc[day] = 0.0
            continue
        sig = {s: float(sigs[s][day]) for s in closes.columns}
        trend_w.loc[day] = sizing.target_weights(
            sig, {s: vols[s][day] for s in closes.columns}, vol_target
        )
    trend_w = trend_w.fillna(0.0)

    w = pd.DataFrame(0.0, index=closes.index, columns=closes.columns)
    w[labels == "uptrend"] = trend_w[labels == "uptrend"]
    if mixed_mode == "trend":
        w[labels == "mixed"] = trend_w[labels == "mixed"]
    elif mixed_mode == "dip":
        for s in closes.columns:
            dip = _dip_state(closes[s], dip_z, dip_hold_days)
            w.loc[(labels == "mixed") & (dip == 1.0), s] = dip_weight
    # mixed_mode == "cash": leave 0
    if downtrend_mode == "funding" and funding is not None:
        fd = funding_downtrend_weights(
            closes, funding, gate_column=btc, sma_periods=sma_periods
        )
        w.loc[labels == "downtrend"] = fd.loc[labels == "downtrend"]
    # Spot account: never target more than the account. Several dip or
    # funding sleeves firing together can sum above 1; scale the day down.
    gross = w.sum(axis=1)
    w.loc[gross > 1.0] = w.loc[gross > 1.0].div(gross.loc[gross > 1.0], axis=0)
    return w
