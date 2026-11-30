"""Factor board: causal factor screening over bundled daily data.

Strictly causal daily factors for BTC and ETH, scored against forward
returns executed at ``open[D]`` (no overnight lookahead). Spearman IC,
overlap-adjusted t-stat, and top-minus-bottom quintile spread decide
whether a (factor, asset, horizon) survives out-of-sample.

Data: ``btc_eth_daily.csv`` (open/close) plus ``funding_daily.csv`` and
``factors_daily.csv`` (external non-price series) when present; factors
whose source is absent or too short emit all-NaN rows with
``data_status`` = ``missing`` / ``insufficient``.
"""

import json
from collections.abc import Callable
from typing import Any, cast

import numpy as np
import pandas as pd

from trader.backtest import service
from trader.strategy import regime
from trader.strategy.sleeves import rules_on

HORIZONS: tuple[int, ...] = (1, 3, 5, 10)
IS_START = "2018-04-01"  # in-sample lower bound (Studies 1-4 convention)
IS_END = "2022-01-01"  # in-sample: < 2022, out-of-sample: >= 2022
MIN_OBS = 30
FactorFn = Callable[..., pd.Series]


def _vol(close: pd.Series, window: int) -> pd.Series:
    return close.pct_change().rolling(window).std() * float(np.sqrt(365.0))


def _vol_compression_pct(
    close: pd.Series, window: int = 20, lookback: int = 252
) -> pd.Series:
    return _vol(close, window).rolling(lookback, min_periods=window).rank(pct=True)


def _bb_width_pct(close: pd.Series, window: int = 20, lookback: int = 252) -> pd.Series:
    width = 4 * close.rolling(window).std() / close.rolling(window).mean()
    return width.rolling(lookback, min_periods=window).rank(pct=True)


def _vol_term_ratio(close: pd.Series, short: int = 14, long: int = 60) -> pd.Series:
    return _vol(close, short) / _vol(close, long)


def _range_breakout_z(close: pd.Series, window: int = 20) -> pd.Series:
    return (close - close.rolling(window).mean()) / close.rolling(window).std()


def _efficiency_ratio(close: pd.Series, window: int = 20) -> pd.Series:
    net = (close - close.shift(window)).abs()
    path = close.diff().abs().rolling(window).sum()
    return net / path


def _eth_btc_mom(closes: pd.DataFrame, window: int = 30) -> pd.Series:
    ratio = closes["ETH-USD"] / closes["BTC-USD"]
    return ratio / ratio.shift(window) - 1.0


def _funding_level(funding: pd.Series, window: int = 7) -> pd.Series:
    return funding.rolling(window, min_periods=1).mean()


def _funding_delta(funding: pd.Series, short: int = 3, long: int = 21) -> pd.Series:
    return (
        funding.rolling(short, min_periods=1).mean()
        - funding.rolling(long, min_periods=short).mean()
    )


def _funding_zscore(
    funding: pd.Series, short: int = 3, lookback: int = 30
) -> pd.Series:
    return (
        funding.rolling(short, min_periods=1).mean()
        - funding.rolling(lookback, min_periods=short).mean()
    ) / funding.rolling(lookback, min_periods=2).std()


def _coinbase_premium_z(
    ext: pd.Series, close: pd.Series, window: int = 3, lookback: int = 30
) -> pd.Series:
    prem = (ext - close) / close
    sm = prem.rolling(window, min_periods=1).mean()
    return (sm - sm.rolling(lookback, min_periods=window).mean()) / sm.rolling(
        lookback, min_periods=2
    ).std()


def _stablecoin_supply_chg(ext: pd.Series, window: int = 30) -> pd.Series:
    # fill_method=None: gaps and the post-series tail stay NaN instead of
    # scoring changes against forward-filled stale supply.
    return ext.pct_change(window, fill_method=None)


def _etf_flow_streak(ext: pd.Series, window: int = 5, lookback: int = 30) -> pd.Series:
    # Flows exist only on ETF trading days; missing days inside the
    # reported range are zero-flow days. Days before the first
    # observation stay NaN so the factor never scores synthetic zeros.
    first = ext.first_valid_index()
    if first is None:
        return ext
    flow = ext.fillna(0.0)
    flow[flow.index < first] = np.nan
    return (
        flow.rolling(window, min_periods=1).sum()
        / flow.rolling(lookback, min_periods=window).std()
    )


