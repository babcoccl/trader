"""Tests for options_pricing.py and costs.OptionsCostModel."""

import math

import pytest

from trader.backtest.costs import OptionsCostModel
from trader.backtest.options_pricing import (
    SkewSurface,
    bs_delta,
    bs_price,
    norm_cdf,
    strike_for_delta,
    strike_iv,
)


def test_norm_cdf_basics() -> None:
    assert norm_cdf(0.0) == pytest.approx(0.5)
    assert norm_cdf(1.0) == pytest.approx(0.8413447461)
    assert norm_cdf(-1.0) == pytest.approx(0.1586552539)


def test_put_call_parity() -> None:
    for spot in (50.0, 100.0, 200.0):
        for strike in (80.0, 100.0, 120.0):
            for t in (7 / 365, 30 / 365, 0.5):
                for iv in (0.2, 0.5, 1.0):
                    for r in (0.0, 0.05):
                        c = bs_price(spot, strike, t, iv, "call", r)
                        p = bs_price(spot, strike, t, iv, "put", r)
                        assert c - p == pytest.approx(
                            spot - strike * math.exp(-r * t), abs=1e-10
                        )


def test_bs_delta_matches_finite_difference() -> None:
    e = 1e-4
    for side in ("call", "put"):
        for spot, strike, t, iv, r in [
            (100.0, 100.0, 30 / 365, 0.5, 0.0),
            (100.0, 90.0, 0.25, 0.6, 0.05),
            (100.0, 110.0, 14 / 365, 0.4, 0.02),
        ]:
            fd = (
                bs_price(spot + e, strike, t, iv, side, r)
                - bs_price(spot - e, strike, t, iv, side, r)
            ) / (2 * e)
            assert bs_delta(spot, strike, t, iv, side, r) == pytest.approx(fd, abs=1e-6)


def test_intrinsic_at_expiry() -> None:
    assert bs_price(100.0, 90.0, 0.0, 0.5, "call") == 10.0
    assert bs_price(100.0, 90.0, 0.0, 0.5, "put") == 0.0
    assert bs_price(100.0, 110.0, 0.0, 0.5, "put") == 10.0
    # zero IV also returns intrinsic without raising
    assert bs_price(100.0, 90.0, 0.5, 0.0, "call") == 10.0


def test_intrinsic_delta_at_expiry() -> None:
    assert bs_delta(100.0, 90.0, 0.0, 0.5, "call") == 1.0
    assert bs_delta(100.0, 110.0, 0.0, 0.5, "call") == 0.0
    assert bs_delta(100.0, 100.0, 0.0, 0.5, "call") == 0.5
    assert bs_delta(100.0, 90.0, 0.0, 0.5, "put") == 0.0
    assert bs_delta(100.0, 110.0, 0.0, 0.5, "put") == -1.0
    assert bs_delta(100.0, 100.0, 0.0, 0.5, "put") == -0.5


def test_bs_price_rejects_nonpositive_inputs() -> None:
    with pytest.raises(ValueError):
        bs_price(0.0, 100.0, 0.1, 0.5, "call")
    with pytest.raises(ValueError):
        bs_price(100.0, -1.0, 0.1, 0.5, "put")


def test_strike_for_delta_round_trip() -> None:
    spot, dvol = 100.0, 0.5
    for side in ("call", "put"):
        for target in (0.10, 0.20, 0.25, 0.50):
            for t in (7 / 365, 30 / 365):
                k = strike_for_delta(spot, t, dvol, target, side)
                iv = strike_iv(dvol, spot, k, t * 365.0)
                got = abs(bs_delta(spot, k, t, iv, side))
                assert got == pytest.approx(target, abs=1e-4)


def test_strike_for_delta_ordering() -> None:
    spot, dvol, t = 100.0, 0.5, 30 / 365
    k_put_10 = strike_for_delta(spot, t, dvol, 0.10, "put")
    k_put_20 = strike_for_delta(spot, t, dvol, 0.20, "put")
    k_call_10 = strike_for_delta(spot, t, dvol, 0.10, "call")
    k_call_20 = strike_for_delta(spot, t, dvol, 0.20, "call")
    assert k_put_10 < k_put_20 < spot < k_call_20 < k_call_10


