"""Sleeve selector tests (spec G2): the registry, ``allowed`` and
``combine``; fixture parity of the stored target weights."""

import math
import os

import pandas as pd
import pytest

from trader.strategy import sleeves
from trader.strategy.regime import Regime
from trader.strategy.sleeves import SleeveSpec

FIXTURES = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "research",
    "fixtures",
)


def _regime(trend: str, sideways: bool | None = None) -> Regime:
    return Regime(
        trend=trend,  # type: ignore[arg-type]
        volatility=None,
        sideways=sideways,
        vol_percentile=None,
        adx=None,
    )


def test_registry_has_exactly_one_trading_sleeve() -> None:
    """Spec G2 pins the registry: one active sleeve, the trend sleeve,
    allowed in every regime with max_weight 1.0. Changing this needs a new
    spec and an owner decision recorded in docs/DECISIONS.md."""
    act = sleeves.active()
    assert len(act) == 1
    spec = act[0]
    assert spec.name == "trend"
    assert spec.trends == sleeves.ALL_TRENDS
    assert spec.needs_sideways is False
    assert spec.max_weight == 1.0
    assert sleeves.get("trend") is spec


def test_dip_sleeve_is_shadow_only() -> None:
    """Spec G3 registers the dip-buying sleeve in shadow mode: in the
    registry for titles and ``allowed``, never in ``active()``."""
    spec = sleeves.get("dip")
    assert spec.mode == "shadow"
    assert spec.title == "Dip-buying in a mixed regime"
    assert spec.trends == frozenset({"mixed"})
    assert spec.needs_sideways is False
    assert spec.max_weight == 0.25
    assert spec not in sleeves.active()


def test_funding_sleeve_is_shadow_only() -> None:
    """Spec G4 registers the funding sleeve in shadow mode: allowed only
    in a downtrend, never in ``active()``."""
    spec = sleeves.get("funding")
    assert spec.mode == "shadow"
    assert spec.title == "Negative funding while the trend is off"
    assert spec.trends == frozenset({"downtrend"})
    assert spec.needs_sideways is False
    assert spec.max_weight == 0.25
    assert spec not in sleeves.active()


def test_grid_sleeve_is_shadow_only() -> None:
    """Spec G5 registers the grid sleeve in shadow mode: allowed in any
    trend but only while the regime has a sideways reading."""
    spec = sleeves.get("grid")
    assert spec.mode == "shadow"
    assert spec.title == "Grid while the market reads sideways"
    assert spec.trends == sleeves.ALL_TRENDS
    assert spec.needs_sideways is True
    assert spec.max_weight == 0.5
    assert spec not in sleeves.active()
    for trend in sleeves.ALL_TRENDS:
        assert sleeves.allowed(spec, _regime(trend, sideways=True)) is True
        assert sleeves.allowed(spec, _regime(trend, sideways=False)) is False
        assert sleeves.allowed(spec, _regime(trend, sideways=None)) is False
    assert sleeves.allowed(spec, None) is False


def test_combine_returns_fixture_targets_unchanged() -> None:
    """For every row of expected_signals.csv, combining the trend sleeve's
    proposal returns the stored target_weight exactly."""
    df = pd.read_csv(os.path.join(FIXTURES, "expected_signals.csv"))
    for _, rows in df.groupby("date"):
        proposals = {
            "trend": {
                r["symbol"]: float(r["target_weight"]) for _, r in rows.iterrows()
            }
        }
        regimes = {r["symbol"]: None for _, r in rows.iterrows()}
        combined = sleeves.combine(proposals, regimes)
        for _, r in rows.iterrows():
            assert combined.weights[r["symbol"]] == float(r["target_weight"])
            assert combined.parts[r["symbol"]][0].weight == float(r["target_weight"])


def _patched_registry(monkeypatch: pytest.MonkeyPatch) -> SleeveSpec:
    """Trend sleeve plus a second active sleeve allowed only in `mixed`,
    capped at 0.25 per asset."""
    second = SleeveSpec(
        name="dip",
        title="Dip buys",
        mode="active",
        trends=frozenset({"mixed"}),
        needs_sideways=False,
        max_weight=0.25,
    )
    monkeypatch.setattr(sleeves, "SLEEVES", (sleeves.get("trend"), second))
    return second