def _dow_return_bias(close: pd.Series, weeks: int = 26) -> pd.Series:
    ret = close.pct_change()
    dow = cast(pd.DatetimeIndex, ret.index).day_of_week
    # Mean of the prior ``weeks`` same-weekday returns, computed inside each
    # weekday group so day D reads weekday(D)'s own history through D-1.
    # Already causal: the runner must not shift it again.
    return ret.groupby(dow).transform(
        lambda s: s.shift(1).rolling(weeks, min_periods=4).mean()
    )


# name -> (category, default params, param bounds, fn). ``fn`` is called
# with the full unshifted inputs; the runner applies the causal shift(1)
# uniformly so a factor on signal day D reads only data <= D-1.
FACTOR_SPECS: dict[str, dict[str, Any]] = {
    "vol_compression_pct": {
        "category": "vol",
        "params": {"window": 20, "lookback": 252},
        "bounds": {"window": [10, 40], "lookback": [60, 504]},
        "fn": _vol_compression_pct,
    },
    "bb_width_pct": {
        "category": "vol",
        "params": {"window": 20, "lookback": 252},
        "bounds": {"window": [10, 40], "lookback": [60, 504]},
        "fn": _bb_width_pct,
    },
    "vol_term_ratio": {
        "category": "vol",
        "params": {"short": 14, "long": 60},
        "bounds": {"short": [5, 30], "long": [30, 120]},
        "fn": _vol_term_ratio,
    },
    "range_breakout_z": {
        "category": "structure",
        "params": {"window": 20},
        "bounds": {"window": [10, 60]},
        "fn": _range_breakout_z,
    },
    "efficiency_ratio": {
        "category": "structure",
        "params": {"window": 20},
        "bounds": {"window": [10, 60]},
        "fn": _efficiency_ratio,
    },
    "eth_btc_mom": {
        "category": "cross_asset",
        "params": {"window": 30},
        "bounds": {"window": [10, 90]},
        "fn": _eth_btc_mom,
    },
    "funding_level": {
        "category": "positioning",
        "params": {"window": 7},
        "bounds": {"window": [1, 14]},
        "fn": _funding_level,
    },
    "funding_delta": {
        "category": "positioning",
        "params": {"short": 3, "long": 21},
        "bounds": {"short": [1, 7], "long": [10, 60]},
        "fn": _funding_delta,
    },
    "funding_zscore": {
        "category": "positioning",
        "params": {"short": 3, "lookback": 30},
        "bounds": {"short": [1, 7], "lookback": [20, 60]},
        "fn": _funding_zscore,
    },
    "coinbase_premium_z": {
        "category": "external",
        "ext_col": "cb_{a}_close",
        "needs_close": True,
        "params": {"window": 3, "lookback": 30},
        "bounds": {"window": [1, 7], "lookback": [20, 60]},
        "fn": _coinbase_premium_z,
    },
    "stablecoin_supply_chg": {
        "category": "external",
        "ext_col": "stablecoin_mcap_usd",
        "params": {"window": 30},
        "bounds": {"window": [7, 90]},
        "fn": _stablecoin_supply_chg,
    },
    "etf_flow_streak_5d": {
        "category": "external",
        "ext_col": "{a}_etf_flow_musd",
        "oos_only": True,  # spot ETFs launched Jan 2024: OOS-only by design
        "params": {"window": 5, "lookback": 30},
        "bounds": {"window": [3, 10], "lookback": [20, 60]},
        "fn": _etf_flow_streak,
    },
    "dow_return_bias": {
        "category": "calendar",
        "causal": True,  # fn shifts inside the weekday group
        "params": {"weeks": 26},
        "bounds": {"weeks": [8, 52]},
        "fn": _dow_return_bias,
    },
}


