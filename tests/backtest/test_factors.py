"""Factor board: causality, scoring and CLI smoke tests."""

import json
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

from trader.backtest import factors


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
