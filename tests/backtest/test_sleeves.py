"""Unit tests for cross_sectional_momentum_weights."""

import numpy as np
import pandas as pd
import pytest

from trader.backtest.sleeves import (
    coinbase_premium_weights,
    cross_sectional_momentum_weights,
    regime_composite_weights,
    session_flow_signal,
    trend_long_short_fut_weights,
    vol_funding_call_debit_signal,
    vol_vrp_entry_signal,
)

N = 160
IDX = pd.date_range("2023-01-01", periods=N, freq="D")


def _series(r: float, amp: float, base: float = 100.0) -> pd.Series:
    t = np.arange(N)
    return pd.Series(base * (1 + r) ** t * (1 + amp * np.sin(t)), index=IDX)


def _closes(**cols: pd.Series) -> pd.DataFrame:
    return pd.DataFrame(cols, index=IDX)


def test_top_k_picks_highest_risk_adjusted() -> None:
    closes = _closes(
        **{
            "FAST-USD": _series(0.005, 0.001),
            "VOLA-USD": _series(0.006, 0.02),
            "SLOW-USD": _series(0.002, 0.05),
        }
    )
    w = cross_sectional_momentum_weights(closes, top_k=1, btc_gate=False)
    late = w.iloc[-1]
    assert late["FAST-USD"] > 0
    assert late["VOLA-USD"] == 0.0
    assert late["SLOW-USD"] == 0.0

    w2 = cross_sectional_momentum_weights(closes, top_k=2, btc_gate=False)
    late2 = w2.iloc[-1]
    assert late2["FAST-USD"] > 0
    assert late2["VOLA-USD"] > 0
    assert late2["SLOW-USD"] == 0.0


def test_negative_momentum_gets_zero_weight() -> None:
    closes = _closes(
        **{
            "UP-USD": _series(0.005, 0.001),
            "DOWN-USD": _series(-0.005, 0.001),
        }
    )
    w = cross_sectional_momentum_weights(closes, top_k=2, btc_gate=False)
    assert (w["DOWN-USD"] == 0.0).all()
    assert w["UP-USD"].iloc[-1] > 0


def test_btc_gate_flattens_when_below_sma50() -> None:
    btc = pd.Series(
        np.concatenate([np.full(N - 40, 100.0), 100.0 * 0.99 ** np.arange(40)]),
        index=IDX,
    )
    closes = _closes(**{"BTC-USD": btc, "UP-USD": _series(0.005, 0.001)})

    gated = cross_sectional_momentum_weights(closes, top_k=2, btc_gate=True)
    # Once BTC trades below its 50-day SMA the whole frame goes to cash.
    assert (gated.iloc[-30:] == 0.0).all().all()

    ungated = cross_sectional_momentum_weights(closes, top_k=2, btc_gate=False)
    assert ungated["UP-USD"].iloc[-1] > 0


def test_gross_weight_never_exceeds_one() -> None:
    closes = _closes(
        **{f"A{i}-USD": _series(0.004 + i * 0.001, 0.001) for i in range(5)}
    )
    w = cross_sectional_momentum_weights(
        closes, vol_target=0.70, top_k=5, btc_gate=False
    )
    assert (w.sum(axis=1) <= 1.0 + 1e-12).all()


def test_momentum_rejects_nonpositive_lookback() -> None:
    closes = _closes(**{"UP-USD": _series(0.005, 0.001)})
    with pytest.raises(ValueError, match="lookback_days must be positive"):
        cross_sectional_momentum_weights(closes, lookback_days=0)


def test_momentum_scales_gross_down_to_vol_target() -> None:
    closes = _closes(
        **{
            "A-USD": _series(0.005, 0.001),
            "B-USD": _series(0.006, 0.001),
            "C-USD": _series(0.007, 0.001),
        }
    )
    w = cross_sectional_momentum_weights(
        closes, lookback_days=20, top_k=3, vol_target=10.0, btc_gate=False
    )
    assert w.iloc[-1].sum() == pytest.approx(1.0)


