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
from typing import Any, Literal, cast

import numpy as np
import pandas as pd

from trader.backtest import service
from trader.backtest import stats as bt_stats
from trader.backtest.cot_calendar_factors import (
    cot_align_daily,
    cot_rolling_index,
    tom_window_series,
)
from trader.backtest.macro_factors import (
    cusum_vol_shift,
    dxy_chg,
    hash_ribbon_ratio,
    hyg_mom,
    macro_ffill,
    metcalfe_addr_chg,
    miner_rev_zscore,
    nvt_zscore,
    us10y_chg,
    vix_level_z,
)
from trader.backtest.surface_factors import (
    daily_bipower_jump_ratio,
    daily_range_vol_spike,
    ibit_surface_metrics,
    macro_event_flag,
)
from trader.strategy import regime
from trader.strategy.sleeves import rules_on

HORIZONS: tuple[int, ...] = (1, 3, 5, 10)
IS_START = "2018-04-01"  # in-sample lower bound (Studies 1-4 convention)
IS_END = "2022-01-01"  # in-sample: < 2022, out-of-sample: >= 2022
VOL_IS_START = "2021-04-01"  # Vol-Lab in-sample lower bound (DVOL coverage)
VOL_IS_END = "2024-01-01"  # Vol-Lab split: IS < 2024, OOS >= 2024
VRP_HORIZONS: tuple[int, ...] = (7, 14)
MIN_OBS = 30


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


def _dvol_level(dvol: pd.Series) -> pd.Series:
    return dvol.astype(float)


def _dvol_rv_spread(
    dvol: pd.Series, close: pd.Series, rv_window: int = 14
) -> pd.Series:
    return dvol - _vol(close, rv_window)


def _dow_return_bias(close: pd.Series, weeks: int = 26) -> pd.Series:
    ret = close.pct_change()
    dow = cast(pd.DatetimeIndex, ret.index).day_of_week
    # Mean of the prior ``weeks`` same-weekday returns, computed inside each
    # weekday group so day D reads weekday(D)'s own history through D-1.
    # Already causal: the runner must not shift it again.
    return ret.groupby(dow).transform(
        lambda s: s.shift(1).rolling(weeks, min_periods=4).mean()
    )


def _basis_ann_30d(front: pd.Series, window: int = 3) -> pd.Series:
    """Smoothed annualized front-month futures basis."""
    return front.rolling(window, min_periods=1).mean()


def _basis_term_slope(back: pd.Series, front: pd.Series) -> pd.Series:
    """Back minus front annualized basis (positive = steep contango)."""
    return back - front


def _basis_mom_14d(front: pd.Series, window: int = 14) -> pd.Series:
    """Change in annualized front basis over ``window`` days."""
    return front - front.shift(window)


