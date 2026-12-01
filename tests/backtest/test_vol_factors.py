"""Vol factor board (P2.3): forward VRP, causality, missing-data handling."""

import json

import numpy as np
import pandas as pd
import pytest

from trader.backtest import factors, service


def _series(vals: list[float], start: str = "2021-01-01") -> pd.Series:
    idx = pd.date_range(start, periods=len(vals), freq="D")
    return pd.Series(vals, index=idx, dtype=float)


def test_forward_vrp_constant_price_equals_lagged_dvol() -> None:
    close = _series([100.0] * 60)
    dvol = _series(list(np.linspace(0.5, 0.8, 60)))
    vrp = factors.forward_vrp(dvol, close, horizon=7)
    # Constant prices: rv_fwd == 0 everywhere the window is complete, so
    # vrp[D] == dvol[D-1].
    valid = vrp.dropna()
    for d, v in valid.items():
        expected = float(dvol.shift(1)[d])
        assert v == pytest.approx(expected, abs=1e-12)


def test_forward_vrp_window_is_forward() -> None:
    rng = np.random.default_rng(3)
    rets = rng.normal(0, 0.02, 200)
    close = _series(list(100.0 * np.exp(np.cumsum(rets))))
    dvol = _series([0.6] * 200)
    vrp = factors.forward_vrp(dvol, close, horizon=7)
    lr = np.log(close / close.shift(1))
    d = close.index[50]
    expected_rv = float(lr.loc[close.index[51 : 51 + 7]].std(ddof=1) * np.sqrt(365.0))
    assert float(vrp[d]) == pytest.approx(0.6 - expected_rv, abs=1e-9)


def _patched_board_data(
    monkeypatch: pytest.MonkeyPatch,
    closes: pd.DataFrame,
    vol_index: pd.DataFrame,
) -> None:
    opens = closes.copy()
    monkeypatch.setattr(factors, "load_prices", lambda: (opens, closes))
    monkeypatch.setattr(service, "load_vol_index", lambda path=None: vol_index)


def _synth_data(seed: int = 1, n: int = 900) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2021-02-01", periods=n, freq="D")
    btc = 100.0 * np.exp(np.cumsum(rng.normal(0, 0.02, n)))
    eth = 100.0 * np.exp(np.cumsum(rng.normal(0, 0.025, n)))
    closes = pd.DataFrame({"BTC-USD": btc, "ETH-USD": eth}, index=idx)
    vol_index = pd.DataFrame(
        {
            "BTC-USD_dvol_close": 0.6 + rng.normal(0, 0.05, n),
            "ETH-USD_dvol_close": 0.7 + rng.normal(0, 0.05, n),
        },
        index=idx,
    )
    return closes, vol_index


def test_vrp_board_is_causal(monkeypatch: pytest.MonkeyPatch) -> None:
    closes, vol_index = _synth_data()
    cutoff = "2023-06-30"
    _patched_board_data(monkeypatch, closes, vol_index)
    base = factors.run_board(target="vrp", end=cutoff, horizons=(7, 14))

    mutated_closes = closes.copy()
    mutated_vol = vol_index.copy()
    after = mutated_closes.index > pd.Timestamp(cutoff)
    mutated_closes.loc[after, "BTC-USD"] *= 100.0
    mutated_vol.loc[after, "BTC-USD_dvol_close"] = 5.0
    _patched_board_data(monkeypatch, mutated_closes, mutated_vol)
    mutated = factors.run_board(target="vrp", end=cutoff, horizons=(7, 14))

    assert json.dumps(base, sort_keys=True, default=str) == json.dumps(
        mutated, sort_keys=True, default=str
    )


def test_missing_vol_index_marks_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    closes, _ = _synth_data()
    monkeypatch.setattr(factors, "load_prices", lambda: (closes.copy(), closes))
    monkeypatch.setattr(service, "load_vol_index", lambda path=None: None)
    rows = factors.run_board(target="return", end="2022-06-30", horizons=(7,))
    by_name = {r["factor"]: r for r in rows if r["asset"] == "BTC" and r["h"] == 7}
    assert by_name["dvol_level"]["data_status"] == "missing"
    assert by_name["dvol_rv_spread"]["data_status"] == "missing"


def test_vrp_board_and_summary_strict_json() -> None:
    # Uses the bundled vol_index_daily.csv; output must serialize with
    # allow_nan=False.
    rows = factors.run_board(target="vrp", horizons=(7, 14))
    json.dumps(rows, default=str, allow_nan=False)
    summary = factors.vrp_regime_summary()
    json.dumps(summary, default=str, allow_nan=False)
    assert summary
    keys = {(s["asset"], s["h"], s["split"], s["regime"]) for s in summary}
    assert ("BTC", 7, "oos_2024_plus", "mixed") in keys


def test_vol_factor_specs_have_required_keys() -> None:
    for name in ("dvol_level", "dvol_rv_spread"):
        spec = factors.FACTOR_SPECS[name]
        for key in ("category", "params", "bounds", "fn"):
            assert key in spec
        assert spec["category"] == "vol_index"
