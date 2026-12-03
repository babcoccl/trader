"""Sweep-level anti-overfitting validation tools (P4.0c).

Pure-NumPy/pandas implementations of:

* White's Reality Check and the Romano-Wolf stepdown bootstrap for
  sweep-level multiple-testing control across a matrix of strategy returns.
* Parameter stability plateau evaluation: run a small Cartesian grid of
  parameter neighbours sharing one weights cache and measure how much of
  the base configuration's OOS Sharpe survives perturbation.
* Unanchored rolling walk-forward analysis (WFE) on a fixed parameter
  set: rolling IS/OOS windows over the equity curve, stitching the OOS
  segments to measure out-of-sample efficiency.

No scipy / statsmodels: numpy, pandas and stdlib only.
"""

import itertools
import math
from typing import Any

import numpy as np
import pandas as pd

from trader.api.schemas import BacktestParams
from trader.backtest import service

MAX_PLATEAU_COMBOS = 64


def reality_check_romano_wolf(
    returns_matrix: pd.DataFrame,
    *,
    n_boot: int = 500,
    block_size: int = 10,
    seed: int = 42,
) -> dict[str, Any]:
    """Circular block bootstrap White's Reality Check + Romano-Wolf stepdown.

    ``returns_matrix`` columns are strategy names, rows are periodic returns.
    Returns a dict with ``white_rc_p`` (the sweep-level Reality Check
    p-value), ``romano_wolf_p`` (per-strategy stepdown p-values keyed by
    column name), ``n_strategies`` and ``n_obs``.
    """
    cols = list(returns_matrix.columns)
    df = returns_matrix.dropna(how="all").fillna(0.0)
    r = df.to_numpy(dtype=float)
    t_len, k = r.shape
    if t_len < 20 or k < 1:
        return {
            "white_rc_p": 1.0,
            "romano_wolf_p": {c: 1.0 for c in cols},
            "n_strategies": k,
            "n_obs": t_len,
        }

    def _tstats(x: np.ndarray) -> np.ndarray:
        mean = x.mean(axis=0)
        std = x.std(axis=0, ddof=1)
        n = x.shape[0]
        out = np.zeros(x.shape[1], dtype=float)
        ok = std > 1e-15
        out[ok] = mean[ok] / std[ok] * math.sqrt(n)
        return out

    t_obs = _tstats(r)
    r_null = r - r.mean(axis=0, keepdims=True)

    rng = np.random.default_rng(seed)
    n_blocks = int(math.ceil(t_len / block_size))
    t_boot = np.zeros((n_boot, k), dtype=float)
    for b in range(n_boot):
        starts = rng.integers(0, t_len, size=n_blocks)
        # Circular block bootstrap: each block wraps around the end of the sample.
        idx = np.concatenate([(np.arange(s, s + block_size) % t_len) for s in starts])[
            :t_len
        ]
        sample = r_null[idx, :]
        t_boot[b, :] = _tstats(sample)

    max_boot = t_boot.max(axis=1)
    white_rc_p = float((1 + np.sum(max_boot >= t_obs.max())) / (n_boot + 1))

    order = np.argsort(-t_obs)
    active: set[int] = set(range(k))
    rw_p = np.ones(k, dtype=float)
    prev_p = 0.0
    for idx in order:
        cols_active = sorted(active)
        max_s = t_boot[:, cols_active].max(axis=1)
        p_raw = float((1 + np.sum(max_s >= t_obs[idx])) / (n_boot + 1))
        p_adj = max(prev_p, p_raw)
        rw_p[idx] = p_adj
        prev_p = p_adj
        active.discard(idx)

    return {
        "white_rc_p": white_rc_p,
        "romano_wolf_p": {cols[i]: float(rw_p[i]) for i in range(k)},
        "n_strategies": k,
        "n_obs": t_len,
    }


def plateau_stability(
    base_params: BacktestParams,
    param_grid: dict[str, list[Any]],
    *,
    oos_split: str = "oos_2022_plus",
) -> dict[str, Any]:
    """Evaluate a Cartesian grid of parameter neighbours on one weights cache.

    Runs ``service.execute_backtest`` on the base parameters and each grid
    combination (grid values merged into ``params``), extracting OOS Sharpe
    and CAGR from ``compact_summary["splits"]`` (falling back to
    ``"oos_2024_plus"`` when ``oos_split`` is absent). Raises ``ValueError``
    if the Cartesian product exceeds 64 combinations.
    """
    keys = sorted(param_grid)
    values = [param_grid[k] for k in keys]
    n_combos = math.prod(len(v) for v in values) if values else 1
    if n_combos > MAX_PLATEAU_COMBOS:
        raise ValueError(
            f"param grid has {n_combos} combinations; cap is {MAX_PLATEAU_COMBOS}"
        )
    combos = list(itertools.product(*values))

    weights_cache: service._WeightsCache = {}

    def _run(params: BacktestParams) -> tuple[float, float]:
        result = service.execute_backtest(
            params.model_copy(update={"include_series": False}),
            weights_cache=weights_cache,
        )
        splits = (result.compact_summary or {}).get("splits") or {}
        split = splits.get(oos_split) or splits.get("oos_2024_plus") or {}
        return float(split.get("sharpe", 0.0)), float(split.get("cagr", 0.0))

    base_sharpe, base_cagr = _run(base_params)

    rows: list[dict[str, Any]] = []
    for combo in combos:
        override = dict(zip(keys, combo, strict=True))
        merged = {**base_params.params, **override}
        run_params = base_params.model_copy(update={"params": merged})
        sharpe, cagr = _run(run_params)
        rows.append({"params": override, "sharpe": sharpe, "cagr": cagr})

    sharpes = [r["sharpe"] for r in rows]
    cagrs = [r["cagr"] for r in rows]
    median_sharpe = float(np.median(sharpes)) if sharpes else 0.0
    min_sharpe = float(min(sharpes)) if sharpes else 0.0
    pct_profitable = float(np.mean([c > 0.0 for c in cagrs])) if cagrs else 0.0
    sharpe_retention = median_sharpe / base_sharpe if base_sharpe > 0 else 0.0
    verdict = (
        "PASS" if (pct_profitable >= 0.70 and sharpe_retention >= 0.65) else "FAIL"
    )
    return {
        "n_combos": len(combos),
        "base_sharpe": base_sharpe,
        "base_cagr": base_cagr,
        "median_sharpe": median_sharpe,
        "min_sharpe": min_sharpe,
        "pct_profitable": pct_profitable,
        "sharpe_retention": sharpe_retention,
        "verdict": verdict,
        "rows": rows,
    }


