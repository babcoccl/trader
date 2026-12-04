"""Leak-free residualized historical news event study (Phase 6 Gate 0).

Offline research-only script. It never imports live trading modules, never uses
network services in lexicon/precomputed mode, and lazy-imports ML packages only
inside ``score_headlines_finbert``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from statistics import NormalDist
from typing import Any

import numpy as np
import pandas as pd

from trader.backtest import options_engine, service, sleeves, stats
from trader.backtest.surface_factors import macro_event_flag
from trader.strategy import regime

RISK_FEATURES = (
    "resid_neg_sent",
    "resid_neg_share",
    "resid_tail_neg",
    "resid_vol_shock",
)

BEARISH_WORDS = frozenset(
    {
        "hack",
        "exploit",
        "insolvency",
        "bankrupt",
        "halt",
        "sec",
        "sue",
        "lawsuit",
        "crash",
        "plunge",
        "collapse",
        "depeg",
        "fraud",
        "liquidation",
        "freeze",
        "ban",
        "crackdown",
        "outflow",
        "fomc",
        "hawkish",
    }
)
BULLISH_WORDS = frozenset(
    {
        "approve",
        "approval",
        "inflow",
        "rally",
        "surge",
        "etf",
        "adoption",
        "breakout",
        "bullish",
        "record",
        "launch",
        "partnership",
        "dovish",
        "cut",
    }
)

TIME_COLUMNS = (
    "published_at",
    "published_on",
    "date_time",
    "datetime",
    "timestamp",
    "time_unix",
    "date",
    "created_at",
)
TEXT_COLUMNS = ("title", "headline", "text", "summary", "content", "body")


def _detect_column(columns: Sequence[str], candidates: Sequence[str], kind: str) -> str:
    lookup = {str(c).casefold(): str(c) for c in columns}
    for candidate in candidates:
        if candidate in lookup:
            return lookup[candidate]
    raise ValueError(f"could not auto-detect {kind} column; pass it explicitly")


_DAYFIRST_RE = re.compile(r"(?<!\d)(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})(?!\d)")


def _infer_dayfirst(values: pd.Series) -> bool:
    day_votes = 0
    month_votes = 0
    for text in values.dropna().astype(str).head(1000):
        for match in _DAYFIRST_RE.finditer(text):
            first = int(match.group(1))
            second = int(match.group(2))
            if first > 12 and second <= 12:
                day_votes += 1
            elif second > 12 and first <= 12:
                month_votes += 1
    return day_votes > 0 and month_votes == 0


def _parse_datetime_values(values: pd.Series) -> pd.Series:
    return pd.to_datetime(
        values,
        utc=True,
        errors="coerce",
        format="mixed",
        dayfirst=_infer_dayfirst(values),
    )


def _parse_timestamp_column(values: pd.Series) -> pd.Series:
    numeric = pd.to_numeric(values, errors="coerce")
    nonblank = values.notna() & values.astype(str).str.strip().ne("")
    numeric_like = numeric.notna() & nonblank
    finite_numeric = numeric_like & pd.Series(np.isfinite(numeric), index=values.index)
    text_parsed = _parse_datetime_values(values)

    numeric_parsed = pd.Series(pd.NaT, index=values.index, dtype="datetime64[ns, UTC]")
    numeric_float = numeric.astype(float)
    integer_numeric = finite_numeric & np.isclose(numeric_float % 1.0, 0.0)
    compact_date = integer_numeric & numeric_float.between(19000101.0, 21001231.0)
    unix_seconds = (
        finite_numeric & numeric_float.gt(1e9) & numeric_float.le(1e12) & ~compact_date
    )
    unix_milliseconds = finite_numeric & numeric_float.gt(1e12)
    if compact_date.any():
        compact_text = numeric_float.loc[compact_date].astype(np.int64).astype(str)
        numeric_parsed.loc[compact_date] = pd.to_datetime(
            compact_text, format="%Y%m%d", utc=True, errors="coerce"
        )
    if unix_seconds.any():
        numeric_parsed.loc[unix_seconds] = pd.to_datetime(
            numeric.loc[unix_seconds], unit="s", utc=True, errors="coerce"
        )
    if unix_milliseconds.any():
        numeric_parsed.loc[unix_milliseconds] = pd.to_datetime(
            numeric.loc[unix_milliseconds], unit="ms", utc=True, errors="coerce"
        )
    parsed = numeric_parsed.where(numeric_like, text_parsed)
    return parsed.astype("datetime64[ns, UTC]")


def load_news_csv(
    path: Path,
    *,
    time_col: str | None = None,
    text_col: str | None = None,
) -> tuple[pd.DataFrame, bool]:
    """Return ``(df[published_at, text], is_date_only)`` sorted ascending UTC."""
    raw = pd.read_csv(path)
    if time_col is None:
        time_col = _detect_column(raw.columns, TIME_COLUMNS, "timestamp")
    if text_col is None:
        text_col = _detect_column(raw.columns, TEXT_COLUMNS, "text")
    if time_col not in raw.columns:
        raise ValueError(f"timestamp column not found: {time_col}")
    if text_col not in raw.columns:
        raise ValueError(f"text column not found: {text_col}")

    parsed_times = _parse_timestamp_column(raw[time_col])
    raw_time_text = raw[time_col].astype(str).str.strip()
    numeric_time = pd.to_numeric(raw_time_text, errors="coerce")
    numeric_time_float = numeric_time.astype(float)
    compact_numeric_date = (
        numeric_time.notna()
        & pd.Series(np.isfinite(numeric_time), index=raw_time_text.index)
        & np.isclose(numeric_time_float % 1.0, 0.0)
        & numeric_time_float.between(19000101.0, 21001231.0)
    )
    bare_text_date = raw_time_text.str.fullmatch(
        r"(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4})"
    )
    bare_date = bare_text_date | compact_numeric_date
    timed_text = raw_time_text.str.contains(r"[:T ]", regex=True) | (
        numeric_time.notna() & ~compact_numeric_date
    )
    shift_bare_dates = bool(bare_date.any()) and bool(timed_text.any())
    text_valid = raw[text_col].notna()
    text_series = raw[text_col].fillna("").astype(str).str.strip()
    out = pd.DataFrame(
        {
            "published_at": parsed_times,
            "text": text_series,
            "_text_valid": text_valid,
            "_shift_bare_date": bare_date,
        }
    )
    out = out[out["published_at"].notna() & out["_text_valid"] & (out["text"] != "")]
    dedupe_keys = ["published_at", "text"]
    if shift_bare_dates:
        dedupe_keys.append("_shift_bare_date")
    out = out.drop_duplicates(subset=dedupe_keys)
    if shift_bare_dates:
        bare_rows = out["_shift_bare_date"].astype(bool)
        out.loc[bare_rows, "published_at"] = out.loc[
            bare_rows, "published_at"
        ] + pd.Timedelta(days=1)
    out = out.drop(columns=["_text_valid", "_shift_bare_date"])
    out = out.sort_values("published_at").reset_index(drop=True)
    if out.empty:
        return out, False
    midnight = (
        (out["published_at"].dt.hour == 0)
        & (out["published_at"].dt.minute == 0)
        & (out["published_at"].dt.second == 0)
    )
    return out, bool(float(midnight.mean()) >= 0.98) and not shift_bare_dates


def _score_frame(prob_neg: np.ndarray, prob_pos: np.ndarray) -> pd.DataFrame:
    prob_neg = np.clip(np.asarray(prob_neg, dtype=float), 0.0, 1.0)
    prob_pos = np.clip(np.asarray(prob_pos, dtype=float), 0.0, 1.0)
    return pd.DataFrame(
        {
            "sentiment": prob_pos - prob_neg,
            "prob_neg": prob_neg,
            "prob_pos": prob_pos,
        }
    )


def score_headlines_lexicon(texts: Sequence[str]) -> pd.DataFrame:
    """Zero-dependency smoothed bearish/bullish word-hit scorer."""
    neg = np.zeros(len(texts), dtype=float)
    pos = np.zeros(len(texts), dtype=float)
    for i, text in enumerate(texts):
        words = (
            text.lower().replace("/", " ").replace("-", " ").replace("_", " ").split()
        )
        tokens = [w.strip(".,:;!?()[]{}\"'`“”‘’") for w in words]
        neg[i] = sum(token in BEARISH_WORDS for token in tokens)
        pos[i] = sum(token in BULLISH_WORDS for token in tokens)
    total = neg + pos + 1.0
    return _score_frame((neg + 0.2) / total, (pos + 0.2) / total)


def score_headlines_finbert(
    texts: Sequence[str],
    *,
    model_name: str = "ProsusAI/finbert",
    batch_size: int = 256,
    device: str | None = None,
) -> pd.DataFrame:
    """Score headlines with ProsusAI/finbert; ML imports are intentionally lazy."""
    try:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
    except ImportError as exc:
        raise RuntimeError(
            "FinBERT scoring requires torch and transformers in the runtime "
            "environment, for example: pip install torch transformers. "
            "Use --scorer lexicon or --scorer precomputed for offline CI."
        ) from exc

    if batch_size < 1:
        raise ValueError("batch_size must be >= 1")
    if device is None:
        device = "cuda" if torch.cuda.is_available() else "cpu"
    tokenizer = AutoTokenizer.from_pretrained(model_name)
    model = AutoModelForSequenceClassification.from_pretrained(model_name)
    model.to(device)
    model.eval()

    id2label = {int(k): str(v).casefold() for k, v in model.config.id2label.items()}
    pos_ids = [i for i, label in id2label.items() if "positive" in label]
    neg_ids = [i for i, label in id2label.items() if "negative" in label]
    if not pos_ids or not neg_ids:
        raise RuntimeError(f"model labels lack positive/negative entries: {id2label}")

    total_texts = len(texts)
    prob_pos = np.zeros(total_texts, dtype=float)
    prob_neg = np.zeros(total_texts, dtype=float)
    print(
        f"[finbert] scoring {total_texts:,} headlines on {device} "
        f"(batch_size={batch_size})...",
        file=sys.stderr,
        flush=True,
    )
    with torch.inference_mode():
        for batch_idx, start in enumerate(range(0, total_texts, batch_size), start=1):
            batch = [
                ""
                if (item is None or (isinstance(item, float) and math.isnan(item)))
                else str(item)
                for item in texts[start : start + batch_size]
            ]
            encoded = tokenizer(
                batch,
                padding=True,
                truncation=True,
                max_length=512,
                return_tensors="pt",
            )
            encoded = {k: v.to(device) for k, v in encoded.items()}
            use_fp16 = device.startswith("cuda")
            if use_fp16:
                with torch.autocast(device_type="cuda", dtype=torch.float16):
                    logits = model(**encoded).logits
            else:
                logits = model(**encoded).logits
            probs = torch.softmax(logits.float(), dim=-1).detach().cpu().numpy()
            end = start + len(batch)
            prob_pos[start:end] = probs[:, pos_ids].sum(axis=1)
            prob_neg[start:end] = probs[:, neg_ids].sum(axis=1)
            if batch_idx % 20 == 0 or end == total_texts:
                pct = 100.0 * end / max(total_texts, 1)
                print(
                    f"[finbert] {end:,}/{total_texts:,} ({pct:.1f}%)",
                    file=sys.stderr,
                    flush=True,
                )
    return _score_frame(prob_neg, prob_pos)


def aggregate_daily_news(
    scored_df: pd.DataFrame,
    *,
    cutoff_hour_utc: int = 23,
    cutoff_minute_utc: int = 55,
    is_date_only: bool = False,
) -> pd.DataFrame:
    """Aggregate article scores into decision-day features with zero lookahead."""
    required = {"published_at", "sentiment", "prob_neg", "prob_pos"}
    missing = required.difference(scored_df.columns)
    if missing:
        raise ValueError(f"scored_df missing columns: {sorted(missing)}")
    if scored_df.empty:
        raise ValueError("scored_df is empty")

    ts = pd.to_datetime(scored_df["published_at"], utc=True, errors="coerce")
    work = scored_df.loc[ts.notna()].copy()
    ts = ts.loc[ts.notna()]
    if is_date_only:
        decision_day = ts.dt.normalize() + pd.Timedelta(days=1)
    else:
        minute_of_day = ts.dt.hour * 60 + ts.dt.minute
        cutoff_minute = cutoff_hour_utc * 60 + cutoff_minute_utc
        decision_day = ts.dt.normalize() + pd.to_timedelta(
            (minute_of_day > cutoff_minute).astype(int), unit="D"
        )
    work["decision_day"] = decision_day.dt.tz_localize(None)

    grouped = work.groupby("decision_day", sort=True)
    count = grouped.size().astype(float).rename("article_count")
    calendar = pd.date_range(count.index.min(), count.index.max(), freq="D")
    count = count.reindex(calendar, fill_value=0.0)
    sent_mean = grouped["sentiment"].mean().reindex(calendar)
    neg_share = (
        (work["prob_neg"] >= 0.50)
        .groupby(work["decision_day"])
        .mean()
        .reindex(calendar)
    )
    tail_neg = grouped["sentiment"].quantile(0.10).reindex(calendar)
    log_cnt = np.log1p(count)
    roll_mean = log_cnt.rolling(30, min_periods=14).mean()
    roll_std = log_cnt.rolling(30, min_periods=14).std()
    vol_shock = (log_cnt - roll_mean) / roll_std.where(roll_std > 1e-12)

    out = pd.DataFrame(
        {
            "news_sent_mean": sent_mean,
            "news_neg_share": neg_share,
            "news_tail_neg_p10": tail_neg,
            "news_vol_shock_z": vol_shock,
        },
        index=calendar,
    )
    out.index.name = "decision_day"
    return out


def causal_residualize(
    feature: pd.Series,
    controls: pd.DataFrame,
    *,
    window: int = 252,
    min_periods: int = 90,
    ridge: float = 1e-6,
) -> tuple[pd.Series, float]:
    """Strictly causal rolling OLS residualization via NumPy ridge solve.

    At day ``t``, fits beta ONLY on trailing finite rows ``[max(0, t-window) : t]``
    (strictly excluding ``t``), then returns ``(resid_series, r_squared)``.
    """
    if window < 1:
        raise ValueError("window must be >= 1")
    if min_periods < 1:
        raise ValueError("min_periods must be >= 1")
    aligned = pd.concat([feature.rename("y"), controls], axis=1)
    y = aligned["y"].astype(float)
    x_df = aligned.drop(columns=["y"]).astype(float)
    resid = pd.Series(np.nan, index=aligned.index, dtype=float)

    x_all = x_df.to_numpy(dtype=float)
    y_all = y.to_numpy(dtype=float)
    n = len(aligned)
    k = x_all.shape[1]
    eye = np.eye(k + 1, dtype=float)
    for t in range(n):
        x_t = x_all[t]
        if not np.isfinite(y_all[t]) or not np.all(np.isfinite(x_t)):
            continue
        lo = max(0, t - window)
        x_win_raw = x_all[lo:t]
        y_win_raw = y_all[lo:t]
        finite = np.isfinite(y_win_raw) & np.all(np.isfinite(x_win_raw), axis=1)
        if int(finite.sum()) < min_periods:
            continue
        x_win = x_win_raw[finite]
        y_win = y_win_raw[finite]
        x_design = np.column_stack([np.ones(len(x_win)), x_win])
        x_row = np.concatenate([[1.0], x_t])
        try:
            beta = np.linalg.solve(
                x_design.T @ x_design + ridge * eye, x_design.T @ y_win
            )
        except np.linalg.LinAlgError:
            continue
        resid.iloc[t] = y_all[t] - float(x_row @ beta)

    valid = resid.notna() & y.notna()
    if int(valid.sum()) >= 3:
        y_valid = y.loc[valid].to_numpy(dtype=float)
        r_valid = resid.loc[valid].to_numpy(dtype=float)
        var_y = float(np.var(y_valid))
        r_squared = 0.0 if var_y <= 1e-15 else 1.0 - float(np.var(r_valid)) / var_y
        r_squared = float(np.clip(r_squared, -1.0, 1.0))
    else:
        r_squared = 0.0
    return resid, r_squared


def spearman_ic_neff(
    x: pd.Series, y: pd.Series, horizon: int
) -> dict[str, float | int | None]:
    """Pure-NumPy/pandas Spearman IC with horizon-deflated effective observations."""
    pair = pd.concat([x.rename("x"), y.rename("y")], axis=1).replace(
        [np.inf, -np.inf], np.nan
    )
    pair = pair.dropna()
    n = int(len(pair))
    if n < 4 or pair["x"].nunique() < 2 or pair["y"].nunique() < 2:
        return {"n": n, "ic": None, "t_eff": None, "p": None}
    rx = pair["x"].rank(method="average")
    ry = pair["y"].rank(method="average")
    ic = float(rx.corr(ry))
    if not math.isfinite(ic):
        return {"n": n, "ic": None, "t_eff": None, "p": None}
    n_eff = n / max(1, horizon)
    if n_eff <= 2:
        return {"n": n, "ic": ic, "t_eff": None, "p": None}
    t_eff = ic * math.sqrt((n_eff - 2) / max(1e-12, 1.0 - ic**2))
    p = 2.0 * (1.0 - NormalDist().cdf(abs(t_eff)))
    return {"n": n, "ic": ic, "t_eff": float(t_eff), "p": float(p)}


def auroc_and_perm_p(
    scores: Sequence[float] | pd.Series,
    binary_labels: Sequence[int] | pd.Series,
    *,
    n_perms: int = 2000,
    seed: int = 42,
) -> dict[str, float | int | None]:
    """Mann-Whitney AUROC plus a seeded one-sided permutation p-value."""
    pair = pd.DataFrame({"score": scores, "label": binary_labels}).replace(
        [np.inf, -np.inf], np.nan
    )
    pair = pair.dropna()
    pair = pair[pair["label"].isin([0, 1, 0.0, 1.0])]
    n = int(len(pair))
    if n == 0:
        return {"n": 0, "auroc": None, "p_perm": None}
    labels = pair["label"].astype(int).to_numpy()
    score_values = pair["score"].astype(float).to_numpy()
    n_pos = int((labels == 1).sum())
    n_neg = int((labels == 0).sum())
    if n_pos == 0 or n_neg == 0:
        return {"n": n, "auroc": None, "p_perm": None}

    ranks = pd.Series(score_values).rank(method="average").to_numpy()
    sum_pos = float(ranks[labels == 1].sum())
    auroc = (sum_pos - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)
    rng = np.random.default_rng(seed)
    count = 0
    for _ in range(n_perms):
        perm_labels = rng.permutation(labels)
        sum_pos_perm = float(ranks[perm_labels == 1].sum())
        perm_auroc = (sum_pos_perm - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)
        if perm_auroc >= auroc - 1e-15:
            count += 1
    p_perm = (1.0 + count) / (1.0 + n_perms)
    return {"n": n, "auroc": float(auroc), "p_perm": float(p_perm)}


def _fixture_inputs() -> tuple[pd.DataFrame, pd.DataFrame | None]:
    _, _, _, closes = service._load_fixture_ohlc(str(service.FIXTURE))
    dvol = service.load_vol_index()
    closes.index = pd.DatetimeIndex(closes.index).normalize()
    if dvol is not None:
        dvol.index = pd.DatetimeIndex(dvol.index).normalize()
    return closes, dvol


def _build_controls(
    closes: pd.DataFrame,
    dvol: pd.DataFrame | None,
    macro_events: pd.DataFrame | None,
    index: pd.DatetimeIndex,
) -> pd.DataFrame:
    close = closes["BTC-USD"].astype(float).reindex(index)
    controls = pd.DataFrame(index=index)
    controls["r_1d"] = np.log(close / close.shift(1))
    controls["r_5d"] = np.log(close / close.shift(5))
    controls["r_20d"] = np.log(close / close.shift(20))

    if dvol is not None and "BTC-USD_dvol_close" in dvol.columns:
        dvol_close = (
            dvol["BTC-USD_dvol_close"].astype(float).reindex(index).ffill(limit=3)
        )
        controls["dvol_close"] = dvol_close
        controls["dvol_pct"] = dvol_close.rolling(252, min_periods=60).rank(pct=True)

    labels = sleeves.rules_on(sleeves.regime_anchor(closes)).map(regime.trend)
    labels = labels.reindex(index)
    controls["is_uptrend"] = (labels == "uptrend").astype(float)
    controls["is_downtrend"] = (labels == "downtrend").astype(float)

    if macro_events is not None and not macro_events.empty:
        controls["is_macro_event"] = macro_event_flag(
            index, macro_events, pre_days=1, post_days=0
        ).reindex(index)
    return controls


def _rolling_z_lagged(feature: pd.Series) -> pd.Series:
    mean = feature.rolling(252).mean()
    std = feature.rolling(252).std()
    z = (feature - mean) / std.where(std > 1e-12)
    return z.shift(1)


def _split_mask(index: pd.Index, oos_start: str) -> tuple[pd.Series, pd.Series]:
    idx = pd.DatetimeIndex(index)
    cutoff = pd.Timestamp(oos_start)
    return pd.Series(idx < cutoff, index=idx), pd.Series(idx >= cutoff, index=idx)


def _finite_xy(x: pd.Series, y: pd.Series) -> tuple[pd.Series, pd.Series]:
    pair = pd.concat([x.rename("x"), y.rename("y")], axis=1).replace(
        [np.inf, -np.inf], np.nan
    )
    pair = pair.dropna()
    return pair["x"], pair["y"]


def _permute_veto_value(
    values: np.ndarray,
    veto: np.ndarray,
    *,
    n_perms: int = 2000,
    seed: int = 42,
) -> tuple[float | None, float | None, float | None, float | None]:
    finite = np.isfinite(values) & np.isfinite(veto.astype(float))
    values = values[finite]
    veto = veto[finite].astype(bool)
    if len(values) < 4 or not veto.any() or veto.all():
        return None, None, None, None
    kept_mean = float(np.mean(values[~veto]))
    vetoed_mean = float(np.mean(values[veto]))
    observed = kept_mean - vetoed_mean
    rng = np.random.default_rng(seed)
    count = 0
    for _ in range(n_perms):
        perm = rng.permutation(veto)
        perm_val = float(np.mean(values[~perm]) - np.mean(values[perm]))
        if perm_val >= observed - 1e-15:
            count += 1
    p_value = (1.0 + count) / (1.0 + n_perms)
    return observed, p_value, kept_mean, vetoed_mean


def _options_cycles(
    closes: pd.DataFrame,
    dvol: pd.DataFrame | None,
    start: pd.Timestamp,
    end: pd.Timestamp,
) -> pd.Series:
    if dvol is None or "BTC-USD_dvol_close" not in dvol.columns:
        return pd.Series(dtype=float)
    intraday = service.load_intraday()
    if intraday is None or "BTC-USD" not in intraday:
        return pd.Series(dtype=float)
    close = closes["BTC-USD"].astype(float)
    spot_us = options_engine.us_session_close_prices(intraday["BTC-USD"], close)
    dvol_close = dvol["BTC-USD_dvol_close"].astype(float)
    entry_signal = sleeves.vol_vrp_entry_signal(
        closes, dvol, allowed_regimes=("uptrend", "mixed")
    )
    structure_series = sleeves.vol_vrp_regime_structure(closes)
    meta = options_engine.run_defined_risk_options(
        spot_us,
        dvol_close,
        entry_signal,
        structure_series=structure_series,
        max_loss_pct=0.05,
        collateral_apy=0.04,
        start=str(start.date()),
        end=str(end.date()),
    )
    cycles = meta.cycle_returns.copy()
    cycles.index = pd.DatetimeIndex(cycles.index).normalize()
    return cycles.astype(float)


def _veto_rows(
    residual: pd.Series,
    values: pd.Series,
    *,
    z_thresh: float,
) -> dict[str, float | int | None]:
    z_lag = _rolling_z_lagged(residual)
    pair = pd.concat(
        [values.rename("value"), z_lag.rename("z")], axis=1, sort=False
    ).replace([np.inf, -np.inf], np.nan)
    pair = pair.dropna()
    if pair.empty:
        return {
            "n_cycles": 0,
            "n_vetoed": 0,
            "mean_kept_bps": None,
            "mean_vetoed_bps": None,
            "veto_value_bps": None,
            "p_veto": None,
        }
    veto = (pair["z"] >= z_thresh).to_numpy(dtype=bool)
    values = pair["value"].to_numpy(dtype=float)
    value, p_value, kept, vetoed = _permute_veto_value(values, veto)
    row: dict[str, float | int | None] = {
        "n_cycles": int(len(pair)),
        "n_vetoed": int(veto.sum()),
        "mean_kept_bps": None if kept is None else kept * 10000.0,
        "mean_vetoed_bps": None if vetoed is None else vetoed * 10000.0,
        "veto_value_bps": None if value is None else value * 10000.0,
        "p_veto": p_value,
    }
    return row


def _prefix_veto_row(
    row: dict[str, float | int | None], prefix: str
) -> dict[str, float | int | None]:
    return {f"{prefix}_{key}": value for key, value in row.items()}


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_safe(v) for v in value]
    if isinstance(value, tuple):
        return [_json_safe(v) for v in value]
    if isinstance(value, np.bool_ | bool):
        return bool(value)
    if isinstance(value, np.integer | int):
        return int(value)
    if isinstance(value, np.floating | float):
        number = float(value)
        return number if math.isfinite(number) else None
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    return value


def _apply_qvalues(rows: list[dict[str, Any]], p_key: str, q_key: str) -> None:
    qvalues = stats.benjamini_hochberg_fdr([row.get(p_key) for row in rows])
    for row, qvalue in zip(rows, qvalues, strict=True):
        row[q_key] = qvalue


def evaluate_news_study(
    scored_df: pd.DataFrame,
    *,
    closes: pd.DataFrame | None = None,
    dvol: pd.DataFrame | None = None,
    macro_events: pd.DataFrame | None = None,
    is_date_only: bool = False,
    oos_start: str = "2024-01-01",
    z_thresh: float = 1.5,
    include_options: bool = True,
) -> dict[str, Any]:
    """Run residualization, Tests A/B/C, and the automated Gate 0 verdict."""
    if closes is None:
        fixture_closes, fixture_dvol = _fixture_inputs()
        closes = fixture_closes
        if dvol is None:
            dvol = fixture_dvol
    closes = closes.copy()
    closes.index = pd.DatetimeIndex(closes.index).normalize()
    if dvol is not None:
        dvol = dvol.copy()
        dvol.index = pd.DatetimeIndex(dvol.index).normalize()

    features = aggregate_daily_news(scored_df, is_date_only=is_date_only)
    market_index = pd.DatetimeIndex(closes.index).normalize()
    controls = _build_controls(closes, dvol, macro_events, market_index)

    residual_map: dict[str, pd.Series] = {}
    r_squared: dict[str, float] = {}
    orientations = {
        "resid_neg_sent": ("news_sent_mean", -1.0),
        "resid_neg_share": ("news_neg_share", 1.0),
        "resid_tail_neg": ("news_tail_neg_p10", -1.0),
        "resid_vol_shock": ("news_vol_shock_z", 1.0),
    }
    for out_name, (raw_name, sign) in orientations.items():
        raw = features[raw_name].reindex(market_index)
        resid, rsq = causal_residualize(raw, controls)
        residual_map[out_name] = sign * resid
        r_squared[raw_name] = float(rsq)

    close = closes["BTC-USD"].astype(float)
    ret_1d = close.pct_change()
    forward_returns = {h: close.shift(-h) / close - 1.0 for h in (1, 3, 5, 10)}
    rv2 = ret_1d.pow(2)
    forward_rv: dict[int, pd.Series] = {}
    trailing_rv: dict[int, pd.Series] = {}
    for h in (5, 7):
        fwd_rv2 = sum(ret_1d.shift(-k).pow(2) for k in range(1, h + 1)) / h
        forward_rv[h] = np.sqrt(fwd_rv2 * 365.0)
        trailing_rv[h] = np.sqrt(rv2.rolling(h).mean() * 365.0)
    is_mask, oos_mask = _split_mask(market_index, oos_start)

    test_a_rows: list[dict[str, Any]] = []
    for feature_name, resid in residual_map.items():
        sig = resid.shift(1)
        for horizon, fwd_ret in forward_returns.items():
            x, y = _finite_xy(sig, fwd_ret)
            x_is = x.loc[is_mask.reindex(x.index, fill_value=False)]
            y_is = y.loc[x_is.index]
            x_oos = x.loc[oos_mask.reindex(x.index, fill_value=False)]
            y_oos = y.loc[x_oos.index]
            is_stats = spearman_ic_neff(x_is, y_is, horizon)
            oos_stats = spearman_ic_neff(x_oos, y_oos, horizon)
            is_ic = is_stats["ic"]
            oos_ic = oos_stats["ic"]
            same_sign = bool(
                is_ic is not None
                and oos_ic is not None
                and is_ic != 0.0
                and oos_ic != 0.0
                and math.copysign(1.0, float(is_ic))
                == math.copysign(1.0, float(oos_ic))
            )
            test_a_rows.append(
                {
                    "test": "directional_forward_return",
                    "feature": feature_name,
                    "horizon": horizon,
                    "is_ic": is_ic,
                    "oos_ic": oos_ic,
                    "oos_t_eff": oos_stats["t_eff"],
                    "oos_p": oos_stats["p"],
                    "oos_q": None,
                    "same_sign": same_sign,
                }
            )
    _apply_qvalues(test_a_rows, "oos_p", "oos_q")

    test_b_rows: list[dict[str, Any]] = []
    for feature_name, resid in residual_map.items():
        sig = resid.shift(1)
        for horizon in (5, 7):
            rv_jump = forward_rv[horizon] - trailing_rv[horizon]
            x, y = _finite_xy(sig, rv_jump)
            x_is = x.loc[is_mask.reindex(x.index, fill_value=False)]
            y_is = y.loc[x_is.index]
            x_oos = x.loc[oos_mask.reindex(x.index, fill_value=False)]
            y_oos = y.loc[x_oos.index]
            is_stats = spearman_ic_neff(x_is, y_is, horizon)
            oos_stats = spearman_ic_neff(x_oos, y_oos, horizon)
            is_ic = is_stats["ic"]
            oos_ic = oos_stats["ic"]
            test_b_rows.append(
                {
                    "test": "forward_volatility_jump",
                    "feature": feature_name,
                    "horizon": horizon,
                    "is_ic": is_ic,
                    "oos_ic": oos_ic,
                    "oos_t_eff": oos_stats["t_eff"],
                    "oos_p": oos_stats["p"],
                    "oos_q": None,
                    "same_sign": bool(
                        is_ic is not None
                        and oos_ic is not None
                        and is_ic != 0.0
                        and oos_ic != 0.0
                        and math.copysign(1.0, float(is_ic))
                        == math.copysign(1.0, float(oos_ic))
                    ),
                }
            )
    vol_rows = [row for row in test_b_rows if row["test"] == "forward_volatility_jump"]
    _apply_qvalues(vol_rows, "oos_p", "oos_q")

    crash_thresholds = {5: -0.05, 7: -0.07}
    crash_returns = {h: close.shift(-h) / close - 1.0 for h in (5, 7)}
    for feature_name, resid in residual_map.items():
        sig = resid.shift(1)
        for horizon, threshold in crash_thresholds.items():
            forward = crash_returns[horizon]
            labels = pd.Series(np.nan, index=forward.index, dtype=float)
            observed = forward.notna()
            labels.loc[observed] = (forward.loc[observed] <= threshold).astype(float)
            x, y = _finite_xy(sig, labels)
            target_row: dict[str, Any] = {
                "test": "tail_crash_auroc",
                "feature": feature_name,
                "horizon": horizon,
                "threshold": threshold,
            }
            for split_name, mask in (("is", is_mask), ("oos", oos_mask)):
                selected = mask.reindex(x.index, fill_value=False)
                result = auroc_and_perm_p(
                    x.loc[selected], y.loc[selected], n_perms=2000, seed=42
                )
                target_row[f"{split_name}_auroc"] = result["auroc"]
                target_row[f"{split_name}_p_perm"] = result["p_perm"]
                target_row[f"{split_name}_n"] = result["n"]
            test_b_rows.append(target_row)

    test_c_rows: list[dict[str, Any]] = []
    if include_options:
        valid_news = features.dropna(how="all")
        if not valid_news.empty:
            opt_start = max(
                market_index.min(), valid_news.index.min() - pd.Timedelta(days=10)
            )
            opt_end = min(
                market_index.max(), valid_news.index.max() + pd.Timedelta(days=14)
            )
            cycles = _options_cycles(closes, dvol, opt_start, opt_end)
        else:
            cycles = pd.Series(dtype=float)
        labels = sleeves.rules_on(sleeves.regime_anchor(closes)).map(regime.trend)
        active_long = labels.isin(["uptrend", "mixed"]).astype(float)
        composite_values = (crash_returns[5]).where(active_long == 1.0)

        finite_values, _ = _finite_xy(composite_values, composite_values)
        for feature_name, resid in residual_map.items():
            cycles_in_range = cycles.copy()
            if not cycles_in_range.empty:
                cycles_in_range = cycles_in_range.loc[
                    cycles_in_range.index.isin(market_index)
                ]
            strategy_values = {
                "vol_vrp_regime_options_veto": cycles_in_range,
                "regime_composite_veto": finite_values,
            }
            for test_name, values in strategy_values.items():
                row: dict[str, Any] = {"test": test_name, "feature": feature_name}
                for split_name, mask in (("is", is_mask), ("oos", oos_mask)):
                    selected = values.loc[mask.reindex(values.index, fill_value=False)]
                    split_row = _veto_rows(resid, selected, z_thresh=z_thresh)
                    row.update(_prefix_veto_row(split_row, split_name))
                test_c_rows.append(row)

    pass_rows: list[str] = []
    for feature_name in RISK_FEATURES:
        directional = any(
            row["feature"] == feature_name
            and row.get("same_sign") is True
            and row.get("oos_q") is not None
            and float(row["oos_q"]) <= 0.10
            for row in test_a_rows + vol_rows
        )
        crash_rows = [
            row
            for row in test_b_rows
            if row["test"] == "tail_crash_auroc" and row["feature"] == feature_name
        ]
        crash = any(
            row["is_auroc"] is not None
            and float(row["is_auroc"]) > 0.52
            and row["oos_auroc"] is not None
            and float(row["oos_auroc"]) >= 0.62
            and row["oos_p_perm"] is not None
            and float(row["oos_p_perm"]) <= 0.05
            for row in crash_rows
        )
        veto_rows = [
            row
            for row in test_c_rows
            if row["test"] == "vol_vrp_regime_options_veto"
            and row["feature"] == feature_name
        ]
        veto = any(
            row["is_veto_value_bps"] is not None
            and float(row["is_veto_value_bps"]) > 0.0
            and row["oos_veto_value_bps"] is not None
            and float(row["oos_veto_value_bps"]) > 0.0
            and row["oos_n_vetoed"] is not None
            and int(row["oos_n_vetoed"]) >= 5
            and row["oos_p_veto"] is not None
            and float(row["oos_p_veto"]) <= 0.05
            for row in veto_rows
        )
        if directional or crash or veto:
            pass_rows.append(feature_name)

    verdict = "PASS_PROCEED_TO_P4.7A" if pass_rows else "FAIL_SKIP_PHASE6"
    result: dict[str, Any] = {
        "coverage": {
            "news_start": str(pd.DatetimeIndex(features.index).min().date()),
            "news_end": str(pd.DatetimeIndex(features.index).max().date()),
            "n_articles": int(len(scored_df)),
            "is_date_only": bool(is_date_only),
            "oos_start": oos_start,
        },
        "control_r_squared": r_squared,
        "test_a": test_a_rows,
        "test_b": test_b_rows,
        "test_c": test_c_rows,
        "passing_features": pass_rows,
        "verdict": verdict,
    }
    return _json_safe(result)


def _markdown_table(rows: list[dict[str, Any]], columns: Sequence[str]) -> str:
    if not rows:
        return "_No rows._"
    lines = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
    for row in rows:
        vals = []
        for col in columns:
            value = row.get(col)
            if isinstance(value, float):
                vals.append(f"{value:.4g}")
            else:
                vals.append(str(value))
        lines.append("| " + " | ".join(vals) + " |")
    return "\n".join(lines)


def format_markdown(result: dict[str, Any]) -> str:
    """Render clean Markdown summary tables for the CLI."""
    coverage_rows = [result["coverage"]]
    coverage_columns = list(result["coverage"].keys())
    r2_rows = [
        {"feature": k, "control_r2": v} for k, v in result["control_r_squared"].items()
    ]
    parts = [
        "## Data Coverage",
        _markdown_table(coverage_rows, coverage_columns),
        "",
        "## Control R^2",
        _markdown_table(r2_rows, ["feature", "control_r2"]),
        "",
        "## Test A — Directional Forward Return",
        _markdown_table(
            result["test_a"],
            [
                "feature",
                "horizon",
                "is_ic",
                "oos_ic",
                "oos_t_eff",
                "oos_p",
                "oos_q",
                "same_sign",
            ],
        ),
        "",
        "## Test B — Volatility Jump & Tail Crash",
        _markdown_table(
            result["test_b"],
            [
                "test",
                "feature",
                "horizon",
                "is_ic",
                "oos_ic",
                "oos_q",
                "is_auroc",
                "oos_auroc",
                "oos_p_perm",
            ],
        ),
        "",
        "## Test C — Conditional Veto Attribution",
        _markdown_table(
            result["test_c"],
            [
                "test",
                "feature",
                "oos_n_cycles",
                "oos_n_vetoed",
                "oos_veto_value_bps",
                "oos_p_veto",
            ],
        ),
        "",
        "## Final Gate 0 Verdict",
        f"**{result['verdict']}**",
    ]
    return "\n".join(parts)


def _load_cache(path: Path) -> pd.DataFrame:
    cached = pd.read_csv(path, float_precision="round_trip")
    required = {"published_at", "sentiment", "prob_neg", "prob_pos"}
    missing = required.difference(cached.columns)
    if missing:
        raise ValueError(f"cache missing columns: {sorted(missing)}")
    cached["published_at"] = pd.to_datetime(
        cached["published_at"], utc=True, errors="coerce"
    ).astype("datetime64[ns, UTC]")
    return (
        cached.dropna(subset=["published_at"])
        .sort_values("published_at")
        .reset_index(drop=True)
    )


def _cache_metadata_path(path: Path) -> Path:
    return path.with_name(f"{path.name}.meta.json")


def _cache_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _cache_is_date_only(path: Path, scored: pd.DataFrame) -> bool:
    metadata_path = _cache_metadata_path(path)
    if metadata_path.exists():
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        if metadata.get("sha256") == _cache_sha256(path):
            return bool(metadata["is_date_only"])
    cached_midnight = (
        (scored["published_at"].dt.hour == 0)
        & (scored["published_at"].dt.minute == 0)
        & (scored["published_at"].dt.second == 0)
    )
    return bool(float(cached_midnight.mean()) >= 0.98)


def _write_cache(path: Path, scored: pd.DataFrame, *, is_date_only: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    out = scored[["published_at", "sentiment", "prob_neg", "prob_pos"]].copy()
    out["published_at"] = pd.to_datetime(out["published_at"], utc=True).dt.strftime(
        "%Y-%m-%dT%H:%M:%S.%fZ"
    )
    out.to_csv(path, index=False)
    _cache_metadata_path(path).write_text(
        json.dumps({"is_date_only": bool(is_date_only), "sha256": _cache_sha256(path)})
        + "\n",
        encoding="utf-8",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--news-csv", type=Path)
    parser.add_argument(
        "--scorer", choices=("finbert", "lexicon", "precomputed"), default="finbert"
    )
    parser.add_argument("--cache-csv", type=Path)
    parser.add_argument("--force-rescore", action="store_true")
    parser.add_argument("--time-col")
    parser.add_argument("--text-col")
    parser.add_argument("--model", default="ProsusAI/finbert")
    parser.add_argument("--batch-size", type=int, default=256)
    parser.add_argument("--oos-start", default="2024-01-01")
    parser.add_argument("--z-thresh", type=float, default=1.5)
    parser.add_argument("--macro-events-csv", type=Path)
    parser.add_argument("--out-json", type=Path)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    is_date_only = False

    can_use_cache = (
        args.cache_csv is not None
        and args.cache_csv.exists()
        and (args.scorer == "precomputed" or not args.force_rescore)
    )
    if can_use_cache:
        assert args.cache_csv is not None
        scored = _load_cache(args.cache_csv)
        is_date_only = _cache_is_date_only(args.cache_csv, scored)
    else:
        if args.scorer == "precomputed":
            raise ValueError("--scorer precomputed requires an existing --cache-csv")
        if args.news_csv is None:
            raise ValueError("--news-csv is required unless using a precomputed cache")
        news, is_date_only = load_news_csv(
            args.news_csv, time_col=args.time_col, text_col=args.text_col
        )
        if args.scorer == "finbert":
            scores = score_headlines_finbert(
                news["text"].tolist(),
                model_name=args.model,
                batch_size=args.batch_size,
            )
        else:
            scores = score_headlines_lexicon(news["text"].tolist())
        scored = pd.concat([news.reset_index(drop=True), scores], axis=1)
        if args.cache_csv is not None:
            _write_cache(args.cache_csv, scored, is_date_only=is_date_only)

    macro_events = None
    macro_path = args.macro_events_csv
    if macro_path is None and service.MACRO_EVENTS_CSV.exists():
        macro_path = service.MACRO_EVENTS_CSV
    if macro_path is not None and macro_path.exists():
        macro_events = service.load_macro_events(macro_path)

    result = evaluate_news_study(
        scored,
        macro_events=macro_events,
        is_date_only=is_date_only,
        oos_start=args.oos_start,
        z_thresh=args.z_thresh,
    )
    compact = json.dumps(_json_safe(result), allow_nan=False, sort_keys=True)
    print(format_markdown(result))
    print(f"compact_json: {compact}")
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(compact + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
