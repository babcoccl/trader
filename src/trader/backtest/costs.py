"""Trading cost model for backtests.

Fees and slippage come from SPECS.md section A. The backtest charges
``taker_fee + slippage`` on every trade's notional.
"""

from dataclasses import dataclass
from typing import Literal

ExecutionMode = Literal["maker", "taker", "mixed"]


@dataclass(frozen=True)
class CostModel:
    """Maker/taker fees and slippage as fractions of traded notional."""

    maker_fee: float
    taker_fee: float
    slippage: float
    quadratic_impact: float = 0.0
    directional_slip_mult: float = 1.0

    def trade_cost(self, traded_notional: float, equity: float) -> float:
        """Total fee plus linear and convex slippage in normalized equity units."""
        frac = traded_notional / equity if equity > 0 else 0.0
        linear = traded_notional * (
            self.taker_fee + self.slippage * self.directional_slip_mult
        )
        convex = equity * self.quadratic_impact * (frac**2)
        return linear + convex


@dataclass(frozen=True)
class FeeTier:
    """A named venue fee tier, in basis points per side."""

    maker_bps: float
    taker_bps: float
    default_slippage_bps: float = 0.0


# Coinbase fee tiers (bps per side). ``legacy_45`` reproduces the Study 1-4
# flat 45bps cost model.
FEE_TIERS: dict[str, FeeTier] = {
    "legacy_45": FeeTier(45.0, 45.0),
    "intro_spot": FeeTier(50.0, 90.0),
    "adv1_spot": FeeTier(35.0, 75.0),
    "adv2_spot": FeeTier(15.0, 30.0),
    "adv3_spot": FeeTier(10.0, 15.0),
    "vip1_spot": FeeTier(6.0, 10.0),
    "adv2_fut": FeeTier(5.5, 7.0),
    "adv3_fut": FeeTier(4.5, 7.0),
}

SPOT_TIERS = ["adv1_spot", "adv2_spot", "adv3_spot"]
FUT_TIERS = ["adv2_fut", "adv3_fut"]


def tier_cost_model(
    fee_tier: str,
    execution_mode: ExecutionMode = "maker",
    slippage_bps: float | None = None,
) -> CostModel:
    """CostModel for a fee tier under an execution mode.

    ``maker`` charges the maker fee with no slippage (resting fills);
    ``taker`` charges the taker fee plus slippage; ``mixed`` charges the
    midpoint of maker/taker plus slippage, the blended rate of strategies
    that rest entries and take exits.
    """
    try:
        tier = FEE_TIERS[fee_tier]
    except KeyError:
        raise ValueError(
            f"unknown fee_tier {fee_tier!r}; expected one of {sorted(FEE_TIERS)}"
        ) from None
    slip = (
        slippage_bps if slippage_bps is not None else tier.default_slippage_bps
    ) / 10_000
    maker = tier.maker_bps / 10_000
    taker = tier.taker_bps / 10_000
    if execution_mode == "maker":
        return CostModel(maker_fee=maker, taker_fee=maker, slippage=0.0)
    if execution_mode == "taker":
        return CostModel(maker_fee=taker, taker_fee=taker, slippage=slip)
    blended = (maker + taker) / 2
    return CostModel(maker_fee=maker, taker_fee=blended, slippage=slip)


BITSTAMP = CostModel(maker_fee=0.003, taker_fee=0.004, slippage=0.0001)
STUDY_040 = CostModel(maker_fee=0.004, taker_fee=0.004, slippage=0.0005)
# Coinbase Advanced fee tiers (spec W1.2a): used for live fee estimates when
# TRADER_VENUE=coinbase.
COINBASE_TIER_1 = CostModel(maker_fee=0.0040, taker_fee=0.0060, slippage=0.0001)
COINBASE_TIER_2 = CostModel(maker_fee=0.0025, taker_fee=0.0040, slippage=0.0001)


@dataclass(frozen=True)
class OptionsCostModel:
    """Per-leg option entry/exit cost, in the same units as ``mid``/``spot``.

    Cost per leg = max(mid * spread_pct, spot * min_half_spread_pct_spot)
    * spread_multiplier + spot * commission_pct_spot.
    """

    spread_pct: float = 0.06
    min_half_spread_pct_spot: float = 0.0005
    commission_pct_spot: float = 0.0001
    spread_multiplier: float = 1.0

    def leg_cost(self, mid: float, spot: float) -> float:
        return (
            max(max(mid, 0.0) * self.spread_pct, spot * self.min_half_spread_pct_spot)
            * self.spread_multiplier
            + spot * self.commission_pct_spot
        )


PRESETS: dict[str, CostModel] = {
    "bitstamp": BITSTAMP,
    "study_040": STUDY_040,
    "coinbase_tier_1": COINBASE_TIER_1,
    "coinbase_tier_2": COINBASE_TIER_2,
}
