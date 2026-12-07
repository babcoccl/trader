"""Factor board: causality, scoring and CLI smoke tests."""

import csv
import io
import json
import subprocess
import sys
import urllib.error
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from trader.backtest import factors, service


def _series(vals: list[float], start: str = "2020-01-01") -> pd.Series:
    idx = pd.date_range(start, periods=len(vals), freq="D")
    return pd.Series(vals, index=idx, dtype=float)


def test_factor_is_strictly_causal() -> None:
    clean = _series(
        list(np.linspace(100, 200, 60)) + [180.0] + list(np.linspace(200, 220, 30))
    )
    mutated = clean.copy()
    mutated.iloc[60] = 1e9
    f_mut = factors.compute_asset_factors(
        pd.DataFrame({"BTC-USD": mutated}), None, "BTC"
    )
    f_clean = factors.compute_asset_factors(
        pd.DataFrame({"BTC-USD": clean}), None, "BTC"
    )
    for name in f_clean:
        # The mutated bar's date and every earlier day are unchanged.
        pd.testing.assert_series_equal(f_mut[name].iloc[:61], f_clean[name].iloc[:61])


def test_funding_factor_is_strictly_causal() -> None:
    funding = _series([0.0001] * 50 + [9.0] + [0.0002] * 20)
    funding.index.name = "date"
    closes = pd.DataFrame({"BTC-USD": _series(list(np.linspace(100, 200, 71)))})
    f = factors.compute_asset_factors(closes, funding.to_frame("BTC-USD"), "BTC")
    # index 50 is the mutated funding day: factor there reads only <= day 49.
    assert f["funding_level"].iloc[50] == pytest.approx(0.0001)
    assert f["funding_level"].iloc[51] != pytest.approx(0.0001)


def test_known_signal_scores_pass() -> None:
    rng = np.random.default_rng(7)
    f = _series(list(rng.normal(size=400)))
    fwd = f * 0.5 + _series(list(rng.normal(scale=0.1, size=400)))
    stats = factors._score_row(f, fwd, pd.Series(True, index=f.index), horizon=1)
    assert stats["ic"] > 0.8
    assert stats["t_eff"] > 2.0
    verdict = factors._verdict(
        stats["ic"], stats["ic"], stats["t_eff"], stats["q5_q1_bps"]
    )
    assert verdict == "PASS"


def test_forward_returns_use_opens_no_lookahead() -> None:
    opens = _series([1.0, 2.0, 4.0, 8.0, 16.0])
    closes = _series([100.0, 100.0, 100.0, 100.0, 100.0])
    fwd = factors.forward_returns(opens, closes, horizon=2)
    assert fwd.iloc[0] == pytest.approx(4.0 / 1.0 - 1.0)
    assert fwd.iloc[1] == pytest.approx(8.0 / 2.0 - 1.0)
    # Close fallback when opens is None.
    fwd_c = factors.forward_returns(None, closes, horizon=1)
    assert fwd_c.iloc[0] == pytest.approx(0.0)


def test_factor_board_cli_compact() -> None:
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "trader.backtest",
            "--factor-board",
            "--format",
            "compact",
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert "factor | asset | h |" in proc.stdout
    assert "compact_json:" in proc.stdout
    assert "verdict" in proc.stdout


def _strict_loads(text: str) -> object:
    def _bad_const(v: str) -> None:
        raise ValueError(f"non-strict constant {v}")

    return json.loads(text, parse_constant=_bad_const)


def test_undefined_scores_serialize_strict_json() -> None:
    overrides = {"vol_term_ratio": {"short": 30, "long": 30}}
    rows = factors.run_board(assets=("BTC",), horizons=(1,), param_overrides=overrides)
    _strict_loads(json.dumps(rows, allow_nan=False))
    block = factors.render_compact(rows, "all").split("compact_json: ", 1)[1]
    _strict_loads(block)
    vtr = next(r for r in rows if r["factor"] == "vol_term_ratio")
    assert vtr["oos_ic"] is None
    assert vtr["verdict"] in ("FAIL", "insufficient")