def test_strike_for_delta_validation() -> None:
    with pytest.raises(ValueError):
        strike_for_delta(100.0, 0.1, 0.5, 0.005, "call")
    with pytest.raises(ValueError):
        strike_for_delta(100.0, 0.1, 0.5, 0.99, "put")
    with pytest.raises(ValueError):
        strike_for_delta(0.0, 0.1, 0.5, 0.5, "call")
    with pytest.raises(ValueError):
        strike_for_delta(100.0, 0.0, 0.5, 0.5, "call")
    with pytest.raises(ValueError):
        strike_for_delta(100.0, 0.1, 0.0, 0.5, "put")


def test_strike_iv_skew_slopes() -> None:
    surface = SkewSurface()
    spot, dvol, dte = 100.0, 0.5, 30.0
    k_put = 85.0
    k_call = 115.0
    iv_put = strike_iv(dvol, spot, k_put, dte, surface)
    iv_call = strike_iv(dvol, spot, k_call, dte, surface)
    atm = strike_iv(dvol, spot, spot, dte, surface)
    assert iv_put > atm
    assert iv_call > atm
    # put wing steeper than call wing for symmetric log-moneyness
    k_put_sym = spot * spot / k_call
    iv_put_sym = strike_iv(dvol, spot, k_put_sym, dte, surface)
    assert iv_put_sym > iv_call


def test_strike_iv_clamped() -> None:
    surface = SkewSurface()
    spot, dvol = 100.0, 0.5
    # extreme OTM put, tiny dte -> unclamped iv above max_iv
    assert strike_iv(dvol, spot, 1.0, 1.0, surface) == surface.max_iv
    # very low dvol -> below min_iv
    assert strike_iv(0.01, spot, spot, 30.0, surface) == surface.min_iv


def test_strike_iv_term_structure() -> None:
    spot, dvol = 100.0, 0.5
    assert strike_iv(dvol, spot, spot, 7.0) == pytest.approx(dvol * 1.05)
    assert strike_iv(dvol, spot, spot, 14.0) == pytest.approx(dvol * 1.02)
    assert strike_iv(dvol, spot, spot, 31.0) == pytest.approx(dvol)


def test_options_cost_model_leg_cost() -> None:
    cm = OptionsCostModel()
    spot, mid = 100.0, 2.0
    expected = max(mid * 0.06, spot * 0.0005) + spot * 0.0001
    assert cm.leg_cost(mid, spot) == pytest.approx(expected)
    # tick floor binds for tiny mid
    tiny = cm.leg_cost(0.001, spot)
    assert tiny == pytest.approx(spot * 0.0005 + spot * 0.0001)
    # negative mid clamped to 0 -> floor + commission
    neg = cm.leg_cost(-1.0, spot)
    assert neg == pytest.approx(spot * 0.0005 + spot * 0.0001)


def test_options_cost_model_spread_multiplier() -> None:
    base = OptionsCostModel()
    stressed = OptionsCostModel(spread_multiplier=2.0)
    spot, mid = 100.0, 2.0
    spread_part = max(mid * base.spread_pct, spot * base.min_half_spread_pct_spot)
    assert stressed.leg_cost(mid, spot) - base.leg_cost(mid, spot) == pytest.approx(
        spread_part
    )


def test_bs_price_nonnegative_in_far_tail() -> None:
    # far OTM, tiny expiry: erf-based norm_cdf could round the price negative
    assert bs_price(100.0, 109.0, 1.0 / 365.0, 0.20, "call") >= 0.0
    assert bs_price(100.0, 91.0, 1.0 / 365.0, 0.20, "put") >= 0.0


def test_strike_for_delta_high_vol_converges() -> None:
    # 300% dvol, 30d: needs the widened [0.01, 20.0] x spot bracket
    k = strike_for_delta(100.0, 30.0 / 365.0, 3.00, 0.05, "call")
    iv = strike_iv(3.00, 100.0, k, 30.0)
    assert abs(bs_delta(100.0, k, 30.0 / 365.0, iv, "call")) == pytest.approx(
        0.05, abs=1e-4
    )


def test_strike_for_delta_unreachable_raises() -> None:
    # 5y expiry at 300% dvol: even K = 20x spot keeps call delta far above 0.02
    with pytest.raises(ValueError):
        strike_for_delta(100.0, 5.0, 3.00, 0.02, "call")


def test_bs_delta_rejects_nonpositive_inputs() -> None:
    with pytest.raises(ValueError, match="spot and strike"):
        bs_delta(0.0, 100.0, 0.25, 0.5, "call")
    with pytest.raises(ValueError, match="spot and strike"):
        bs_delta(100.0, -1.0, 0.25, 0.5, "put")
