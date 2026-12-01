"""Black-Scholes options pricing with a frozen empirical skew surface.

Pure stdlib ``math`` implementation — no scipy. IV is never a flat
constant: ``strike_iv`` applies a term-structure multiplier and a
piecewise-linear smile in standardized moneyness, clamped to
``[min_iv, max_iv]``.
"""

import math
from dataclasses import dataclass
from typing import Literal

OptionSide = Literal["call", "put"]


@dataclass(frozen=True)
class SkewSurface:
    """Frozen empirical skew/term-structure parameters."""

    term_mult_7d: float = 1.05
    term_mult_14d: float = 1.02
    put_skew_slope: float = 0.12
    call_skew_slope: float = 0.04
    min_iv: float = 0.15
    max_iv: float = 3.00


DEFAULT_SURFACE = SkewSurface()


def norm_cdf(x: float) -> float:
    """Standard normal CDF via ``math.erf``."""
    # erfc avoids catastrophic cancellation in the far negative tail
    return 0.5 * math.erfc(-x / math.sqrt(2.0))


def _d1(spot: float, strike: float, t_years: float, iv: float, r: float) -> float:
    return (math.log(spot / strike) + (r + 0.5 * iv * iv) * t_years) / (
        iv * math.sqrt(t_years)
    )


def bs_price(
    spot: float,
    strike: float,
    t_years: float,
    iv: float,
    side: OptionSide,
    r: float = 0.0,
) -> float:
    """Exact Black-Scholes price; intrinsic at expiry or zero IV."""
    if spot <= 0.0 or strike <= 0.0:
        raise ValueError(f"spot and strike must be > 0, got {spot=} {strike=}")
    if t_years <= 0.0 or iv <= 0.0:
        if side == "call":
            return max(spot - strike, 0.0)
        return max(strike - spot, 0.0)
    d1 = _d1(spot, strike, t_years, iv, r)
    d2 = d1 - iv * math.sqrt(t_years)
    if side == "call":
        return max(
            spot * norm_cdf(d1) - strike * math.exp(-r * t_years) * norm_cdf(d2),
            0.0,
        )
    return max(
        strike * math.exp(-r * t_years) * norm_cdf(-d2) - spot * norm_cdf(-d1),
        0.0,
    )


def bs_delta(
    spot: float,
    strike: float,
    t_years: float,
    iv: float,
    side: OptionSide,
    r: float = 0.0,
) -> float:
    """Black-Scholes delta; intrinsic-step value at expiry or zero IV."""
    if spot <= 0.0 or strike <= 0.0:
        raise ValueError(f"spot and strike must be > 0, got {spot=} {strike=}")
    if t_years <= 0.0 or iv <= 0.0:
        if side == "call":
            if spot == strike:
                return 0.5
            return 1.0 if spot > strike else 0.0
        if spot == strike:
            return -0.5
        return -1.0 if spot < strike else 0.0
    d1 = _d1(spot, strike, t_years, iv, r)
    if side == "call":
        return norm_cdf(d1)
    return norm_cdf(d1) - 1.0


def _term_mult(dte_days: float, surface: SkewSurface) -> float:
    """Piecewise-linear term multiplier of ATM IV by days to expiry."""
    if dte_days <= 7.0:
        return surface.term_mult_7d
    if dte_days <= 14.0:
        frac = (dte_days - 7.0) / 7.0
        return surface.term_mult_7d + frac * (
            surface.term_mult_14d - surface.term_mult_7d
        )
    if dte_days <= 30.0:
        frac = (dte_days - 14.0) / 16.0
        return surface.term_mult_14d + frac * (1.0 - surface.term_mult_14d)
    return 1.0


def strike_iv(
    dvol: float,
    spot: float,
    strike: float,
    dte_days: float,
    surface: SkewSurface = DEFAULT_SURFACE,
) -> float:
    """IV for a strike under the frozen skew surface.

    ``dvol`` is the ATM volatility index level (e.g. DVOL, a decimal
    fraction). OTM puts (``z < 0``) get the steeper put slope; OTM calls
    the flatter call slope. Result clamped to ``[min_iv, max_iv]``.
    """
    atm = dvol * _term_mult(dte_days, surface)
    denom = max(atm, 0.05) * math.sqrt(max(dte_days, 1.0) / 365.0)
    z = math.log(strike / spot) / denom
    if z < 0.0:
        iv = atm * (1.0 + surface.put_skew_slope * (-z))
    else:
        iv = atm * (1.0 + surface.call_skew_slope * z)
    return min(max(iv, surface.min_iv), surface.max_iv)


def strike_for_delta(
    spot: float,
    t_years: float,
    dvol: float,
    target_abs_delta: float,
    side: OptionSide,
    surface: SkewSurface = DEFAULT_SURFACE,
    r: float = 0.0,
) -> float:
    """Strike whose |delta| matches ``target_abs_delta``, by bisection.

    Monotonic in ``K``: call delta decreases in ``K``; ``abs(put_delta)``
    increases in ``K``. 70 bisection steps on ``[spot*0.01, spot*20.0]``.
    """
    if not 0.01 < target_abs_delta < 0.99:
        raise ValueError(
            f"target_abs_delta must be in (0.01, 0.99), got {target_abs_delta}"
        )
    if spot <= 0.0:
        raise ValueError(f"spot must be > 0, got {spot}")
    if t_years <= 0.0:
        raise ValueError(f"t_years must be > 0, got {t_years}")
    if dvol <= 0.0:
        raise ValueError(f"dvol must be > 0, got {dvol}")

    def residual(strike: float) -> float:
        iv = strike_iv(dvol, spot, strike, t_years * 365.0, surface)
        return abs(bs_delta(spot, strike, t_years, iv, side, r)) - target_abs_delta

    lo = spot * 0.01
    hi = spot * 20.0
    # residual is monotonic: negative-to-positive for puts, positive-to-
    # negative for calls. Bisection converges to the zero crossing either way.
    for _ in range(70):
        mid = 0.5 * (lo + hi)
        f_mid = residual(mid)
        if side == "put":
            if f_mid > 0.0:
                hi = mid
            else:
                lo = mid
        else:
            if f_mid > 0.0:
                lo = mid
            else:
                hi = mid
    strike = 0.5 * (lo + hi)
    if abs(residual(strike)) > 1e-4:
        raise ValueError(
            f"no strike in [{spot * 0.01}, {spot * 20.0}] reaches "
            f"|delta| = {target_abs_delta} for {side}"
        )
    return strike
