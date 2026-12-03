"""Tests for execution realism and universe survivorship hygiene primitives."""

import pandas as pd
import pytest

from trader.backtest.costs import CostModel
from trader.backtest.engine import audit_universe_coverage, limit_fill_price


def test_cost_model_defaults_are_backward_compatible() -> None:
    cost = CostModel(0.003, 0.004, 0.0001)

    assert cost.trade_cost(0.5, 1.0) == pytest.approx(0.5 * 0.0041)


def test_cost_model_convex_impact_is_quadratic() -> None:
    cost = CostModel(0.003, 0.004, 0.0001, quadratic_impact=0.01)
    linear_half = 0.5 * (cost.taker_fee + cost.slippage)
    linear_one = 1.0 * (cost.taker_fee + cost.slippage)

    convex_half = cost.trade_cost(0.5, 1.0) - linear_half
    convex_one = cost.trade_cost(1.0, 1.0) - linear_one

    assert convex_one == pytest.approx(4 * convex_half)


def test_cost_model_directional_multiplier_scales_only_slippage() -> None:
    base = CostModel(0.003, 0.004, 0.0001)
    directional = CostModel(0.003, 0.004, 0.0001, directional_slip_mult=2.0)

    extra_cost = directional.trade_cost(1.0, 1.0) - base.trade_cost(1.0, 1.0)
    assert extra_cost == pytest.approx(0.0001)
    assert directional.taker_fee == base.taker_fee


def test_limit_fill_price_buy_requires_trade_through() -> None:
    assert limit_fill_price("BUY", 100.0, 100.5, 101.0, 100.0, 1.0) is None
    assert limit_fill_price("BUY", 100.0, 100.5, 101.0, 99.995, 1.0) is None
    assert limit_fill_price("BUY", 100.0, 100.5, 101.0, 99.98, 1.0) == pytest.approx(
        100.0
    )
    assert limit_fill_price("BUY", 100.0, 98.5, 101.0, 98.0, 1.0) == pytest.approx(98.5)


def test_limit_fill_price_sell_requires_trade_through() -> None:
    assert limit_fill_price("SELL", 100.0, 99.5, 100.0, 99.0, 1.0) is None
    assert limit_fill_price("SELL", 100.0, 99.5, 100.005, 99.0, 1.0) is None
    assert limit_fill_price("SELL", 100.0, 99.5, 100.02, 99.0, 1.0) == pytest.approx(
        100.0
    )
    assert limit_fill_price("SELL", 100.0, 101.5, 102.0, 99.0, 1.0) == pytest.approx(
        101.5
    )


def test_audit_universe_coverage_reports_late_listing_and_internal_gaps() -> None:
    index = pd.date_range("2024-01-01", periods=10, freq="D")
    asset_a = [100.0 + day for day in range(10)]
    asset_b = [None] * 5 + [50.0, None, None, 53.0, 54.0]
    closes = pd.DataFrame({"A": asset_a, "B": asset_b}, index=index)

    audit = audit_universe_coverage(closes)

    assert audit["A"]["partial_history"] is False
    assert audit["B"]["pre_listing_bars"] == 5
    assert audit["B"]["internal_gap_bars"] == 2
    assert audit["B"]["missing_bars"] == 7
    assert audit["B"]["partial_history"] is True
    assert audit["B"]["total_bars"] == 10
    assert audit["B"]["first_valid"] == "2024-01-06"
    assert audit["B"]["last_valid"] == "2024-01-10"
