"""Offline tests for the Phase 6 Gate 0 historical news event study."""

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import scripts.news_event_study as news_study
from scripts.news_event_study import (
    _cache_is_date_only,
    _fixture_inputs,
    _load_cache,
    _write_cache,
    aggregate_daily_news,
    auroc_and_perm_p,
    causal_residualize,
    evaluate_news_study,
    format_markdown,
    load_news_csv,
    score_headlines_lexicon,
)


def _scored_rows(rows: list[tuple[pd.Timestamp, float, float, float]]) -> pd.DataFrame:
    return pd.DataFrame(
        rows,
        columns=["published_at", "sentiment", "prob_neg", "prob_pos"],
    )


def test_point_in_time_cutoff_and_date_only_safety(tmp_path: Path) -> None:
    timed = _scored_rows(
        [
            (pd.Timestamp("2024-06-05 23:50:00Z"), 0.1, 0.2, 0.3),
            (pd.Timestamp("2024-06-05 23:58:00Z"), -0.2, 0.7, 0.1),
        ]
    )
    daily = aggregate_daily_news(timed)
    assert pd.Timestamp("2024-06-05") in daily.index
    assert pd.Timestamp("2024-06-06") in daily.index
    assert daily.loc[pd.Timestamp("2024-06-05"), "news_sent_mean"] == pytest.approx(0.1)
    assert daily.loc[pd.Timestamp("2024-06-06"), "news_sent_mean"] == pytest.approx(
        -0.2
    )

    csv_path = tmp_path / "date_only.csv"
    pd.DataFrame(
        {
            "date": ["2024-06-05", "2024-06-06"],
            "title": ["bitcoin crash", "bitcoin rally"],
        }
    ).to_csv(csv_path, index=False)
    news, is_date_only = load_news_csv(csv_path)
    assert is_date_only is True
    scores = score_headlines_lexicon(news["text"].tolist())
    scored = pd.concat([news.reset_index(drop=True), scores], axis=1)
    date_daily = aggregate_daily_news(scored, is_date_only=is_date_only)
    assert pd.Timestamp("2024-06-05") not in date_daily.index
    assert pd.Timestamp("2024-06-06") in date_daily.index
    assert pd.Timestamp("2024-06-07") in date_daily.index


def test_timestamp_parser_day_first_mixed_precision_and_sparse_formats(
    tmp_path: Path,
) -> None:
    day_first_path = tmp_path / "day_first.csv"
    pd.DataFrame(
        {
            "published_at": ["13/01/2024", "02/01/2024"],
            "title": ["a", "b"],
        }
    ).to_csv(day_first_path, index=False)
    day_first_news, _ = load_news_csv(day_first_path)
    assert day_first_news["published_at"].dt.strftime("%Y-%m-%d").tolist() == [
        "2024-01-02",
        "2024-01-13",
    ]

    mixed_path = tmp_path / "mixed_formats.csv"
    pd.DataFrame(
        {
            "published_at": [1704067200, "2024-01-02T00:00:00Z"],
            "title": ["a", "b"],
        }
    ).to_csv(mixed_path, index=False)
    mixed_news, _ = load_news_csv(mixed_path)
    assert len(mixed_news) == 2
    assert mixed_news["published_at"].dt.year.eq(2024).all()


def test_timestamp_parser_blank_unix_values(tmp_path: Path) -> None:
    unix_path = tmp_path / "unix_blank.csv"
    pd.DataFrame(
        {
            "timestamp": [1704067200, "", 1704153600, None, 1704240000],
            "title": ["a", "blank", "b", "blank", "c"],
        }
    ).to_csv(unix_path, index=False)
    unix_news, _ = load_news_csv(unix_path)
    assert len(unix_news) == 3
    assert unix_news["published_at"].dt.year.eq(2024).all()


def test_timestamp_parser_mixed_iso_precision(tmp_path: Path) -> None:
    iso_path = tmp_path / "mixed_iso.csv"
    pd.DataFrame(
        {
            "published_at": [
                "2024-01-01T00:00:00Z",
                "2024-01-02T00:00:00.123456Z",
            ],
            "title": ["a", "b"],
        }
    ).to_csv(iso_path, index=False)
    iso_news, _ = load_news_csv(iso_path)
    assert len(iso_news) == 2
    assert iso_news.loc[1, "published_at"].microsecond == 123456