def test_combine_second_sleeve_by_regime(monkeypatch: pytest.MonkeyPatch) -> None:
    second = _patched_registry(monkeypatch)
    proposals = {
        "trend": {"BTC-USD": 0.4},
        "dip": {"BTC-USD": 0.5},
    }
    for trend, expected_second in (
        ("mixed", 0.25),  # allowed, capped at max_weight
        ("uptrend", 0.0),
        ("downtrend", 0.0),
    ):
        combined = sleeves.combine(proposals, {"BTC-USD": _regime(trend)})
        parts = {p.name: p for p in combined.parts["BTC-USD"]}
        assert parts["dip"].weight == expected_second
        assert parts["dip"].allowed is (trend == "mixed")
        assert combined.weights["BTC-USD"] == 0.4 + expected_second
        assert parts["dip"].proposed == 0.5
    assert second.max_weight == 0.25


def test_combine_scales_totals_above_one(monkeypatch: pytest.MonkeyPatch) -> None:
    _patched_registry(monkeypatch)
    combined = sleeves.combine(
        {"trend": {"BTC-USD": 0.9, "ETH-USD": 0.2}, "dip": {"BTC-USD": 0.25}},
        {"BTC-USD": _regime("mixed"), "ETH-USD": _regime("mixed")},
    )
    gross = 0.9 + 0.25 + 0.2
    assert combined.weights["BTC-USD"] == pytest.approx(1.15 / gross)
    assert combined.weights["ETH-USD"] == pytest.approx(0.2 / gross)
    assert sum(combined.weights.values()) == pytest.approx(1.0)
    assert all(w >= 0 for w in combined.weights.values())
    parts = {p.name: p for p in combined.parts["BTC-USD"]}
    assert parts["dip"].weight == pytest.approx(0.25 / gross)
    assert parts["trend"].weight == pytest.approx(0.9 / gross)


def test_combine_nan_and_negative_proposals_give_zero() -> None:
    combined = sleeves.combine(
        {"trend": {"BTC-USD": math.nan, "ETH-USD": -0.3}},
        {"BTC-USD": _regime("uptrend"), "ETH-USD": _regime("mixed")},
    )
    assert combined.weights == {"BTC-USD": 0.0, "ETH-USD": 0.0}
    assert all(p.weight == 0.0 for rows in combined.parts.values() for p in rows)


def test_combine_rejects_bad_proposals(monkeypatch: pytest.MonkeyPatch) -> None:
    regimes = {"BTC-USD": None}
    with pytest.raises(ValueError, match="unknown sleeve"):
        sleeves.combine({"trend": {}, "nope": {"BTC-USD": 0.1}}, regimes)
    shadow = SleeveSpec(
        name="grid",
        title="Grid",
        mode="shadow",
        trends=sleeves.ALL_TRENDS,
        needs_sideways=True,
        max_weight=0.25,
    )
    monkeypatch.setattr(sleeves, "SLEEVES", (sleeves.get("trend"), shadow))
    with pytest.raises(ValueError, match="shadow"):
        sleeves.combine({"trend": {"BTC-USD": 0.1}, "grid": {"BTC-USD": 0.1}}, regimes)
    monkeypatch.undo()
    with pytest.raises(ValueError, match="no proposal"):
        sleeves.combine({}, regimes)


def test_allowed_per_trend_and_sideways() -> None:
    spec = sleeves.get("trend")
    assert all(sleeves.allowed(spec, _regime(t)) for t in sleeves.ALL_TRENDS)
    needs = SleeveSpec(
        name="grid",
        title="Grid",
        mode="shadow",
        trends=frozenset({"mixed"}),
        needs_sideways=True,
        max_weight=0.25,
    )
    assert sleeves.allowed(needs, _regime("mixed", sideways=True)) is True
    assert sleeves.allowed(needs, _regime("mixed", sideways=False)) is False
    assert sleeves.allowed(needs, _regime("mixed", sideways=None)) is False
    assert sleeves.allowed(needs, _regime("uptrend", sideways=True)) is False
    # No regime: only a sleeve allowed in every trend with no sideways need.
    assert sleeves.allowed(spec, None) is True
    assert sleeves.allowed(needs, None) is False
    partial = SleeveSpec(
        name="x",
        title="X",
        mode="shadow",
        trends=frozenset({"mixed"}),
        needs_sideways=False,
        max_weight=0.25,
    )
    assert sleeves.allowed(partial, None) is False


def _fixture_closes() -> pd.DataFrame:
    df = pd.read_csv(
        os.path.join(FIXTURES, "btc_eth_daily.csv"), parse_dates=["date"]
    ).set_index("date")
    return df[["BTC-USD_close", "ETH-USD_close"]].rename(
        columns={"BTC-USD_close": "BTC-USD", "ETH-USD_close": "ETH-USD"}
    )