def _basis_minus_funding(
    front: pd.Series, funding: pd.Series, funding_window: int = 7
) -> pd.Series:
    """Annualized front basis minus annualized 8h perp funding (x3/day)."""
    return front - funding.rolling(funding_window, min_periods=1).mean() * 3.0 * 365.0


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
    "dvol_level": {
        "category": "vol_index",
        "vol_col": "{A}-USD_dvol_close",
        "params": {},
        "bounds": {},
        "fn": _dvol_level,
    },
    "dvol_rv_spread": {
        "category": "vol_index",
        "vol_col": "{A}-USD_dvol_close",
        "needs_close": True,
        "params": {"rv_window": 14},
        "bounds": {"rv_window": [7, 60]},
        "fn": _dvol_rv_spread,
    },
    "bv_jump_ratio": {
        "category": "intraday",
        "params": {"window": 3},
        "bounds": {"window": [1, 14]},
    },
    "rvs_20d": {
        "category": "ohlc",
        "params": {"window": 20},
        "bounds": {"window": [5, 60]},
    },
    "ibit_rr25": {
        "category": "options_surface",
        "surface_col": "ibit_rr25",
        "btc_only": True,
        "oos_only": True,  # IBIT options launched late 2024: OOS-only by design
        "params": {},
        "bounds": {},
    },
    "ibit_iv_slope": {
        "category": "options_surface",
        "surface_col": "ibit_iv_slope",
        "btc_only": True,
        "oos_only": True,
        "params": {},
        "bounds": {},
    },
    "macro_event_window": {
        "category": "macro_events",
        "causal": True,  # events are scheduled in advance
        "params": {"pre_days": 0, "post_days": 0},
        "bounds": {"pre_days": [0, 2], "post_days": [0, 2]},
    },
    "basis_ann_30d": {
        "category": "basis",
        "params": {"window": 3},
        "bounds": {"window": [1, 14]},
    },
    "basis_term_slope": {
        "category": "basis",
        "params": {},
        "bounds": {},
    },
    "basis_mom_14d": {
        "category": "basis",
        "params": {"window": 14},
        "bounds": {"window": [3, 60]},
    },
    "basis_minus_funding": {
        "category": "basis",
        "params": {"funding_window": 7},
        "bounds": {"funding_window": [1, 30]},
    },
    "metcalfe_addr_chg": {
        "category": "onchain",
        "macro_cols": ("btc_active_addresses",),
        "params": {"window": 30},
        "bounds": {"window": [7, 90]},
        "fn": metcalfe_addr_chg,
    },
    "nvt_zscore": {
        "category": "onchain",
        "macro_cols": ("btc_market_cap_usd", "btc_tx_vol_usd"),
        "params": {"smooth": 14, "lookback": 180},
        "bounds": {"smooth": [7, 30], "lookback": [90, 365]},
        "fn": nvt_zscore,
    },
    "hash_ribbon_ratio": {
        "category": "onchain",
        "macro_cols": ("btc_hash_rate",),
        "params": {"short": 30, "long": 60},
        "bounds": {"short": [10, 60], "long": [30, 180]},
        "fn": hash_ribbon_ratio,
    },
    "miner_rev_zscore": {
        "category": "onchain",
        "macro_cols": ("btc_miners_revenue_usd",),
        "params": {"lookback": 365},
        "bounds": {"lookback": [180, 730]},
        "fn": miner_rev_zscore,
    },
    "vix_level_z": {
        "category": "macro",
        "macro_cols": ("vix_close",),
        "params": {"lookback": 60},
        "bounds": {"lookback": [20, 180]},
        "fn": vix_level_z,
    },
    "us10y_chg_20d": {
        "category": "macro",
        "macro_cols": ("us10y_close",),
        "params": {"window": 20},
        "bounds": {"window": [5, 60]},
        "fn": us10y_chg,
    },
    "dxy_chg_20d": {
        "category": "macro",
        "macro_cols": ("dxy_close",),
        "params": {"window": 20},
        "bounds": {"window": [5, 60]},
        "fn": dxy_chg,
    },
    "hyg_mom_20d": {
        "category": "macro",
        "macro_cols": ("hyg_close",),
        "params": {"window": 20},
        "bounds": {"window": [5, 60]},
        "fn": hyg_mom,
    },
    "cme_cot_asset_mgr_idx": {
        "category": "cme_cot",
        "cot_cols": ("{A}_asset_mgr_net",),
        "params": {"lookback_weeks": 156},
        "bounds": {"lookback_weeks": [26, 260]},
    },
    "cme_cot_lev_money_idx": {
        "category": "cme_cot",
        "cot_cols": ("{A}_lev_money_net",),
        "params": {"lookback_weeks": 156},
        "bounds": {"lookback_weeks": [26, 260]},
    },
    "cme_cot_nonrept_idx": {
        "category": "cme_cot",
        "cot_cols": ("{A}_nonrept_net",),
        "params": {"lookback_weeks": 156},
        "bounds": {"lookback_weeks": [26, 260]},
    },
    "cme_cot_smart_minus_small": {
        "category": "cme_cot",
        "cot_cols": ("{A}_asset_mgr_net", "{A}_nonrept_net"),
        "params": {"lookback_weeks": 156},
        "bounds": {"lookback_weeks": [26, 260]},
    },
    "tom_window_classic": {
        "category": "calendar",
        "causal": True,
        "params": {"pre_month_end_days": 2, "post_month_start_days": 4},
        "bounds": {
            "pre_month_end_days": [1, 7],
            "post_month_start_days": [1, 7],
        },
        "fn": tom_window_series,
    },
    "tom_window_modern": {
        "category": "calendar",
        "causal": True,
        "params": {"pre_month_end_days": 4, "post_month_start_days": 1},
        "bounds": {
            "pre_month_end_days": [1, 7],
            "post_month_start_days": [1, 7],
        },
        "fn": tom_window_series,
    },
    "cusum_vol_shift": {
        "category": "vol",
        "params": {"window": 60},
        "bounds": {"window": [20, 180]},
        "fn": cusum_vol_shift,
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
    vol_index: pd.DataFrame | None = None,
    factor_names: tuple[str, ...] | None = None,
) -> dict[str, pd.Series]:
    """Factors for one asset: single-asset factors use that asset's close."""
    overrides = param_overrides or {}
    col = f"{asset}-USD"
    intraday = service.load_intraday(service.INTRADAY_CSV)
    ohlc: tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame] | None = None
    if service.FIXTURE.exists():
        ohlc = service._load_fixture_ohlc(str(service.FIXTURE))
    # The OPRA chain is BTC-only (IBIT options); skip the 12 MB CSV parse
    # entirely for other assets.
    if asset == "BTC":
        ibit_chain = service.load_ibit_options(service.IBIT_OPTIONS_CSV)
        surface = ibit_surface_metrics(ibit_chain) if ibit_chain is not None else None
    else:
        surface = None
    macro_events = service.load_macro_events(service.MACRO_EVENTS_CSV)
    basis_data = service.load_basis(service.BASIS_CSV)
    macro_onchain = service.load_macro_onchain(service.MACRO_ONCHAIN_CSV)
    cme_cot = service.load_cme_cot(service.CME_COT_CSV)
    selected = set(factor_names) if factor_names is not None else None
    out: dict[str, pd.Series] = {}
    for name, spec in FACTOR_SPECS.items():
        if selected is not None and name not in selected:
            continue
        params = {**spec["params"], **overrides.get(name, {})}
        cat = spec["category"]
        if cat == "intraday":
            if intraday is None or col not in intraday:
                out[name] = pd.Series(np.nan, index=closes.index, dtype=float)
                continue
            raw = daily_bipower_jump_ratio(intraday[col], **params).reindex(
                closes.index
            )
        elif cat == "ohlc":
            if ohlc is None or col not in ohlc[3].columns:
                out[name] = pd.Series(np.nan, index=closes.index, dtype=float)
                continue
            spike = daily_range_vol_spike(
                ohlc[1][col].astype(float),
                ohlc[2][col].astype(float),
                ohlc[3][col].astype(float),
                **params,
            )
            raw = spike.reindex(closes.index)
        elif cat == "options_surface":
            if asset != "BTC" or surface is None:
                out[name] = pd.Series(np.nan, index=closes.index, dtype=float)
                continue
            raw = surface[spec["surface_col"]].astype(float).reindex(closes.index)
        elif cat == "basis":
            front_col = f"{asset}-USD_front_basis_ann"
            back_col = f"{asset}-USD_back_basis_ann"
            if (
                basis_data is None
                or front_col not in basis_data.columns
                or back_col not in basis_data.columns
            ):
                out[name] = pd.Series(np.nan, index=closes.index, dtype=float)
                continue
            front = basis_data[front_col].astype(float).reindex(closes.index)
            back = basis_data[back_col].astype(float).reindex(closes.index)
            if name == "basis_ann_30d":
                raw = _basis_ann_30d(front, **params)
            elif name == "basis_term_slope":
                raw = _basis_term_slope(back, front)
            elif name == "basis_mom_14d":
                raw = _basis_mom_14d(front, **params)
            else:  # basis_minus_funding
                if funding is None or col not in funding.columns:
                    out[name] = pd.Series(np.nan, index=closes.index, dtype=float)
                    continue
                fser = funding[col].astype(float).reindex(closes.index)
                raw = _basis_minus_funding(front, fser, **params)
        elif cat == "cme_cot":
            cot_cols = cast(tuple[str, ...], spec["cot_cols"])
            required_cols = [c.format(A=asset) for c in cot_cols]
            if (
                cme_cot is None
                or "report_date" not in cme_cot.columns
                or "release_date" not in cme_cot.columns
                or any(c not in cme_cot.columns for c in required_cols)
            ):
                out[name] = pd.Series(np.nan, index=closes.index, dtype=float)
                continue
            report_dates = pd.DatetimeIndex(cme_cot["report_date"])
            release_dates = pd.DatetimeIndex(cme_cot["release_date"])
            lookback_weeks = int(params.get("lookback_weeks", 156))

            weekly = pd.Series(
                cme_cot[required_cols[0]].to_numpy(dtype=float), index=report_dates
            )
            weekly_index = cot_rolling_index(weekly, lookback_weeks=lookback_weeks)
            raw = cot_align_daily(
                weekly_index,
                release_dates,
                cast(pd.DatetimeIndex, closes.index),
            )
            if name == "cme_cot_smart_minus_small":
                small_weekly = pd.Series(
                    cme_cot[required_cols[1]].to_numpy(dtype=float),
                    index=report_dates,
                )
                small_index = cot_rolling_index(
                    small_weekly, lookback_weeks=lookback_weeks
                )
                raw = raw - cot_align_daily(
                    small_index,
                    release_dates,
                    cast(pd.DatetimeIndex, closes.index),
                )
        elif cat == "onchain":
            macro_cols = cast(tuple[str, ...], spec["macro_cols"])
            if macro_onchain is None or any(
                macro_col not in macro_onchain.columns for macro_col in macro_cols
            ):
                out[name] = pd.Series(np.nan, index=closes.index, dtype=float)
                continue
            if name == "nvt_zscore":
                market_cap = (
                    macro_onchain["btc_market_cap_usd"]
                    .astype(float)
                    .reindex(closes.index)
                )
                tx_vol = (
                    macro_onchain["btc_tx_vol_usd"].astype(float).reindex(closes.index)
                )
                raw = nvt_zscore(market_cap, tx_vol, **params)
            else:
                series = (
                    macro_onchain[macro_cols[0]].astype(float).reindex(closes.index)
                )
                raw = spec["fn"](series, **params)
        elif cat == "macro":
            macro_cols = cast(tuple[str, ...], spec["macro_cols"])
            if macro_onchain is None or macro_cols[0] not in macro_onchain.columns:
                out[name] = pd.Series(np.nan, index=closes.index, dtype=float)
                continue
            series = macro_ffill(
                macro_onchain[macro_cols[0]].astype(float),
                cast(pd.DatetimeIndex, closes.index),
                limit=3,
            )
            raw = spec["fn"](series, **params)
        elif cat == "macro_events":
            if macro_events is None:
                out[name] = pd.Series(np.nan, index=closes.index, dtype=float)
                continue
            raw = macro_event_flag(
                cast(pd.DatetimeIndex, closes.index), macro_events, **params
            )
        elif cat == "vol_index":
            vol_col = spec["vol_col"].format(A=asset)
            if (
                vol_index is None
                or vol_col not in vol_index.columns
                or col not in closes.columns
            ):
                out[name] = pd.Series(np.nan, index=closes.index, dtype=float)
                continue
            dvol = vol_index[vol_col].astype(float).reindex(closes.index)
            if spec.get("needs_close"):
                raw = spec["fn"](dvol, closes[col], **params)
            else:
                raw = spec["fn"](dvol, **params)
        elif cat == "positioning":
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