def validate_param_overrides(
    overrides: dict[str, dict[str, Any]] | None,
) -> None:
    """Every override must name a known factor param within its bounds.

    Bounds keep lookahead impossible: every window/lookback minimum is
    >= 1, so negative or zero values are rejected before compute.
    """
    for name, params in (overrides or {}).items():
        spec = FACTOR_SPECS.get(name)
        if spec is None:
            raise ValueError(f"unknown factor {name!r}")
        for key, value in params.items():
            bounds = spec["bounds"].get(key)
            if bounds is None:
                raise ValueError(f"unknown param {key!r} for factor {name!r}")
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"param {name}.{key} must be numeric, got {value!r}")
            if not bounds[0] <= value <= bounds[1]:
                raise ValueError(
                    f"param {name}.{key}={value} outside [{bounds[0]}, {bounds[1]}]"
                )


def load_prices() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Opens and closes for BTC/ETH from the bundled daily CSV."""
    path = service.DATA_DIR / "btc_eth_daily.csv"
    d = pd.read_csv(path, parse_dates=["date"]).set_index("date")
    symbols = [c[: -len("_open")] for c in d.columns if c.endswith("_open")]
    opens = d[[f"{s}_open" for s in symbols]]
    closes = d[[f"{s}_close" for s in symbols]]
    opens.columns = symbols
    closes.columns = symbols
    return opens, closes


def compute_asset_factors(
    closes: pd.DataFrame,
    funding: pd.DataFrame | None,
    asset: str,
    param_overrides: dict[str, dict[str, Any]] | None = None,
    external: pd.DataFrame | None = None,
) -> dict[str, pd.Series]:
    """Factors for one asset: single-asset factors use that asset's close."""
    overrides = param_overrides or {}
    col = f"{asset}-USD"
    out: dict[str, pd.Series] = {}
    for name, spec in FACTOR_SPECS.items():
        params = {**spec["params"], **overrides.get(name, {})}
        cat = spec["category"]
        if cat == "positioning":
            if funding is None or col not in funding.columns:
                continue
            raw = spec["fn"](funding[col].astype(float), **params)
        elif cat == "external":
            ext_col = spec["ext_col"].format(a=asset.lower())
            if col not in closes.columns:
                continue
            if external is None or ext_col not in external.columns:
                # Keep the row visible: all-NaN scores plus data_status.
                out[name] = pd.Series(np.nan, index=closes.index, dtype=float)
                continue
            series = external[ext_col].astype(float).reindex(closes.index)
            if spec.get("needs_close"):
                raw = spec["fn"](series, closes[col], **params)
            else:
                raw = spec["fn"](series, **params)
        elif name == "eth_btc_mom":
            if not {"BTC-USD", "ETH-USD"} <= set(closes.columns):
                continue
            raw = spec["fn"](closes, **params)
        else:
            if col not in closes.columns:
                continue
            raw = spec["fn"](closes[col], **params)
        out[name] = raw if spec.get("causal") else raw.shift(1)
    return out


def forward_returns(
    opens: pd.Series | None, closes: pd.Series, horizon: int
) -> pd.Series:
    """``open[D+h]/open[D] - 1``; close-based when no open is given."""
    base = opens if opens is not None else closes
    return base.shift(-horizon) / base - 1.0


def _spearman(f: pd.Series, r: pd.Series) -> tuple[float, int]:
    pair = pd.concat([f, r], axis=1).dropna()
    n = len(pair)
    if n < MIN_OBS:
        return float("nan"), n
    ic = float(pair.iloc[:, 0].rank().corr(pair.iloc[:, 1].rank()))
    return ic, n


def _clean(v: float | int | str | None) -> float | int | str | None:
    """Non-finite scores become ``None`` so JSON output stays strict."""
    if isinstance(v, float) and not np.isfinite(v):
        return None
    return v


def _verdict(is_ic: float, oos_ic: float, oos_t_eff: float, oos_spread: float) -> str:
    if not (np.isfinite(is_ic) and np.isfinite(oos_ic) and np.isfinite(oos_t_eff)):
        return "insufficient"
    if np.sign(is_ic) != np.sign(oos_ic):
        return "FAIL"
    if abs(oos_t_eff) >= 2.0 and abs(oos_spread) >= 30.0:
        return "PASS"
    if abs(oos_t_eff) >= 1.5:
        return "WATCH"
    return "FAIL"