def test_regime_composite_single_source() -> None:
    """The backtester and the daily cycle call the exact same function."""
    from trader.backtest import sleeves as bt_sleeves

    # The backtest wrapper delegates every non-premium mode unchanged.
    assert bt_sleeves._regime_composite_weights is sleeves.regime_composite_weights
    closes = _fixture_closes()
    pd.testing.assert_frame_equal(
        bt_sleeves.regime_composite_weights(closes, downtrend_mode="cash"),
        sleeves.regime_composite_weights(closes, downtrend_mode="cash"),
    )


def test_regime_composite_is_causal() -> None:
    """The weight on day D uses only closes through D: truncating the frame
    changes nothing on the days that remain."""
    closes = _fixture_closes()
    full = sleeves.regime_composite_weights(closes, downtrend_mode="cash")
    cut = len(closes) - 40
    part = sleeves.regime_composite_weights(closes.iloc[:cut], downtrend_mode="cash")
    pd.testing.assert_frame_equal(part, full.iloc[:cut])


def test_dip_state_expires_after_hold_days() -> None:
    """dip_hold_days=5: the dip state holds for five days, off on the sixth."""
    rise = [100 * 1.0015**i for i in range(120)]
    path = rise + [rise[-1] * 0.94] + [rise[-1]] * 10
    close = pd.Series(
        path, index=pd.date_range("2026-01-01", periods=len(path), freq="D")
    )
    state = sleeves._dip_state(close, dip_z=2.0, dip_hold_days=5)
    assert state.iloc[119] == 0.0  # day before the shock
    assert state.iloc[120] == 1.0  # the -2.5 sigma day itself
    assert state.iloc[124] == 1.0  # last held day
    assert state.iloc[125] == 0.0  # expired


def test_regime_composite_gross_capped_at_one() -> None:
    """Five assets all dipping in a mixed regime: the day's weights scale
    down to a 100% target, never a leveraged one."""
    days = 240
    index = pd.date_range("2026-01-01", periods=days, freq="D")
    rise = [100 * 1.0015**i for i in range(days - 1)]
    path = rise + [rise[-1] * 0.94]
    closes = pd.DataFrame({f"A{i}-USD": pd.Series(path, index=index) for i in range(5)})
    w = sleeves.regime_composite_weights(closes, downtrend_mode="cash")
    assert w.iloc[-1].sum() == pytest.approx(1.0)
    assert w.iloc[-1].tolist() == pytest.approx([0.20] * 5)


def test_regime_composite_btc_anchor_not_column_order() -> None:
    """The regime anchors on the BTC column, not on column order:
    [ETH, BTC] yields the same weights as [BTC, ETH]."""
    closes = _fixture_closes()
    w1 = sleeves.regime_composite_weights(closes, downtrend_mode="cash")
    w2 = sleeves.regime_composite_weights(
        closes[["ETH-USD", "BTC-USD"]], downtrend_mode="cash"
    )
    pd.testing.assert_frame_equal(w1, w2[closes.columns])
    # Funding leg is also order-independent: the entry gate anchors on BTC.
    funding = pd.DataFrame(-0.001, index=closes.index, columns=closes.columns)
    w1 = sleeves.regime_composite_weights(closes, funding=funding)
    w2 = sleeves.regime_composite_weights(
        closes[["ETH-USD", "BTC-USD"]], funding=funding
    )
    pd.testing.assert_frame_equal(w1, w2[closes.columns])


def test_get_unknown_sleeve_raises_keyerror() -> None:
    with pytest.raises(KeyError):
        sleeves.get("no_such_sleeve")


def test_funding_downtrend_skips_symbols_missing_funding_rates() -> None:
    """A close column with no funding series contributes zero weight."""
    idx = pd.date_range("2024-01-01", periods=300, freq="D")
    base = pd.Series(100.0, index=idx)
    closes = pd.DataFrame({"BTC-USD": base, "ETH-USD": base})
    funding = pd.DataFrame({"BTC-USD": -0.001}, index=idx)  # no ETH column
    w = sleeves.funding_downtrend_weights(closes, funding)
    assert (w["ETH-USD"] == 0.0).all()


def test_regime_composite_mixed_mode_trend_carries_trend_weights() -> None:
    closes = _fixture_closes()
    w = sleeves.regime_composite_weights(closes, mixed_mode="trend")
    assert w.notna().all().all()
    assert (w.sum(axis=1) <= 1.0 + 1e-9).all()