def forward_vrp(dvol_close: pd.Series, close: pd.Series, horizon: int) -> pd.Series:
    """Forward variance risk premium: entry IV minus forward realized vol.

    ``rv_fwd[D]`` is the annualized sample std of log returns over
    ``D+1 .. D+horizon``; entry IV is causally ``dvol_close.shift(1)``.
    Positive means IV overpriced realized vol (short-vol win).
    """
    lr = cast(pd.Series, np.log(close / close.shift(1)))
    rv_fwd = lr.rolling(horizon, min_periods=horizon).std().shift(-horizon) * float(
        np.sqrt(365.0)
    )
    return dvol_close.shift(1) - rv_fwd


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


def _verdict(
    is_ic: float,
    oos_ic: float,
    oos_t_eff: float,
    oos_spread: float,
    *,
    spread_min: float = 30.0,
) -> str:
    if not (np.isfinite(is_ic) and np.isfinite(oos_ic) and np.isfinite(oos_t_eff)):
        return "insufficient"
    if np.sign(is_ic) != np.sign(oos_ic):
        return "FAIL"
    if abs(oos_t_eff) >= 2.0 and abs(oos_spread) >= spread_min:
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
    t_eff = (
        ic * np.sqrt((n_eff - 2) / max(1e-12, 1 - ic**2))
        if n_eff > 2.0
        else float("nan")
    )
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
    target: Literal["return", "vrp"] = "return",
    factor_names: tuple[str, ...] | None = None,
) -> list[dict[str, Any]]:
    """Score every (factor, asset, horizon) across IS/OOS/full splits.

    ``start`` bounds only scored entries (default ``IS_START``): factors
    still warm up on the full bundled history so early scores use real
    history, not NaN. With ``target="vrp"`` the forward target is the
    variance risk premium and the splits use the Vol-Lab boundaries
    ``VOL_IS_START`` / ``VOL_IS_END``.
    """
    validate_param_overrides(param_overrides)
    if factor_names is not None:
        for name in factor_names:
            if name not in FACTOR_SPECS:
                raise ValueError(f"unknown factor {name!r}")
    opens, closes = load_prices()
    # Pass the path explicitly: the loaders' defaults bound the bundled
    # paths at definition time, so CSV overrides need this.
    funding = service.load_funding(service.FUNDING_CSV)
    external = service.load_factors(service.FACTORS_CSV)
    vol_index = service.load_vol_index(service.VOL_INDEX_CSV)
    intraday = service.load_intraday(service.INTRADAY_CSV)
    fixture_ok = service.FIXTURE.exists()
    ibit_chain = service.load_ibit_options(service.IBIT_OPTIONS_CSV)
    macro_events = service.load_macro_events(service.MACRO_EVENTS_CSV)
    basis_data = service.load_basis(service.BASIS_CSV)
    macro_onchain = service.load_macro_onchain(service.MACRO_ONCHAIN_CSV)
    cme_cot = service.load_cme_cot(service.CME_COT_CSV)
    rmask = regime_mask(closes, regime_filter)
    is_start = VOL_IS_START if target == "vrp" else IS_START
    is_end = VOL_IS_END if target == "vrp" else IS_END
    spread_min = 2.0 if target == "vrp" else 30.0
    period = closes.index >= (start or is_start)
    rows: list[dict[str, Any]] = []
    for asset in assets:
        col = f"{asset}-USD"
        if col not in closes.columns:
            continue
        factors = compute_asset_factors(
            closes, funding, asset, param_overrides, external, vol_index, factor_names
        )
        open_col = opens[col] if col in opens.columns else None
        dvol_col = f"{asset}-USD_dvol_close"
        dvol = (
            vol_index[dvol_col].astype(float).reindex(closes.index)
            if vol_index is not None and dvol_col in vol_index.columns
            else pd.Series(np.nan, index=closes.index, dtype=float)
        )
        for fname, fvals in factors.items():
            spec = FACTOR_SPECS[fname]
            cat = spec["category"]
            if cat == "external":
                src = external
                key = spec["ext_col"].format(a=asset.lower())
                missing = src is None or key not in src.columns
            elif cat == "positioning":
                src, key = funding, col
                missing = src is None or key not in src.columns
            elif cat == "vol_index":
                src = vol_index
                key = spec["vol_col"].format(A=asset)
                missing = src is None or key not in src.columns
            elif cat == "intraday":
                missing = intraday is None or col not in intraday
            elif cat == "ohlc":
                missing = not fixture_ok
            elif cat == "options_surface":
                missing = ibit_chain is None or (
                    bool(spec.get("btc_only")) and asset != "BTC"
                )
            elif cat == "basis":
                missing = (
                    basis_data is None
                    or f"{asset}-USD_front_basis_ann" not in basis_data.columns
                )
            elif cat == "cme_cot":
                cot_cols = cast(tuple[str, ...], spec["cot_cols"])
                missing = cme_cot is None or any(
                    c.format(A=asset) not in cme_cot.columns for c in cot_cols
                )
            elif cat in {"onchain", "macro"}:
                missing = macro_onchain is None or any(
                    macro_col not in macro_onchain.columns
                    for macro_col in cast(tuple[str, ...], spec["macro_cols"])
                )
            elif cat == "macro_events":
                missing = macro_events is None
            else:
                src, key = closes, col
                missing = src is None or key not in src.columns
            if missing:
                status = "missing"
            # Availability counts only the scored window: a source whose
            # data all sits past `end` reports insufficient, not ok.
            # Mask, not .loc slicing: input CSVs may be unordered.
            elif (
                int(
                    fvals.loc[
                        (fvals.index >= pd.Timestamp(start or is_start))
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
                if target == "vrp":
                    fwd = forward_vrp(dvol, closes[col], h)
                else:
                    fwd = forward_returns(open_col, closes[col], h)
                # Entries stop h days before each boundary so a scored
                # forward return never exits past the holdout start or
                # the requested end date.
                end_ok = np.ones(len(closes.index), dtype=bool)
                if end is not None:
                    end_ok = closes.index <= pd.Timestamp(end) - pd.Timedelta(days=h)
                masks = {
                    "is": (
                        (closes.index >= is_start)
                        & (closes.index < pd.Timestamp(is_end) - pd.Timedelta(days=h))
                    )
                    & end_ok
                    & period,
                    "oos": (closes.index >= is_end) & end_ok & period,
                    "full": end_ok & period,
                }
                stats = {
                    split: _score_row(fvals, fwd, rmask & m, h)
                    for split, m in masks.items()
                }
                is_s, oos_s = stats["is"], stats["oos"]
                scale = 100.0 if target == "vrp" else 1.0

                def _spread(s: dict[str, float | int], scale: float = scale) -> float:
                    v = float(s["q5_q1_bps"])
                    return v / scale

                if spec.get("oos_only"):
                    # IS has no data by design: score OOS against itself.
                    verdict = _verdict(
                        float(oos_s["ic"]),
                        float(oos_s["ic"]),
                        float(oos_s["t_eff"]),
                        _spread(oos_s),
                        spread_min=spread_min,
                    )
                    is_ic: float | str | None = "n/a"
                    is_t_eff: float | str | None = "n/a"
                else:
                    verdict = _verdict(
                        float(is_s["ic"]),
                        float(oos_s["ic"]),
                        float(oos_s["t_eff"]),
                        _spread(oos_s),
                        spread_min=spread_min,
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
                        "oos_q5_q1_bps": _clean(_spread(oos_s)),
                        "full_ic": _clean(stats["full"]["ic"]),
                        "verdict": verdict,
                        "oos_p": _clean(
                            bt_stats.two_sided_normal_p(float(oos_s["t_eff"]))
                        ),
                        "oos_q": None,
                    }
                )
    # Benjamini-Hochberg FDR across every row of this board run; a PASS
    # verdict only stands when the row's q-value clears 0.10.
    q_vals = bt_stats.benjamini_hochberg_fdr([r["oos_p"] for r in rows])
    for r, q in zip(rows, q_vals, strict=True):
        r["oos_q"] = _clean(q)
        if r["verdict"] == "PASS" and not (
            r["oos_q"] is not None and float(r["oos_q"]) <= 0.10
        ):
            r["verdict"] = "WATCH"
    return rows


def vrp_regime_summary(
    assets: tuple[str, ...] = ("BTC", "ETH"),
    horizons: tuple[int, ...] = VRP_HORIZONS,
    start: str | None = None,
    end: str | None = None,
) -> list[dict[str, Any]]:
    """Unconditional forward-VRP stats by (asset, horizon, split, regime).

    Regimes come from the BTC-anchored trend rules, aligned to the signal
    day. Means and medians are annualized vol percentage points.
    """
    rows: list[dict[str, Any]] = []
    _, closes = load_prices()
    vol_index = service.load_vol_index(service.VOL_INDEX_CSV)
    if vol_index is None:
        return rows
    on = rules_on(closes["BTC-USD"]).shift(1)
    labels = on.map(lambda v: regime.trend(int(v)) if np.isfinite(v) else "")
    for asset in assets:
        col = f"{asset}-USD"
        dvol_col = f"{asset}-USD_dvol_close"
        if col not in closes.columns or dvol_col not in vol_index.columns:
            continue
        dvol = vol_index[dvol_col].astype(float).reindex(closes.index)
        for h in horizons:
            vrp = forward_vrp(dvol, closes[col], h)
            end_ok = np.ones(len(closes.index), dtype=bool)
            if end is not None:
                end_ok = closes.index <= pd.Timestamp(end) - pd.Timedelta(days=h)
            if start is not None:
                end_ok = end_ok & (closes.index >= pd.Timestamp(start))
            splits = {
                "is_2021_2023": (
                    (closes.index >= pd.Timestamp(VOL_IS_START))
                    & (closes.index < pd.Timestamp(VOL_IS_END) - pd.Timedelta(days=h))
                )
                & end_ok,
                "oos_2024_plus": (closes.index >= pd.Timestamp(VOL_IS_END)) & end_ok,
            }
            for split, smask in splits.items():
                for reg in ("uptrend", "mixed", "downtrend"):
                    sm = pd.Series(smask, index=closes.index) & (labels == reg)
                    sel = vrp.where(sm).dropna()
                    n = int(len(sel))
                    rows.append(
                        {
                            "asset": asset,
                            "h": h,
                            "split": split,
                            "regime": reg,
                            "n_obs": n,
                            "mean_vol_pts": _clean(float(sel.mean() * 100.0)),
                            "median_vol_pts": _clean(float(sel.median() * 100.0)),
                            "pos_rate": _clean(float((sel > 0).mean())),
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
    rows: list[dict[str, Any]],
    regime_filter: str,
    top: int = 40,
    *,
    target: Literal["return", "vrp"] = "return",
    vrp_summary: list[dict[str, Any]] | None = None,
) -> str:
    """Ranked Markdown table plus a one-line ``compact_json`` block."""
    ranked = sorted(
        rows,
        key=lambda r: (
            _VERDICT_RANK.get(str(r["verdict"]), 9),
            -abs(r["oos_t_eff"]) if isinstance(r["oos_t_eff"], float) else 0.0,
        ),
    )
    spread_label = "oos_q5-q1(vol_pts)" if target == "vrp" else "oos_q5-q1(bps)"
    lines = [
        f"factor | asset | h | is_ic | oos_ic | oos_t_eff | oos_q | "
        f"{spread_label} | verdict",
        "---|---|---|---|---|---|---|---|---",
    ]
    for r in ranked[:top]:
        lines.append(
            f"{r['factor']} | {r['asset']} | {r['h']} | "
            f"{_fmt(r['is_ic'])} | {_fmt(r['oos_ic'])} | "
            f"{_fmt(r['oos_t_eff'], 2)} | {_fmt(r['oos_q'], 3)} | "
            f"{_fmt(r['oos_q5_q1_bps'], 1)} | "
            f"{r['verdict']}"
        )
    closes = load_prices()[1]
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
    if target == "vrp" and vrp_summary is not None:
        lines.append("")
        lines.append(
            "vrp_regime: asset | h | split | regime | n | mean(vol_pts) "
            "| median(vol_pts) | pos_rate"
        )
        lines.append("---|---|---|---|---|---|---|---")
        for s in vrp_summary:
            lines.append(
                f"{s['asset']} | {s['h']} | {s['split']} | {s['regime']} | "
                f"{s['n_obs']} | {_fmt(s['mean_vol_pts'], 2)} | "
                f"{_fmt(s['median_vol_pts'], 2)} | {_fmt(s['pos_rate'], 2)}"
            )
        lines.append("")
    lines.append("compact_json: " + json.dumps(compact, default=str, allow_nan=False))
    return "\n".join(lines)