def test_timestamp_parser_mixed_units_compact_dates_inf_and_collision(
    tmp_path: Path,
) -> None:
    mixed_path = tmp_path / "mixed_numeric.csv"
    pd.DataFrame(
        {
            "timestamp": [
                "1704067200",
                "1704067200000",
                "20240102",
                "inf",
                "2024-01-03T00:00:00Z",
            ],
            "title": ["seconds", "milliseconds", "compact", "bad", "iso"],
        }
    ).to_csv(mixed_path, index=False)
    mixed_news, _ = load_news_csv(mixed_path)
    assert mixed_news["text"].tolist() == ["seconds", "milliseconds", "compact", "iso"]
    compact_time = mixed_news.loc[
        mixed_news["text"].eq("compact"), "published_at"
    ].iloc[0]
    assert compact_time == pd.Timestamp("2024-01-03T00:00:00Z")

    collision_path = tmp_path / "collision.csv"
    rows_forward = [
        ("2024-01-01", "same headline"),
        ("2024-01-01T00:00:00Z", "same headline"),
    ]
    rows_reverse = list(reversed(rows_forward))
    outputs = []
    for rows in (rows_forward, rows_reverse):
        pd.DataFrame(rows, columns=["published_at", "title"]).to_csv(
            collision_path, index=False
        )
        collision_news, _ = load_news_csv(collision_path)
        outputs.append(collision_news["published_at"].tolist())
    expected = [
        pd.Timestamp("2024-01-01T00:00:00Z"),
        pd.Timestamp("2024-01-02T00:00:00Z"),
    ]
    assert outputs == [expected, expected]

    scores = score_headlines_lexicon(mixed_news["text"].tolist())
    scored = pd.concat([mixed_news.reset_index(drop=True), scores], axis=1)
    cache_path = tmp_path / "mixed_cache.csv"
    _write_cache(cache_path, scored, is_date_only=False)
    cached = _load_cache(cache_path)
    assert cached["published_at"].dt.hour.eq(0).all()
    assert not _cache_is_date_only(cache_path, cached)

    replacement = cached.copy()
    replacement.to_csv(cache_path, index=False)
    assert _cache_is_date_only(cache_path, _load_cache(cache_path))


def test_causal_residualization_zero_lookahead_and_orthogonalization() -> None:
    rng = np.random.default_rng(7)
    dates = pd.date_range("2022-01-01", periods=420, freq="D")
    r_1d = rng.normal(0.0, 0.015, len(dates))
    eps = rng.normal(0.0, 0.006, len(dates))
    feature = pd.Series(2.0 * r_1d + eps, index=dates, name="feature")
    controls = pd.DataFrame({"r_1d": r_1d}, index=dates)

    resid, r_squared = causal_residualize(feature, controls, min_periods=60)
    valid = resid.dropna()
    assert r_squared > 0.50
    assert abs(float(valid.corr(controls["r_1d"].loc[valid.index]))) < 0.20

    mutation_day = dates[300]
    mutated_feature = feature.copy()
    mutated_controls = controls.copy()
    mutated_feature.loc[mutation_day] = 1000.0
    mutated_controls.loc[mutation_day, "r_1d"] = 1000.0
    mutated_resid, _ = causal_residualize(
        mutated_feature, mutated_controls, min_periods=60
    )
    pd.testing.assert_series_equal(
        resid.loc[resid.index < mutation_day],
        mutated_resid.loc[mutated_resid.index < mutation_day],
    )

    next_day = dates[301]
    mutated_feature2 = feature.copy()
    mutated_controls2 = controls.copy()
    mutated_feature2.loc[next_day] = -1000.0
    mutated_controls2.loc[next_day, "r_1d"] = -1000.0
    mutated_resid2, _ = causal_residualize(
        mutated_feature2, mutated_controls2, min_periods=60
    )
    before = resid.loc[:mutation_day]
    after_mutation = mutated_resid2.loc[:mutation_day]
    pd.testing.assert_series_equal(before, after_mutation)