def _score_row(
    factor: pd.Series,
    fwd: pd.Series,
    mask: pd.Series,
    horizon: int,
) -> dict[str, float | int]:
    f = factor.where(mask)
    ic, n = _spearman(f, fwd)
    if not np.isfinite(ic):
        return {
            "n_obs": n,
            "ic": float("nan"),
            "t_stat": float("nan"),
            "t_eff": float("nan"),
            "q5_q1_bps": float("nan"),
            "q5_bps": float("nan"),
            "q1_bps": float("nan"),
        }
    t_stat = ic * np.sqrt((n - 2) / max(1e-12, 1 - ic**2))
    n_eff = n / horizon
    t_eff = ic * np.sqrt((n_eff - 2) / max(1e-12, 1 - ic**2))
    pair = pd.concat([f, fwd], axis=1).dropna()
    pct = pair.iloc[:, 0].rank(pct=True)
    q5 = float(pair.iloc[:, 1][pct > 0.8].mean())
    q1 = float(pair.iloc[:, 1][pct <= 0.2].mean())
    return {
        "n_obs": n,
        "ic": ic,
        "t_stat": float(t_stat),
        "t_eff": float(t_eff),
        "q5_q1_bps": (q5 - q1) * 1e4,
        "q5_bps": q5 * 1e4,
        "q1_bps": q1 * 1e4,
    }


def regime_mask(closes: pd.DataFrame, regime_filter: str) -> pd.Series:
    """BTC-anchored trend mask, aligned to the signal day (shifted 1)."""
    if regime_filter == "all":
        return pd.Series(True, index=closes.index)
    on = rules_on(closes["BTC-USD"]).shift(1)
    labels = on.map(lambda v: regime.trend(int(v)) if np.isfinite(v) else "")
    return labels == regime_filter