def unanchored_wfa(
    params: BacktestParams,
    *,
    is_days: int = 730,
    oos_days: int = 365,
    step_days: int = 365,
) -> dict[str, Any]:
    """Unanchored rolling IS/OOS walk-forward analysis on a fixed parameter set.

    Runs ``execute_backtest`` once with ``include_series=True`` and slices
    the resulting equity curve into rolling windows: ``[w, w + is_days)`` is
    the in-sample segment, ``[w + is_days, w + is_days + oos_days)`` the
    out-of-sample segment, advancing ``w`` by ``step_days``. OOS segments
    are stitched sequentially into one return stream; the walk-forward
    efficiency is ``stitched_oos_cagr / mean_is_cagr``.
    """
    result = service.execute_backtest(
        params.model_copy(update={"include_series": True})
    )
    points = result.timeseries_data
    if not points:
        raise ValueError("backtest produced no timeseries data")
    idx = pd.to_datetime([p.timestamp for p in points])
    equity = pd.Series([float(p.equity) for p in points], index=idx).sort_index()
    # Intraday strategies emit several bars per date: keep the last bar of
    # each day so window math uses end-of-day equity marks.
    equity = equity[~equity.index.duplicated(keep="last")]
    n = len(equity)

    def _cagr(seg: pd.Series) -> float:
        if len(seg) < 2 or float(seg.iloc[0]) <= 0.0:
            return 0.0
        days = max(1, (seg.index[-1] - seg.index[0]).days)
        growth = float(seg.iloc[-1]) / float(seg.iloc[0])
        if growth <= 0.0:
            return -1.0
        return float(growth ** (365.0 / days) - 1.0)

    windows: list[dict[str, Any]] = []
    is_cagrs: list[float] = []
    oos_ret_segments: list[pd.Series] = []
    oos_calendar_days: list[int] = []
    w = 0
    while w + is_days + oos_days <= n:
        is_seg = equity.iloc[w : w + is_days]
        oos_seg = equity.iloc[w + is_days : w + is_days + oos_days]
        is_cagr = _cagr(is_seg)
        oos_cagr = _cagr(oos_seg)
        # Anchor on the last IS bar so the first OOS day's return is included.
        oos_anchored = equity.iloc[w + is_days - 1 : w + is_days + oos_days]
        oos_ret_segments.append(oos_anchored.pct_change().dropna())
        # Elapsed calendar days spanned by the anchored OOS returns. On
        # weekday-only curves (options session marks) this is ~7/5 times the
        # bar count, so annualizing by calendar time avoids over-annualizing.
        span_days = (oos_seg.index[-1] - oos_anchored.index[0]).days
        oos_calendar_days.append(max(1, span_days))
        is_cagrs.append(is_cagr)
        windows.append(
            {
                "is_start": is_seg.index[0].date().isoformat(),
                "is_end": is_seg.index[-1].date().isoformat(),
                "oos_start": oos_seg.index[0].date().isoformat(),
                "oos_end": oos_seg.index[-1].date().isoformat(),
                "is_cagr": is_cagr,
                "oos_cagr": oos_cagr,
                "oos_positive": bool(oos_cagr > 0.0),
            }
        )
        w += step_days

    if not windows:
        return {
            "n_windows": 0,
            "wfe": 0.0,
            "stitched_oos_cagr": 0.0,
            "stitched_oos_max_dd": 0.0,
            "pct_positive_oos": 0.0,
            "windows": [],
        }

    stitched = pd.concat(oos_ret_segments)
    stitched = stitched[np.isfinite(stitched)]
    if len(stitched) > 0:
        growth_path = (1.0 + stitched).cumprod()
        total_days = float(sum(oos_calendar_days))
        if total_days <= 0:
            total_days = float(len(stitched))
        stitched_oos_cagr = float(growth_path.iloc[-1] ** (365.0 / total_days) - 1.0)
        # Prepend the 1.0 starting equity so a drawdown on the first stitched
        # bar counts toward max drawdown.
        path = pd.concat([pd.Series([1.0]), growth_path], ignore_index=True)
        peaks = path.cummax()
        stitched_oos_max_dd = float((path / peaks - 1.0).min())
    else:
        stitched_oos_cagr = 0.0
        stitched_oos_max_dd = 0.0

    mean_is_cagr = float(np.mean(is_cagrs))
    wfe = stitched_oos_cagr / mean_is_cagr if mean_is_cagr > 0 else 0.0
    pct_positive_oos = float(np.mean([win["oos_positive"] for win in windows]))

    return {
        "n_windows": len(windows),
        "wfe": wfe,
        "stitched_oos_cagr": stitched_oos_cagr,
        "stitched_oos_max_dd": stitched_oos_max_dd,
        "pct_positive_oos": pct_positive_oos,
        "windows": windows,
        "mean_is_cagr": mean_is_cagr,
    }