def test_auroc_and_permutation_placebo_math() -> None:
    perfect = auroc_and_perm_p(
        [0.1] * 50 + [0.9] * 20,
        [0] * 50 + [1] * 20,
        n_perms=2000,
        seed=42,
    )
    assert perfect["auroc"] == pytest.approx(1.0)
    assert perfect["p_perm"] is not None
    assert perfect["p_perm"] < 0.01

    rng = np.random.default_rng(123)
    noise_scores = rng.normal(0.0, 1.0, 140)
    noise_labels = np.concatenate([np.zeros(90, dtype=int), np.ones(50, dtype=int)])
    noise = auroc_and_perm_p(noise_scores, noise_labels, n_perms=2000, seed=42)
    assert noise["auroc"] is not None
    assert 0.35 <= noise["auroc"] <= 0.65
    assert noise["p_perm"] is not None
    assert noise["p_perm"] > 0.05


def _synthetic_news_csv(path: Path) -> pd.DataFrame:
    dates = pd.date_range("2023-06-01", periods=500, freq="D")
    titles = []
    for i, day in enumerate(dates):
        if i % 9 == 0:
            title = "bitcoin crash and liquidation fears spread"
        elif i % 11 == 0:
            title = "bitcoin etf approval sparks rally"
        else:
            title = "bitcoin market update"
        titles.append(
            {
                "published_at": (day + pd.Timedelta(hours=10)).strftime(
                    "%Y-%m-%dT%H:%M:%SZ"
                ),
                "title": title,
            }
        )
    raw = pd.DataFrame(titles)
    raw.to_csv(path, index=False)
    return raw


def test_end_to_end_offline_lexicon_and_cache_roundtrip(tmp_path: Path) -> None:
    news_path = tmp_path / "news.csv"
    _synthetic_news_csv(news_path)
    news, is_date_only = load_news_csv(news_path)
    scores = score_headlines_lexicon(news["text"].tolist())
    scored = pd.concat([news.reset_index(drop=True), scores], axis=1)

    closes, dvol = _fixture_inputs()
    closes = closes.loc["2022-06-01":"2024-11-30"]
    assert dvol is not None
    dvol = dvol.loc["2022-06-01":"2024-11-30"]
    result = evaluate_news_study(
        scored,
        closes=closes,
        dvol=dvol,
        is_date_only=is_date_only,
        include_options=True,
    )
    assert result["verdict"] in ("PASS_PROCEED_TO_P4.7A", "FAIL_SKIP_PHASE6")
    json.dumps(result, allow_nan=False)
    markdown = format_markdown(result)
    assert "## Final Gate 0 Verdict" in markdown

    cache_path = tmp_path / "cache.csv"
    _write_cache(cache_path, scored, is_date_only=is_date_only)
    cached = _load_cache(cache_path)
    cols = ["published_at", "sentiment", "prob_neg", "prob_pos"]
    pd.testing.assert_frame_equal(
        cached[cols].reset_index(drop=True),
        scored[cols].reset_index(drop=True),
        check_exact=True,
    )

    cached_result = evaluate_news_study(
        cached,
        closes=closes,
        dvol=dvol,
        is_date_only=is_date_only,
        include_options=False,
    )
    assert cached_result["verdict"] in (
        "PASS_PROCEED_TO_P4.7A",
        "FAIL_SKIP_PHASE6",
    )
    json.dumps(cached_result, allow_nan=False)