def run_board(
    assets: tuple[str, ...] = ("BTC", "ETH"),
    horizons: tuple[int, ...] = HORIZONS,
    regime_filter: str = "all",
    param_overrides: dict[str, dict[str, Any]] | None = None,
    start: str | None = None,
    end: str | None = None,
) -> list[dict[str, Any]]:
    """Score every (factor, asset, horizon) across IS/OOS/full splits.

    ``start`` bounds only scored entries (default ``IS_START``): factors
    still warm up on the full bundled history so early scores use real
    history, not NaN.
    """
    validate_param_overrides(param_overrides)
    opens, closes = load_prices()
    # Pass the path explicitly: the loaders' defaults bound the bundled
    # paths at definition time, so CSV overrides need this.
    funding = service.load_funding(service.FUNDING_CSV)
    external = service.load_factors(service.FACTORS_CSV)
    rmask = regime_mask(closes, regime_filter)
    period = closes.index >= (start or IS_START)
    rows: list[dict[str, Any]] = []
    for asset in assets:
        col = f"{asset}-USD"
        if col not in closes.columns:
            continue
        factors = compute_asset_factors(
            closes, funding, asset, param_overrides, external
        )
        open_col = opens[col] if col in opens.columns else None
        for fname, fvals in factors.items():
            spec = FACTOR_SPECS[fname]
            cat = spec["category"]
            if cat == "external":
                src = external
                key = spec["ext_col"].format(a=asset.lower())
            elif cat == "positioning":
                src, key = funding, col
            else:
                src, key = closes, col
            if src is None or key not in src.columns:
                status = "missing"
            # Availability counts only the scored window: a source whose
            # data all sits past `end` reports insufficient, not ok.
            # Mask, not .loc slicing: input CSVs may be unordered.
            elif (
                int(
                    fvals.loc[
                        (fvals.index >= pd.Timestamp(start or IS_START))
                        & (
                            fvals.index <= pd.Timestamp(end)
                            if end is not None
                            else True
                        )
                    ]
                    .notna()
                    .sum()
                )
                < MIN_OBS
            ):
                status = "insufficient"
            else:
                status = "ok"
            for h in horizons:
                fwd = forward_returns(open_col, closes[col], h)
                # Entries stop h days before each boundary so a scored
                # forward return never exits past the holdout start or
                # the requested end date.
                end_ok = np.ones(len(closes.index), dtype=bool)
                if end is not None:
                    end_ok = closes.index <= pd.Timestamp(end) - pd.Timedelta(days=h)
                masks = {
                    "is_2018_2021": (
                        (closes.index >= IS_START)
                        & (closes.index < pd.Timestamp(IS_END) - pd.Timedelta(days=h))
                    )
                    & end_ok
                    & period,
                    "oos_2022_plus": (closes.index >= IS_END) & end_ok & period,
                    "full": end_ok & period,
                }
                stats = {
                    split: _score_row(fvals, fwd, rmask & m, h)
                    for split, m in masks.items()
                }
                is_s, oos_s = stats["is_2018_2021"], stats["oos_2022_plus"]
                if spec.get("oos_only"):
                    # IS has no data by design: score OOS against itself.
                    verdict = _verdict(
                        float(oos_s["ic"]),
                        float(oos_s["ic"]),
                        float(oos_s["t_eff"]),
                        float(oos_s["q5_q1_bps"]),
                    )
                    is_ic: float | str | None = "n/a"
                    is_t_eff: float | str | None = "n/a"
                else:
                    verdict = _verdict(
                        float(is_s["ic"]),
                        float(oos_s["ic"]),
                        float(oos_s["t_eff"]),
                        float(oos_s["q5_q1_bps"]),
                    )
                    is_ic = is_s["ic"]
                    is_t_eff = is_s["t_eff"]
                rows.append(
                    {
                        "factor": fname,
                        "asset": asset,
                        "h": h,
                        "data_status": status,
                        "is_ic": _clean(is_ic),
                        "is_t_eff": _clean(is_t_eff),
                        "oos_ic": _clean(oos_s["ic"]),
                        "oos_t_eff": _clean(oos_s["t_eff"]),
                        "oos_n": oos_s["n_obs"],
                        "oos_q5_q1_bps": _clean(oos_s["q5_q1_bps"]),
                        "full_ic": _clean(stats["full"]["ic"]),
                        "verdict": verdict,
                    }
                )
    return rows


_VERDICT_RANK = {"PASS": 0, "WATCH": 1, "FAIL": 2, "insufficient": 3}


def _fmt(v: Any, digits: int = 3) -> str:
    return (
        "—"
        if not isinstance(v, (int, float)) or not np.isfinite(v)
        else f"{v:.{digits}f}"
    )


def render_compact(
    rows: list[dict[str, Any]], regime_filter: str, top: int = 40
) -> str:
    """Ranked Markdown table plus a one-line ``compact_json`` block."""
    ranked = sorted(
        rows,
        key=lambda r: (
            _VERDICT_RANK.get(str(r["verdict"]), 9),
            -abs(r["oos_t_eff"]) if isinstance(r["oos_t_eff"], float) else 0.0,
        ),
    )
    lines = [
        "factor | asset | h | is_ic | oos_ic | oos_t_eff | oos_q5-q1(bps) | verdict",
        "---|---|---|---|---|---|---|---",
    ]
    for r in ranked[:top]:
        lines.append(
            f"{r['factor']} | {r['asset']} | {r['h']} | "
            f"{_fmt(r['is_ic'])} | {_fmt(r['oos_ic'])} | "
            f"{_fmt(r['oos_t_eff'], 2)} | {_fmt(r['oos_q5_q1_bps'], 1)} | "
            f"{r['verdict']}"
        )
    opens, closes = load_prices()
    compact = {
        "data_range": [
            str(closes.index[0].date()),
            str(closes.index[-1].date()),
        ],
        "regime_filter": regime_filter,
        "rows": [
            {
                k: (None if isinstance(v, float) and not np.isfinite(v) else v)
                for k, v in r.items()
            }
            for r in ranked[:top]
        ],
    }
    lines.append("compact_json: " + json.dumps(compact, default=str, allow_nan=False))
    return "\n".join(lines)