def test_default_start_matches_cli_and_excludes_2017() -> None:
    direct = factors.run_board()
    explicit = factors.run_board(start="2018-04-01")
    assert direct == explicit
    proc = subprocess.run(
        [sys.executable, "-m", "trader.backtest", "--factor-board", "--format", "json"],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == direct


def test_spaced_asset_list_keeps_every_asset() -> None:
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "trader.backtest",
            "--factor-board",
            "--assets",
            "BTC, ETH",
            "--format",
            "json",
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert {r["asset"] for r in json.loads(proc.stdout)} == {"BTC", "ETH"}


def test_end_cutoff_excludes_post_end_exits(monkeypatch: pytest.MonkeyPatch) -> None:
    opens, closes = factors.load_prices()
    cutoff = "2020-06-30"
    rows_clean = factors.run_board(end=cutoff, horizons=(1, 5, 10))

    opens_mut = opens.copy()
    closes_mut = closes.copy()
    tail = closes.index > pd.Timestamp(cutoff)
    opens_mut.loc[tail] = opens.loc[tail] * 1000
    closes_mut.loc[tail] = closes.loc[tail] * 1000
    monkeypatch.setattr(factors, "load_prices", lambda: (opens_mut, closes_mut))
    rows_mut = factors.run_board(end=cutoff, horizons=(1, 5, 10))
    assert rows_mut == rows_clean


def _load_fetch_mod():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "fetch_backtest_data",
        Path(__file__).resolve().parents[2] / "scripts/fetch_backtest_data.py",
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.time.sleep = lambda *_a, **_k: None
    return mod


def _fake_factor_http(mod, monkeypatch: pytest.MonkeyPatch, urls: list[str]):
    def fake_get(url: str):
        urls.append(url)
        if "coinbase" in url:
            return [[1_592_006_400, 1.0, 1.0, 1.0, 50_000.0, 1.0]]
        return [
            {
                "date": "1700000000",
                "totalCirculatingUSD": {"peggedUSD": 1.3e11},
            }
        ]

    def fake_text(url: str):
        raise urllib.error.HTTPError(url, 403, "Forbidden", None, io.BytesIO(b""))

    monkeypatch.setattr(mod, "_get", fake_get)
    monkeypatch.setattr(mod, "_get_text", fake_text)


def test_fetch_factors_clock_freezes_window_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FrozenClock fixes the Coinbase fetch window's end timestamp."""
    from trader.core.clock import FrozenClock

    mod = _load_fetch_mod()
    urls: list[str] = []
    _fake_factor_http(mod, monkeypatch, urls)
    frozen = pd.Timestamp("2020-06-15T00:00:00Z")
    mod.fetch_coinbase_close("BTC-USD", clock=FrozenClock(frozen.to_pydatetime()))
    ends = [u.split("end=")[1] for u in urls]
    assert ends[-1] == frozen.isoformat()


def test_farside_failure_keeps_other_factor_columns(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A blocked Farside still writes a valid Coinbase/DefiLlama CSV."""
    from trader.core.clock import FrozenClock

    mod = _load_fetch_mod()
    _fake_factor_http(mod, monkeypatch, [])
    out = tmp_path / "factors_daily.csv"
    monkeypatch.setattr(mod, "FACTORS_OUT", out)
    mod.write_factors(
        clock=FrozenClock(pd.Timestamp("2020-06-15", tz="UTC").to_pydatetime())
    )
    rows = list(csv.DictReader(out.open()))
    assert rows
    assert any(r["cb_btc_close"] == "50000.0" for r in rows)
    assert any(r["stablecoin_mcap_usd"] == "130000000000.0" for r in rows)
    assert all(r["btc_etf_flow_musd"] == "" for r in rows)
    assert all(r["eth_etf_flow_musd"] == "" for r in rows)


def test_farside_parses_parenthesized_negatives(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mod = _load_fetch_mod()
    html = (
        "<table><tr><th>Date</th><th>IBIT</th><th>Total</th></tr>"
        "<tr><td>11 January 2024</td><td>10.0</td><td>(318.2)</td></tr>"
        "<tr><td>12 January 2024</td><td>5.0</td><td>412.5</td></tr>"
        "<tr><td>13 January 2024</td><td>0</td><td>-</td></tr></table>"
    )
    monkeypatch.setattr(mod, "_get_text", lambda _url: html)
    flows = mod.fetch_farside_flows("https://farside.co.uk/x")
    assert flows["2024-01-11"] == pytest.approx(-318.2)
    assert flows["2024-01-12"] == pytest.approx(412.5)
    assert np.isnan(flows["2024-01-13"])


def test_missing_factors_csv_marks_external_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """No factors_daily.csv: built-ins stay ok, externals report missing."""
    monkeypatch.setattr(service, "FACTORS_CSV", tmp_path / "nope.csv")
    rows = factors.run_board(assets=("BTC",), horizons=(1,))
    by_factor = {r["factor"]: r for r in rows}
    assert by_factor["vol_compression_pct"]["data_status"] == "ok"
    assert by_factor["vol_compression_pct"]["is_ic"] is not None
    for name in ("coinbase_premium_z", "stablecoin_supply_chg", "etf_flow_streak_5d"):
        assert by_factor[name]["data_status"] == "missing"
        assert by_factor[name]["verdict"] == "insufficient"
    assert by_factor["etf_flow_streak_5d"]["is_ic"] == "n/a"


def test_data_status_bounded_by_end_cutoff() -> None:
    """ETF flows start 2024-01-11: a 2023 cutoff must not report them ok."""
    if not service.FACTORS_CSV.exists():
        pytest.skip("factors_daily.csv not fetched")
    rows = factors.run_board(assets=("BTC",), horizons=(1,), end="2023-12-31")
    etf = next(r for r in rows if r["factor"] == "etf_flow_streak_5d")
    assert etf["data_status"] == "insufficient"
    rows_full = factors.run_board(assets=("BTC",), horizons=(1,))
    etf_full = next(r for r in rows_full if r["factor"] == "etf_flow_streak_5d")
    assert etf_full["data_status"] == "ok"


def test_validate_param_overrides_unknown_param() -> None:
    with pytest.raises(ValueError, match="unknown param 'nope'"):
        factors.validate_param_overrides({"vol_compression_pct": {"nope": 5}})


def test_validate_param_overrides_non_numeric() -> None:
    with pytest.raises(ValueError, match="must be numeric"):
        factors.validate_param_overrides({"vol_compression_pct": {"window": "20"}})
    with pytest.raises(ValueError, match="must be numeric"):
        factors.validate_param_overrides({"vol_compression_pct": {"window": True}})


def test_intraday_and_ohlc_missing_sources_yield_nan(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(service, "load_intraday", lambda *a, **k: None)
    monkeypatch.setattr(service, "FIXTURE", tmp_path / "nope.csv")
    closes = pd.DataFrame({"BTC-USD": _series(list(np.linspace(100, 200, 60)))})
    f = factors.compute_asset_factors(closes, None, "BTC")
    assert f["bv_jump_ratio"].isna().all()
    assert f["rvs_20d"].isna().all()


def test_asset_column_absent_skips_close_based_factors() -> None:
    closes = pd.DataFrame({"BTC-USD": _series(list(np.linspace(100, 200, 60)))})
    f = factors.compute_asset_factors(closes, None, "ETH")
    # ETH-USD is absent from closes: single-asset close factors and the
    # close-dependent externals are skipped entirely.
    assert "vol_compression_pct" not in f
    assert "coinbase_premium_z" not in f
    assert "eth_btc_mom" not in f


def test_run_board_skips_asset_not_in_closes() -> None:
    rows = factors.run_board(assets=("XRP",), horizons=(1,))
    assert rows == []


def test_vrp_regime_summary_missing_vol_index(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "load_vol_index", lambda *a, **k: None)
    assert factors.vrp_regime_summary() == []


def test_vrp_regime_summary_unknown_asset_skipped() -> None:
    assert factors.vrp_regime_summary(assets=("XRP",)) == []


def test_vrp_regime_summary_start_end_bounds() -> None:
    if not service.VOL_INDEX_CSV.exists():
        pytest.skip("vol_index_daily.csv not bundled")
    rows = factors.vrp_regime_summary(
        assets=("BTC",), horizons=(7,), start="2024-06-01", end="2024-12-31"
    )
    assert rows
    assert all(r["asset"] == "BTC" for r in rows)
    assert all(r["n_obs"] >= 0 for r in rows)


def test_render_compact_vrp_summary_block() -> None:
    row = {
        "factor": "dvol_level",
        "asset": "BTC",
        "h": 7,
        "data_status": "ok",
        "is_ic": 0.1,
        "is_t_eff": 2.0,
        "oos_ic": 0.1,
        "oos_t_eff": 2.5,
        "oos_n": 100,
        "oos_q5_q1_bps": 3.0,
        "full_ic": 0.1,
        "verdict": "PASS",
        "oos_p": 0.01,
        "oos_q": 0.01,
    }
    summary = [
        {
            "asset": "BTC",
            "h": 7,
            "split": "oos_2024_plus",
            "regime": "uptrend",
            "n_obs": 10,
            "mean_vol_pts": 2.0,
            "median_vol_pts": 1.5,
            "pos_rate": 0.7,
        }
    ]
    out = factors.render_compact([row], "all", target="vrp", vrp_summary=summary)
    assert "vrp_regime: asset | h | split" in out
    assert "uptrend" in out
    assert "compact_json:" in out
    # The return-target board must not render the vrp section.
    out_plain = factors.render_compact([row], "all")
    assert "vrp_regime:" not in out_plain