def test_options_cycles_match_p42_regime_preset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dates = pd.date_range("2024-01-01", periods=20, freq="D")
    closes = pd.DataFrame(
        {"BTC-USD": np.linspace(100.0, 110.0, len(dates))}, index=dates
    )
    dvol = pd.DataFrame({"BTC-USD_dvol_close": 0.60}, index=dates)
    captured: dict[str, object] = {}

    def fake_entry_signal(
        closes_arg: pd.DataFrame,
        dvol_arg: pd.DataFrame,
        **kwargs: object,
    ) -> pd.Series:
        captured["entry_kwargs"] = kwargs
        return pd.Series(False, index=closes_arg.index, dtype=bool)

    def fake_run_options(*args: object, **kwargs: object) -> SimpleNamespace:
        captured["run_kwargs"] = kwargs
        return SimpleNamespace(cycle_returns=pd.Series(dtype=float))

    monkeypatch.setattr(
        news_study.service,
        "load_intraday",
        lambda: {"BTC-USD": pd.DataFrame({"close": closes["BTC-USD"]}, index=dates)},
    )
    monkeypatch.setattr(
        news_study.options_engine,
        "us_session_close_prices",
        lambda intraday, daily_close: daily_close.copy(),
    )
    monkeypatch.setattr(news_study.sleeves, "vol_vrp_entry_signal", fake_entry_signal)
    monkeypatch.setattr(
        news_study.options_engine, "run_defined_risk_options", fake_run_options
    )

    news_study._options_cycles(closes, dvol, dates[0], dates[-1])
    entry_kwargs = captured["entry_kwargs"]
    run_kwargs = captured["run_kwargs"]
    assert isinstance(entry_kwargs, dict)
    assert isinstance(run_kwargs, dict)
    assert entry_kwargs["allowed_regimes"] == ("uptrend", "mixed")
    assert run_kwargs["max_loss_pct"] == pytest.approx(0.05)
    assert run_kwargs["collateral_apy"] == pytest.approx(0.04)


def _crash_fixture() -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(19)
    dates = pd.date_range("2021-01-01", periods=1350, freq="D")
    log_ret = rng.normal(0.0, 0.0015, len(dates))
    crash_decision_days = list(range(300, 1250, 45))
    for day in crash_decision_days:
        for offset in range(1, 6):
            log_ret[day + offset] += -0.018
    close = pd.Series(100.0 * np.exp(np.cumsum(log_ret)), index=dates)
    closes = pd.DataFrame({"BTC-USD": close}, index=dates)

    rows = []
    for position, day in enumerate(dates):
        stress = any(
            crash_day - 4 <= position <= crash_day for crash_day in crash_decision_days
        )
        if stress:
            rows.append(
                {
                    "published_at": day + pd.Timedelta(hours=10),
                    "sentiment": -0.90,
                    "prob_neg": 0.93,
                    "prob_pos": 0.03,
                }
            )
        else:
            noise = float(rng.normal(0.0, 0.015))
            prob_pos = 0.20 + noise / 2.0
            prob_neg = 0.20 - noise / 2.0
            rows.append(
                {
                    "published_at": day + pd.Timedelta(hours=10),
                    "sentiment": noise,
                    "prob_neg": prob_neg,
                    "prob_pos": prob_pos,
                }
            )
    return closes, pd.DataFrame(rows)


def test_signal_recovery_tail_crash_and_gate_pass() -> None:
    closes, scored = _crash_fixture()
    result = evaluate_news_study(
        scored,
        closes=closes,
        dvol=None,
        oos_start="2024-01-01",
        include_options=False,
    )
    crash_rows = [
        row
        for row in result["test_b"]
        if row["test"] == "tail_crash_auroc"
        and row["feature"] == "resid_neg_sent"
        and row["horizon"] == 5
    ]
    assert len(crash_rows) == 1
    assert crash_rows[0]["oos_auroc"] is not None
    assert crash_rows[0]["oos_auroc"] >= 0.80
    assert crash_rows[0]["oos_p_perm"] is not None
    assert crash_rows[0]["oos_p_perm"] <= 0.05
    assert result["verdict"] == "PASS_PROCEED_TO_P4.7A"


def test_load_news_csv_drops_missing_text_rows(tmp_path: Path) -> None:
    """Missing/NaN headlines must be dropped (not passed as NaN or 'nan' to FinBERT)."""
    csv_path = tmp_path / "missing_titles.csv"
    csv_path.write_text(
        "date,title\n"
        "2024-06-05T10:00:00Z,Bitcoin rallies on ETF inflows\n"
        "2024-06-05T11:00:00Z,\n"
        "2024-06-05T12:00:00Z,   \n"
        "2024-06-05T13:00:00Z,Ethereum volume climbs\n",
        encoding="utf-8",
    )
    loaded, is_date_only = load_news_csv(csv_path)
    assert is_date_only is False
    texts = loaded["text"].tolist()
    assert texts == ["Bitcoin rallies on ETF inflows", "Ethereum volume climbs"]
    assert all(isinstance(t, str) and t != "" for t in texts)