def test_coinbase_premium_validation_and_missing_inputs() -> None:
    idx = pd.date_range("2024-01-01", periods=8, freq="D")
    closes = pd.DataFrame({"BTC-USD": 100.0}, index=idx)
    external = pd.DataFrame(index=idx)
    base = dict(window=3, lookback=5, max_abs_premium=0.1, hold_days=1, max_weight=0.5)
    for kw, match in [
        ({"window": 0}, "window must be"),
        ({"lookback": 1}, "lookback must be"),
        ({"max_abs_premium": 0.0}, "max_abs_premium must be positive"),
        ({"hold_days": -1}, "hold_days must be"),
        ({"max_weight": 0.0}, "max_weight must be positive"),
        ({"regime_filter": "euphoria"}, "unknown regime_filter"),
    ]:
        with pytest.raises(ValueError, match=match):
            coinbase_premium_weights(closes, external, **{**base, **kw})

    w = coinbase_premium_weights(
        closes, external, **base, regime_filter="downtrend", assets=["BTC"]
    )
    assert (w == 0.0).all().all()


def test_vol_funding_signal_missing_symbol_is_all_false() -> None:
    idx = pd.date_range("2024-01-01", periods=8, freq="D")
    closes = pd.DataFrame({"BTC-USD": 100.0}, index=idx)
    sig = vol_funding_call_debit_signal(closes, pd.DataFrame(index=idx))
    assert not sig.any()


def test_premium_composite_requires_external_factors() -> None:
    idx = pd.date_range("2024-01-01", periods=8, freq="D")
    closes = pd.DataFrame({"BTC-USD": 100.0}, index=idx)
    with pytest.raises(ValueError, match="external_factors required"):
        regime_composite_weights(closes, pd.DataFrame(), mixed_mode="premium")


def test_session_flow_validation_and_missing_etf_inputs() -> None:
    idx = pd.date_range("2024-01-01", periods=8, freq="D")
    closes = pd.DataFrame({"BTC-USD": 100.0}, index=idx)
    external = pd.DataFrame(index=idx)
    with pytest.raises(ValueError, match="unknown mode"):
        session_flow_signal(closes, external, mode="bogus")
    with pytest.raises(ValueError, match="unknown regime_filter"):
        session_flow_signal(closes, external, regime_filter="bogus")

    out = session_flow_signal(closes, external, mode="etf_flow_cond")
    assert (out == 0.0).all().all()
    all_nan = pd.DataFrame({"btc_etf_flow_musd": np.nan}, index=idx)
    out = session_flow_signal(closes, all_nan, mode="etf_flow_cond")
    assert (out == 0.0).all().all()


def test_momentum_gross_cap_handles_twenty_way_float_rounding() -> None:
    closes = pd.DataFrame(
        {f"A{i}-USD": _series(0.004 + i * 0.00001, 0.001) for i in range(20)},
        index=IDX,
    )

    weights = cross_sectional_momentum_weights(
        closes, vol_target=10.0, top_k=20, btc_gate=False
    )

    assert weights.iloc[-1].sum() <= 1.0
    assert weights.iloc[-1].max() < 0.05


def test_trend_long_short_without_funding_has_zero_cashflow() -> None:
    closes = _closes(**{"BTC-USD": _series(0.002, 0.01)})

    _, funding_cf = trend_long_short_fut_weights(closes, funding=None)

    assert (funding_cf == 0.0).all()


def test_trend_long_short_skips_asset_missing_funding_column() -> None:
    closes = _closes(
        **{"BTC-USD": _series(0.002, 0.01), "ETH-USD": _series(0.001, 0.01)}
    )
    funding = pd.DataFrame({"BTC-USD": 0.0001}, index=IDX)

    _, funding_cf = trend_long_short_fut_weights(closes, funding=funding)

    assert not funding_cf.isna().any()


def test_vol_vrp_entry_signal_allows_disabled_percentile_gate() -> None:
    closes = _closes(**{"BTC-USD": _series(0.002, 0.01)})
    dvol = pd.DataFrame({"BTC-USD_dvol_close": 0.5}, index=IDX)

    out = vol_vrp_entry_signal(closes, dvol, min_dvol_pct=None)

    assert out.dtype == bool
    assert not out.isna().any()
