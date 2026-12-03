"""Daily backtest engine.

Reproduces research/bt.py exactly on the committed fixture: weights decided
at the close of day t are applied at the open of day t+1, subject to the
trading band, with ``taker_fee + slippage`` charged on traded notional.
"""

import math
from dataclasses import dataclass, field
from typing import Any, Literal, NotRequired, TypedDict, cast

import numpy as np
import pandas as pd

from trader.backtest.costs import CostModel
from trader.strategy import ensemble, sizing

ANN = 365


def load_fixture(path: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Read the fixture CSV into (opens, closes) indexed by date.

    Columns are ``<symbol>_open`` and ``<symbol>_close``; returned frames have
    one column per symbol (e.g. ``BTC-USD``).
    """
    d = pd.read_csv(path, parse_dates=["date"]).set_index("date")
    symbols = [c[: -len("_open")] for c in d.columns if c.endswith("_open")]
    opens = d[[f"{s}_open" for s in symbols]]
    closes = d[[f"{s}_close" for s in symbols]]
    opens.columns = symbols
    closes.columns = symbols
    return opens, closes


def _target_weights(closes: pd.DataFrame, vol_target: float) -> pd.DataFrame:
    """Target weight per symbol for every date, from that day's close."""
    signals = {s: ensemble.signal(closes[s]) for s in closes.columns}
    vols = {s: sizing.annual_vol(closes[s]) for s in closes.columns}
    w = pd.DataFrame(index=closes.index, columns=closes.columns, dtype=float)
    for day in closes.index:
        w.loc[day] = sizing.target_weights(
            {s: signals[s][day] for s in closes.columns},
            {s: vols[s][day] for s in closes.columns},
            vol_target,
        )
    return w


class TradeFill(TypedDict):
    """One executed fill, in normalized (capital=1) units."""

    date: pd.Timestamp
    symbol: str
    side: Literal["BUY", "SELL"]
    size: float
    price: float
    pnl: float
    fee: float
    # True on fills that close a position; absent on legacy callers, where
    # the service falls back to ``side == "SELL" or pnl != 0``.
    closing: NotRequired[bool]


@dataclass
class BacktestResult:
    """Daily series produced by ``run`` plus summary statistics."""

    equity: pd.Series
    weights: pd.DataFrame
    turnover: pd.Series
    exposure: pd.Series = field(repr=False)
    # Fills captured at the open: date, symbol, side, size (units), price,
    # realized pnl (avg-cost basis), fee — all in normalized (capital=1) terms.
    trades: list["TradeFill"] = field(default_factory=list, repr=False)
    # Equity before caller-side adjustments (funding cashflows, idle-cash
    # yield): the series fee drag normalizes against. None means "equity".
    nav_equity: pd.Series | None = field(default=None, repr=False)
    # Post-band weights actually held each day (set by run_weights; None
    # elsewhere): the series the placebo gate permutes.
    held_weights: pd.DataFrame | None = field(default=None, repr=False)
    # Sum of |position value| / equity per bar: the share of capital
    # actually invested. Shorts and hedged books count fully, unlike the
    # net ``exposure``. None means "use |exposure|".
    gross_exposure: pd.Series | None = field(default=None, repr=False)

    def stats(
        self, start: str | None = None, end: str | None = None
    ) -> dict[str, float]:
        """CAGR, max drawdown, Sharpe, annual turnover, mean exposure.

        ``years`` is row count / periods-per-year, where periods-per-year is
        derived from the median index spacing (365 daily, 2190 at 4h, 8760 at
        1h), so daily and intraday series share one elapsed-time clock.
        """
        e = self.equity.loc[start:end]
        t = self.turnover.loc[start:end]
        x = self.exposure.loc[start:end]
        n_ret = len(e) - 1
        span_secs = (e.index[-1] - e.index[0]).total_seconds() if n_ret > 0 else 0.0
        # Sharpe/vol clock: actual observation rate over the span, so gapped
        # intraday series don't pretend every expected bar exists.
        ppy = (
            n_ret * ANN * 86400.0 / span_secs
            if span_secs > 0 and n_ret >= 2
            else float(ANN)
        )
        # CAGR/turnover clock: span plus one median bar so the final bar's
        # own duration counts. Uniform daily data yields len/365 exactly.
        step_secs = (
            float(e.index.to_series().diff().dt.total_seconds().median())
            if n_ret > 0
            else 0.0
        )
        years = (span_secs + step_secs) / (ANN * 86400.0)
        if not (years > 0):
            years = len(e) / ppy
        ret = e.pct_change().dropna()
        return {
            "cagr": (e.iloc[-1] / e.iloc[0]) ** (1 / years) - 1,
            "maxdd": (e / e.cummax() - 1).min(),
            "sharpe": ret.mean() / ret.std() * math.sqrt(ppy),
            "turnover_yr": t.sum() / years,
            "exposure": x.mean(),
        }


def run(
    opens: pd.DataFrame,
    closes: pd.DataFrame,
    cost: CostModel,
    vol_target: float = 0.40,
    band: float = 0.20,
    start: str = "2018-04-01",
    end: str = "2026-11-19",
) -> BacktestResult:
    """Run the daily backtest over ``closes.loc[start:end]``.

    Weights are computed for every date in ``closes`` first (weights used on
    day t are those of day t-1, 0 if none), so the start date can sit inside
    a longer history.
    """
    return run_weights(
        opens, closes, _target_weights(closes, vol_target), cost, band, start, end
    )


def limit_fill_price(
    side: Literal["BUY", "SELL"],
    limit_price: float,
    bar_open: float,
    bar_high: float,
    bar_low: float,
    trade_through_bps: float = 1.0,
) -> float | None:
    """Strict trade-through limit fill price, or ``None`` when unfilled.

    A favorable opening gap fills at the open. Otherwise the bar must trade
    strictly through the limit by ``trade_through_bps``; touching the limit
    does not fill.
    """
    cushion = trade_through_bps / 10_000
    if side == "BUY":
        if bar_open <= limit_price:
            return bar_open
        if bar_low < limit_price * (1 - cushion):
            return limit_price
        return None
    if bar_open >= limit_price:
        return bar_open
    if bar_high > limit_price * (1 + cushion):
        return limit_price
    return None


def audit_universe_coverage(
    closes: pd.DataFrame,
    start: str | None = None,
    end: str | None = None,
) -> dict[str, dict[str, Any]]:
    """Audit per-symbol listing history and missing bars over ``[start:end]``."""
    window = closes if start is None and end is None else closes.loc[start:end]
    total_bars = len(window.index)
    audit: dict[str, dict[str, Any]] = {}
    for symbol in window.columns:
        valid_flags = [bool(valid) for valid in window[symbol].notna().tolist()]
        valid_count = sum(valid_flags)
        missing_bars = total_bars - valid_count
        info: dict[str, Any]
        if valid_count == 0:
            info = {
                "first_valid": None,
                "last_valid": None,
                "total_bars": total_bars,
                "missing_bars": missing_bars,
                "pre_listing_bars": total_bars,
                "internal_gap_bars": 0,
                "partial_history": False,
            }
        else:
            first_pos = valid_flags.index(True)
            last_pos = total_bars - 1 - valid_flags[::-1].index(True)
            internal_gap_bars = valid_flags[first_pos : last_pos + 1].count(False)
            first_valid = pd.Timestamp(window.index[first_pos]).date().isoformat()
            last_valid = pd.Timestamp(window.index[last_pos]).date().isoformat()
            info = {
                "first_valid": first_valid,
                "last_valid": last_valid,
                "total_bars": total_bars,
                "missing_bars": missing_bars,
                "pre_listing_bars": first_pos,
                "internal_gap_bars": internal_gap_bars,
                "partial_history": first_pos > 0,
            }
        audit[str(symbol)] = info
    return audit


def run_weights(
    opens: pd.DataFrame,
    closes: pd.DataFrame,
    weights: pd.DataFrame,
    cost: CostModel,
    band: float = 0.20,
    start: str = "2018-04-01",
    end: str = "2026-11-19",
) -> BacktestResult:
    """Run the daily backtest with caller-supplied target weights.

    ``weights`` holds one target-weight row per date of ``closes``; the
    weights used on day t are those of day t-1 (shifted here, 0 if none),
    so the caller passes unshifted same-day weights.
    """
    idx = closes.loc[start:end].index
    tgt = weights.shift(1).reindex(idx).fillna(0.0)

    symbols = list(closes.columns)
    units = {s: 0.0 for s in symbols}
    cash = 1.0
    equity = pd.Series(index=idx, dtype=float)
    turnover = pd.Series(0.0, index=idx)
    held: list[dict[str, float]] = []
    exposure = pd.Series(index=idx, dtype=float)
    gross_exposure = pd.Series(index=idx, dtype=float)
    trades: list[TradeFill] = []
    basis = {s: 0.0 for s in symbols}

    for day in idx:
        o = opens.loc[day].astype(float)
        e = cash + sum(units[s] * o[s] for s in symbols if not math.isnan(o[s]))
        traded = 0.0
        new_units = dict(units)
        for s in symbols:
            if math.isnan(o[s]):  # not yet listed: weight 0, never traded
                continue
            cur = units[s] * o[s] / e
            t = float(tgt.loc[day, s])
            if sizing.should_trade(t, cur, band):
                traded += abs(t - cur) * e
                new_units[s] = t * e / o[s]
        if traded > 0:
            fee_paid = cost.trade_cost(traded, e)
            for s in symbols:
                if math.isnan(o[s]):
                    continue
                cur = units[s] * o[s] / e
                t = float(tgt.loc[day, s])
                if not sizing.should_trade(t, cur, band):
                    continue
                notional = abs(t - cur) * e
                qty = notional / o[s]
                prev_units = units[s]
                side: Literal["BUY", "SELL"]
                # (size, pnl, closing) legs: a reversal emits the closing
                # leg for the old position plus an opening leg for the new
                # one, each carrying its own share of the order's fee.
                legs: list[tuple[float, float, bool]]
                if t > cur:
                    side = "BUY"
                    if prev_units >= 0:
                        legs = [(qty, 0.0, False)]
                        basis[s] = (basis[s] * prev_units + notional) / (
                            prev_units + qty
                        )
                    else:
                        # Covering a short: pnl vs the short basis.
                        cover = min(qty, -prev_units)
                        pnl = (basis[s] - o[s]) * cover
                        remainder = qty - cover
                        legs = [(cover, pnl, True)]
                        if remainder > 1e-12:
                            # The remainder flips long at today's open.
                            legs.append((remainder, 0.0, False))
                        basis[s] = (
                            o[s]
                            if remainder > 1e-12
                            else (0.0 if abs(prev_units + cover) <= 1e-12 else basis[s])
                        )
                else:
                    side = "SELL"
                    if prev_units > 0:
                        sold = min(qty, prev_units)
                        pnl = (o[s] - basis[s]) * sold
                        remainder = qty - sold
                        legs = [(sold, pnl, True)]
                        if remainder > 1e-12:
                            # Flipping to a short opens it at today's open.
                            legs.append((remainder, 0.0, False))
                        basis[s] = (
                            o[s]
                            if remainder > 1e-12
                            else (0.0 if prev_units - sold <= 1e-12 else basis[s])
                        )
                    else:
                        # Adding to a short: extend the short basis.
                        legs = [(qty, 0.0, False)]
                        basis[s] = (basis[s] * -prev_units + notional) / (
                            -prev_units + qty
                        )
                for leg_qty, leg_pnl, leg_closing in legs:
                    trades.append(
                        {
                            "date": day,
                            "symbol": s,
                            "side": side,
                            "size": leg_qty,
                            "price": o[s],
                            "pnl": leg_pnl,
                            "fee": fee_paid * (leg_qty * o[s]) / traded,
                            "closing": leg_closing,
                        }
                    )
            units = new_units
            cash = (
                e
                - fee_paid
                - sum(units[s] * o[s] for s in symbols if not math.isnan(o[s]))
            )
            turnover[day] = traded / e
        held.append(
            {s: 0.0 if math.isnan(o[s]) else units[s] * o[s] / e for s in symbols}
        )
        c = closes.loc[day].astype(float)
        value = sum(units[s] * c[s] for s in symbols if not math.isnan(c[s]))
        equity[day] = cash + value
        exposure[day] = value / equity[day] if equity[day] != 0 else np.nan
        gross_exposure[day] = (
            sum(abs(units[s] * c[s]) for s in symbols if not math.isnan(c[s]))
            / equity[day]
            if equity[day] != 0
            else np.nan
        )

    return BacktestResult(
        equity=equity,
        weights=tgt,
        turnover=turnover,
        exposure=exposure,
        trades=trades,
        nav_equity=equity,
        held_weights=pd.DataFrame(held, index=idx),
        gross_exposure=gross_exposure,
    )


def _atr(bars: pd.DataFrame, period: int) -> pd.Series:
    """Wilder ATR of an intraday OHLC frame."""
    prev_close = bars["close"].shift(1)
    tr = pd.concat(
        [
            bars["high"] - bars["low"],
            (bars["high"] - prev_close).abs(),
            (bars["low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1 / period, min_periods=period).mean()


def run_intraday_flush_mr(
    bars: dict[str, pd.DataFrame],
    cost: CostModel,
    atr_period: int = 14,
    entry_atr_mult: float = 2.5,
    target_atr_mult: float = 1.0,
    max_hold_bars: int = 6,
    crash_veto_24h: float = -0.12,
    max_weight: float = 0.25,
    trade_through_bps: float = 5.0,
    bars_per_day: int = 6,
) -> BacktestResult:
    """Maker-only flush mean-reversion on hourly resampled bars.

    At each bar T the entry limit and crash veto use only bars up to T-1.
    A resting buy sits at ``prev_close - entry_atr_mult * ATR`` unless the
    trailing 24h return is under ``crash_veto_24h``; it fills when the bar's
    low trades through it by ``trade_through_bps``. A maker take-profit sits
    at ``fill + target_atr_mult * ATR``; the position is closed at market
    after ``max_hold_bars``. Maker fills pay ``maker_fee`` with no slippage;
    taker exits pay ``taker_fee + slippage``. Positions cap at
    ``max_weight`` of equity each. ``bars_per_day`` is the resampled
    frequency's bars in 24h (4h -> 6, 1h -> 24).
    """
    tt = trade_through_bps / 10_000
    idx = next(iter(bars.values())).index
    atr = {s: _atr(bars[s], atr_period) for s in bars}
    lookback = bars_per_day  # bars in 24h for the crash veto

    cash = 1.0
    positions: dict[str, dict[str, float]] = {}
    equity = pd.Series(index=idx, dtype=float)
    turnover = pd.Series(0.0, index=idx)
    exposure = pd.Series(index=idx, dtype=float)
    trades: list[TradeFill] = []

    prev: dict[str, pd.Series] = {}
    weights_rows: dict[pd.Timestamp, dict[str, float]] = {}
    for i, ts in enumerate(idx):
        # exits: TP limit, then max-hold taker close
        for s, pos in list(positions.items()):
            bar = bars[s].loc[ts]
            held = i - int(pos["i"])
            if bar["high"] >= pos["tp"] * (1 + tt):
                notional = pos["units"] * pos["tp"]
                fee = notional * cost.maker_fee
                cash += notional - fee
                trades.append(
                    TradeFill(
                        date=ts,
                        symbol=s,
                        side="SELL",
                        size=pos["units"],
                        price=pos["tp"],
                        pnl=(pos["tp"] - pos["basis"]) * pos["units"],
                        fee=fee,
                    )
                )
                turnover[ts] += notional
                del positions[s]
            elif held >= max_hold_bars:
                price = float(bar["close"])
                notional = pos["units"] * price
                fee = notional * (cost.taker_fee + cost.slippage)
                cash += notional - fee
                trades.append(
                    TradeFill(
                        date=ts,
                        symbol=s,
                        side="SELL",
                        size=pos["units"],
                        price=price,
                        pnl=(price - pos["basis"]) * pos["units"],
                        fee=fee,
                    )
                )
                turnover[ts] += notional
                del positions[s]

        # entries: limit placed from bar T-1 data, filled inside bar T
        for s, frame in bars.items():
            if s in positions or s not in prev:
                continue
            atr_prev = atr[s].iloc[i - 1]
            if pd.isna(atr_prev) or i <= lookback:
                continue
            ret_24h = prev[s]["close"] / frame["close"].iloc[i - 1 - lookback] - 1.0
            if ret_24h < crash_veto_24h:
                continue
            limit = prev[s]["close"] - entry_atr_mult * atr_prev
            bar = bars[s].loc[ts]
            if bar["low"] <= limit * (1 - tt):
                # Size against equity marked at the previous bar's close:
                # this bar's close is not knowable when the limit rests.
                e_prev = cash + sum(
                    p["units"] * float(prev[s2]["close"]) for s2, p in positions.items()
                )
                notional = min(max_weight * e_prev, cash)
                if notional <= 0:
                    continue
                fee = notional * cost.maker_fee
                units = (notional - fee) / limit
                cash -= notional
                positions[s] = {
                    "units": units,
                    "basis": limit,
                    "tp": limit + target_atr_mult * atr_prev,
                    "i": float(i),
                }
                trades.append(
                    TradeFill(
                        date=ts,
                        symbol=s,
                        side="BUY",
                        size=units,
                        price=limit,
                        pnl=0.0,
                        fee=fee,
                    )
                )
                turnover[ts] += notional

        equity[ts] = cash + sum(
            p["units"] * float(bars[s].loc[ts, "close"]) for s, p in positions.items()
        )
        exposure[ts] = (equity[ts] - cash) / equity[ts] if equity[ts] else np.nan
        weights_rows[ts] = {
            s: (
                p["units"] * float(bars[s].loc[ts, "close"]) / equity[ts]
                if (p := positions.get(s)) is not None and equity[ts]
                else 0.0
            )
            for s in bars
        }
        prev = {s: bars[s].loc[ts] for s in bars}

    weights = pd.DataFrame.from_dict(weights_rows, orient="index").fillna(0.0)
    return BacktestResult(
        equity=equity,
        weights=weights,
        turnover=turnover / equity,
        exposure=exposure,
        # Long-only book: gross exposure equals net exposure.
        gross_exposure=exposure,
        trades=trades,
        nav_equity=equity,
    )


def run_intraday_flush_perp(
    bars: dict[str, pd.DataFrame],
    cost: CostModel,
    funding_daily: pd.DataFrame | None = None,
    *,
    allow_short: bool = True,
    atr_period: int = 14,
    entry_atr_mult: float = 2.5,
    target_atr_mult: float = 1.0,
    stop_atr_mult: float = 2.0,
    max_hold_bars: int = 6,
    crash_veto_24h: float = -0.12,
    pump_veto_24h: float = 0.12,
    max_weight: float = 0.25,
    trade_through_bps: float = 5.0,
    bars_per_day: int = 6,
    daily_gate: pd.Series | None = None,
) -> BacktestResult:
    """Bidirectional flush/squeeze mean-reversion on perp fees.

    Same causal structure as ``run_intraday_flush_mr`` but two-sided:
    a resting long at ``prev_close - entry_atr_mult * ATR`` (vetoed when
    ``ret_24h < crash_veto_24h``) and a resting short at
    ``prev_close + entry_atr_mult * ATR`` (vetoed when
    ``ret_24h > pump_veto_24h``). A bar touching both limits is skipped —
    the intrabar direction is ambiguous. Exits check worst-case first:
    stop-loss (taker, checked on the entry bar too), then maker
    take-profit (never on the entry bar), then a taker close at
    ``max_hold_bars``. ``daily_gate`` is a daily boolean: entries are
    allowed only when it is True on ``ts.normalize() - 1 day``.

    Cash is a signed-units ledger (``units * side`` shares): an entry
    moves ``-side * notional - fee`` and an exit ``side * proceeds - fee``,
    so each fill costs exactly ``fee`` of equity on both sides. Funding
    accrues per open bar as ``-signed_notional * rate_8h * 3.0 /
    bars_per_day`` into cash, where ``rate_8h`` is the funding_daily
    value on the prior UTC day: positive rates pay shorts, charge longs.
    """
    tt = trade_through_bps / 10_000
    idx = next(iter(bars.values())).index
    atr = {s: _atr(bars[s], atr_period) for s in bars}
    lookback = bars_per_day
    taker_rate = cost.taker_fee + cost.slippage

    cash = 1.0
    positions: dict[str, dict[str, float]] = {}
    equity = pd.Series(index=idx, dtype=float)
    turnover = pd.Series(0.0, index=idx)
    exposure = pd.Series(index=idx, dtype=float)
    gross_exposure = pd.Series(index=idx, dtype=float)
    trades: list[TradeFill] = []

    def _funding(ts: pd.Timestamp, s: str) -> float:
        if funding_daily is None or s not in funding_daily.columns:
            return 0.0
        d = ts.normalize() - pd.Timedelta(days=1)
        if d in funding_daily.index:
            v = float(cast(float, funding_daily.at[d, s]))
            return v if np.isfinite(v) else 0.0
        return 0.0

    def _gated(ts: pd.Timestamp) -> bool:
        if daily_gate is None:
            return True
        d = ts.normalize() - pd.Timedelta(days=1)
        return bool(daily_gate.get(d, False))

    def _close(
        ts: pd.Timestamp,
        s: str,
        pos: dict[str, float],
        price: float,
        fee_rate: float,
    ) -> tuple[float, float]:
        """Book the exit fill; return (cash delta, exit notional)."""
        side = pos["side"]
        notional = pos["units"] * price
        fee = notional * fee_rate
        trades.append(
            TradeFill(
                date=ts,
                symbol=s,
                side="SELL" if side > 0 else "BUY",
                size=pos["units"],
                price=price,
                pnl=(price - pos["basis"]) * pos["units"] * side,
                fee=fee,
                closing=True,
            )
        )
        del positions[s]
        return side * notional - fee, notional

    prev: dict[str, pd.Series] = {}
    weights_rows: dict[pd.Timestamp, dict[str, float]] = {}
    for i, ts in enumerate(idx):
        # Exits for positions entered on earlier bars: stop, TP, timeout.
        exited_symbols: set[str] = set()
        for s, pos in list(positions.items()):
            bar = bars[s].loc[ts]
            held = i - int(pos["i"])
            if pos["side"] > 0:
                stop_hit = bool(bar["low"] <= pos["stop"])
                tp_hit = bool(bar["high"] >= pos["tp"] * (1 + tt))
            else:
                stop_hit = bool(bar["high"] >= pos["stop"])
                tp_hit = bool(bar["low"] <= pos["tp"] * (1 - tt))
            if stop_hit:
                delta, exited = _close(ts, s, pos, pos["stop"], taker_rate)
            elif tp_hit:
                delta, exited = _close(ts, s, pos, pos["tp"], cost.maker_fee)
            elif held >= max_hold_bars:
                delta, exited = _close(ts, s, pos, float(bar["close"]), taker_rate)
            else:
                continue
            cash += delta
            turnover[ts] += exited
            exited_symbols.add(s)

        # Size every entry on the same pre-fill snapshot: positions that
        # fill this bar must not inflate later entries' equity marks, and
        # a symbol that just exited does not re-enter the same bar (the
        # resting order could not have existed before the close).
        e_prev = cash + sum(
            p["units"] * p["side"] * float(prev[s2]["close"])
            for s2, p in positions.items()
            if s2 in prev
        )
        # Entries: resting limits priced off bar T-1 data only.
        for s, frame in bars.items():
            if s in positions or s in exited_symbols or s not in prev:
                continue
            atr_prev = atr[s].iloc[i - 1]
            if pd.isna(atr_prev) or i <= lookback or not _gated(ts):
                continue
            ret_24h = prev[s]["close"] / frame["close"].iloc[i - 1 - lookback] - 1.0
            bar = bars[s].loc[ts]
            long_limit = prev[s]["close"] - entry_atr_mult * atr_prev
            short_limit = prev[s]["close"] + entry_atr_mult * atr_prev
            # A disabled or vetoed order never rests: only eligible orders
            # can touch, so a disabled short cannot block a long fill.
            long_eligible = ret_24h >= crash_veto_24h
            short_eligible = allow_short and ret_24h <= pump_veto_24h
            long_touched = long_eligible and bool(bar["low"] <= long_limit * (1 - tt))
            short_touched = short_eligible and bool(
                bar["high"] >= short_limit * (1 + tt)
            )
            if long_touched and short_touched:
                continue
            if not (long_touched or short_touched):
                continue
            side = 1.0 if long_touched else -1.0
            limit = long_limit if long_touched else short_limit
            # Longs also stay inside the unlevered cash balance.
            notional = max_weight * e_prev
            if side > 0:
                notional = min(notional, cash)
            if notional <= 0:
                continue
            fee = notional * cost.maker_fee
            units = notional / limit
            cash += -side * notional - fee
            positions[s] = {
                "units": units,
                "side": side,
                "basis": limit,
                "tp": limit + side * target_atr_mult * atr_prev,
                "stop": limit - side * stop_atr_mult * atr_prev,
                "i": float(i),
            }
            trades.append(
                TradeFill(
                    date=ts,
                    symbol=s,
                    side="BUY" if side > 0 else "SELL",
                    size=units,
                    price=limit,
                    pnl=0.0,
                    fee=fee,
                    closing=False,
                )
            )
            turnover[ts] += notional
            # Stop is checked on the entry bar against the adverse
            # extreme; the maker TP is not.
            pos = positions[s]
            stop_hit = (
                bool(bar["low"] <= pos["stop"])
                if side > 0
                else bool(bar["high"] >= pos["stop"])
            )
            if stop_hit:
                delta, exited = _close(ts, s, pos, pos["stop"], taker_rate)
                cash += delta
                turnover[ts] += exited

        # Funding accrual on positions open at this bar's close.
        for s, pos in positions.items():
            rate = _funding(ts, s)
            if rate:
                signed_notional = (
                    pos["units"] * float(bars[s].loc[ts, "close"]) * pos["side"]
                )
                cash -= signed_notional * rate * 3.0 / bars_per_day

        e_bar = cash + sum(
            p["units"] * p["side"] * float(bars[s].loc[ts, "close"])
            for s, p in positions.items()
        )
        equity[ts] = e_bar
        gross = sum(
            abs(p["units"] * float(bars[s].loc[ts, "close"]))
            for s, p in positions.items()
        )
        exposure[ts] = (e_bar - cash) / e_bar if e_bar else np.nan
        gross_exposure[ts] = gross / e_bar if e_bar else np.nan
        weights_rows[ts] = {
            s: (
                p["units"] * p["side"] * float(bars[s].loc[ts, "close"]) / e_bar
                if (p := positions.get(s)) is not None and e_bar
                else 0.0
            )
            for s in bars
        }
        prev = {s: bars[s].loc[ts] for s in bars}

    weights = pd.DataFrame.from_dict(weights_rows, orient="index").fillna(0.0)
    return BacktestResult(
        equity=equity,
        weights=weights,
        turnover=turnover / equity,
        exposure=exposure,
        gross_exposure=gross_exposure,
        trades=trades,
        nav_equity=equity,
        held_weights=weights,
    )


def run_intraday_vol_breakout_perp(
    bars: dict[str, pd.DataFrame],
    cost: CostModel,
    funding_daily: pd.DataFrame | None = None,
    *,
    entry_mode: Literal["intrabar_stop", "close_confirm"] = "intrabar_stop",
    exit_mode: Literal["fixed_tp", "trailing_stop"] = "fixed_tp",
    allow_short: bool = True,
    atr_period: int = 14,
    entry_atr_mult: float = 2.5,
    target_atr_mult: float = 2.0,
    stop_atr_mult: float = 1.0,
    trail_atr_mult: float = 1.5,
    max_hold_bars: int = 6,
    max_weight: float = 0.25,
    risk_per_trade: float | None = None,
    entry_slippage_bps: float = 5.0,
    bars_per_day: int = 6,
    daily_gate: pd.Series | None = None,
) -> BacktestResult:
    """Bidirectional 4h volatility-expansion breakout on perp fees.

    Trades **with** a ±``entry_atr_mult * ATR`` impulse from ``prev_close``:
    - ``intrabar_stop``: enters on stop trigger with adverse ``entry_slippage_bps``
      (honoring gap-opens beyond trigger), skips bars touching both eligible
      triggers, and checks same-bar stop-loss against the adverse extreme
      (same-bar TP is never allowed).
    - ``close_confirm``: enters at ``bar["close"]`` with adverse slippage when
      the bar closes beyond the trigger; exits start on the next bar.

    Exits on subsequent bars check worst-case priority: (1) stop-loss
    (``taker_fee + slippage``), (2) resting maker TP limit with 5 bps
    trade-through (``maker_fee``, ``exit_mode == "fixed_tp"`` only),
    (3) timeout at ``max_hold_bars`` (``taker_fee + slippage``). When
    ``exit_mode == "trailing_stop"``, the stop ratchets causally after bar
    ``i``'s exit check using bar ``i``'s high/low and ATR.
    """
    if entry_mode not in ("intrabar_stop", "close_confirm"):
        raise ValueError(f"unknown entry_mode {entry_mode!r}")
    if exit_mode not in ("fixed_tp", "trailing_stop"):
        raise ValueError(f"unknown exit_mode {exit_mode!r}")

    slip = entry_slippage_bps / 10_000
    tt = 5.0 / 10_000
    idx = next(iter(bars.values())).index
    for f in list(bars.values())[1:]:
        idx = idx.union(f.index)
    atr = {s: _atr(bars[s], atr_period) for s in bars}
    taker_rate = cost.taker_fee + cost.slippage

    cash = 1.0
    positions: dict[str, dict[str, float]] = {}
    equity = pd.Series(index=idx, dtype=float)
    turnover = pd.Series(0.0, index=idx)
    exposure = pd.Series(index=idx, dtype=float)
    gross_exposure = pd.Series(index=idx, dtype=float)
    trades: list[TradeFill] = []

    def _funding(ts: pd.Timestamp, s: str) -> float:
        if funding_daily is None or s not in funding_daily.columns:
            return 0.0
        d = ts.normalize() - pd.Timedelta(days=1)
        if d in funding_daily.index:
            v = float(cast(float, funding_daily.at[d, s]))
            return v if np.isfinite(v) else 0.0
        return 0.0

    def _gated(ts: pd.Timestamp) -> bool:
        if daily_gate is None:
            return True
        d = ts.normalize() - pd.Timedelta(days=1)
        return bool(daily_gate.get(d, False))

    def _close(
        ts: pd.Timestamp,
        s: str,
        pos: dict[str, float],
        price: float,
        fee_rate: float,
    ) -> tuple[float, float]:
        side = pos["side"]
        notional = pos["units"] * price
        fee = notional * fee_rate
        trades.append(
            TradeFill(
                date=ts,
                symbol=s,
                side="SELL" if side > 0 else "BUY",
                size=pos["units"],
                price=price,
                pnl=(price - pos["basis"]) * pos["units"] * side,
                fee=fee,
                closing=True,
            )
        )
        del positions[s]
        return side * notional - fee, notional

    def _ratchet_stop(
        s: str, pos: dict[str, float], bar: pd.Series, ts: pd.Timestamp
    ) -> None:
        atr_now = atr[s].loc[ts]
        atr_val = float(atr_now) if pd.notna(atr_now) else pos["atr_prev"]
        close_px = float(bar["close"])
        if pos["side"] > 0:
            pos["stop"] = max(pos["stop"], close_px - trail_atr_mult * atr_val)
        else:
            pos["stop"] = min(pos["stop"], close_px + trail_atr_mult * atr_val)

    prev: dict[str, pd.Series] = {}
    prev_atr: dict[str, float] = {}
    weights_rows: dict[pd.Timestamp, dict[str, float]] = {}
    for i, ts in enumerate(idx):
        exited_symbols: set[str] = set()
        for s, pos in list(positions.items()):
            if ts not in bars[s].index:
                continue
            bar = bars[s].loc[ts]
            held = i - int(pos["i"])
            if pos["side"] > 0:
                stop_hit = bool(bar["low"] <= pos["stop"])
                tp_hit = exit_mode == "fixed_tp" and bool(
                    bar["high"] >= pos["tp"] * (1 + tt)
                )
            else:
                stop_hit = bool(bar["high"] >= pos["stop"])
                tp_hit = exit_mode == "fixed_tp" and bool(
                    bar["low"] <= pos["tp"] * (1 - tt)
                )
            if stop_hit:
                stop_px = (
                    min(float(bar["open"]), pos["stop"])
                    if pos["side"] > 0
                    else max(float(bar["open"]), pos["stop"])
                )
                delta, exited = _close(ts, s, pos, stop_px, taker_rate)
            elif tp_hit:
                delta, exited = _close(ts, s, pos, pos["tp"], cost.maker_fee)
            elif held >= max_hold_bars:
                delta, exited = _close(ts, s, pos, float(bar["close"]), taker_rate)
            else:
                if exit_mode == "trailing_stop":
                    _ratchet_stop(s, pos, bar, ts)
                continue
            cash += delta
            turnover[ts] += exited
            exited_symbols.add(s)

        e_prev = cash + sum(
            p["units"] * p["side"] * p["mark"] for p in positions.values()
        )
        for s in bars:
            if (
                s in positions
                or s in exited_symbols
                or s not in prev
                or ts not in bars[s].index
            ):
                continue
            atr_prev = prev_atr[s]
            if not np.isfinite(atr_prev) or not _gated(ts):
                continue
            bar = bars[s].loc[ts]
            prev_close = float(prev[s]["close"])
            long_trigger = prev_close + entry_atr_mult * atr_prev
            short_trigger = prev_close - entry_atr_mult * atr_prev
            long_eligible = True
            short_eligible = allow_short

            if entry_mode == "intrabar_stop":
                long_touched = long_eligible and bool(bar["high"] >= long_trigger)
                short_touched = short_eligible and bool(bar["low"] <= short_trigger)
                if long_touched and short_touched:
                    continue
                if not (long_touched or short_touched):
                    continue
                side = 1.0 if long_touched else -1.0
                bar_open = float(bar["open"])
                if side > 0:
                    fill = (
                        min(float(bar["high"]), long_trigger * (1 + slip))
                        if bar_open < long_trigger
                        else bar_open * (1 + slip)
                    )
                else:
                    fill = (
                        max(float(bar["low"]), short_trigger * (1 - slip))
                        if bar_open > short_trigger
                        else bar_open * (1 - slip)
                    )
            else:
                long_touched = long_eligible and bool(bar["close"] >= long_trigger)
                short_touched = short_eligible and bool(bar["close"] <= short_trigger)
                if long_touched and short_touched:
                    continue
                if not (long_touched or short_touched):
                    continue
                side = 1.0 if long_touched else -1.0
                fill = float(bar["close"]) * (1 + side * slip)

            if risk_per_trade is not None:
                stop_dist_pct = (stop_atr_mult * atr_prev) / fill
                notional = min(
                    max_weight * e_prev,
                    (risk_per_trade * e_prev) / max(stop_dist_pct, 1e-6),
                )
            else:
                notional = max_weight * e_prev
            if side > 0:
                notional = min(notional, cash)
            if notional <= 0:
                continue
            fee = notional * taker_rate
            units = notional / fill
            cash += -side * notional - fee
            positions[s] = {
                "units": units,
                "side": side,
                "basis": fill,
                "mark": float(bar["close"]),
                "tp": fill + side * target_atr_mult * atr_prev,
                "stop": fill - side * stop_atr_mult * atr_prev,
                "atr_prev": atr_prev,
                "i": float(i),
            }
            trades.append(
                TradeFill(
                    date=ts,
                    symbol=s,
                    side="BUY" if side > 0 else "SELL",
                    size=units,
                    price=fill,
                    pnl=0.0,
                    fee=fee,
                    closing=False,
                )
            )
            turnover[ts] += notional
            if entry_mode == "intrabar_stop":
                pos = positions[s]
                stop_hit = (
                    bool(bar["low"] <= pos["stop"])
                    if side > 0
                    else bool(bar["high"] >= pos["stop"])
                )
                if stop_hit:
                    delta, exited = _close(ts, s, pos, pos["stop"], taker_rate)
                    cash += delta
                    turnover[ts] += exited
            if (
                entry_mode == "intrabar_stop"
                and exit_mode == "trailing_stop"
                and s in positions
            ):
                _ratchet_stop(s, positions[s], bar, ts)

        for s, pos in positions.items():
            if ts in bars[s].index:
                pos["mark"] = float(bars[s].loc[ts, "close"])
            else:
                continue
            rate = _funding(ts, s)
            if rate:
                signed_notional = pos["units"] * pos["mark"] * pos["side"]
                cash -= signed_notional * rate * 3.0 / bars_per_day

        e_bar = cash + sum(
            p["units"] * p["side"] * p["mark"] for p in positions.values()
        )
        equity[ts] = e_bar
        gross = sum(abs(p["units"] * p["mark"]) for p in positions.values())
        exposure[ts] = (e_bar - cash) / e_bar if e_bar else np.nan
        gross_exposure[ts] = gross / e_bar if e_bar else np.nan
        weights_rows[ts] = {
            s: (
                p["units"] * p["side"] * p["mark"] / e_bar
                if (p := positions.get(s)) is not None and e_bar
                else 0.0
            )
            for s in bars
        }
        for s in bars:
            if ts in bars[s].index:
                prev[s] = bars[s].loc[ts]
                v = atr[s].loc[ts]
                prev_atr[s] = float(v) if pd.notna(v) else math.nan

    weights = pd.DataFrame.from_dict(weights_rows, orient="index").fillna(0.0)
    return BacktestResult(
        equity=equity,
        weights=weights,
        turnover=turnover / equity,
        exposure=exposure,
        gross_exposure=gross_exposure,
        trades=trades,
        nav_equity=equity,
        held_weights=weights,
    )


def run_intraday_session_flow(
    bars: dict[str, pd.DataFrame],
    daily_signal: pd.DataFrame,
    cost: CostModel,
    *,
    entry_hour_utc: int = 13,
    exit_hour_utc: int = 21,
    max_weight: float = 0.50,
    weekdays_only: bool = True,
) -> BacktestResult:
    """US-session window perp sleeve: enter at ``entry_hour_utc``, flat by
    ``exit_hour_utc`` every eligible day.

    ``daily_signal`` holds signed targets in {-1, 0, +1} decided on data
    ``<= D``; it is shifted one calendar day so day ``D``'s session reads
    strictly ``<= D-1``. On each eligible UTC date (``day_of_week < 5``
    when ``weekdays_only``) the sleeve opens at the ``open`` of the bar
    ``hour == entry_hour_utc`` with per-symbol signed weight
    ``(sig[s] / n_active) * max_weight`` and closes flat at the ``close``
    of the bar ``hour == exit_hour_utc - 1``. Both fills pay
    ``taker_fee + slippage``. Cash is the signed-units ledger used by
    ``run_intraday_flush_perp``: an entry moves ``-side * notional - fee``
    and an exit ``side * proceeds - fee``. Outside the session and on
    weekends exposure is exactly 0.
    """
    idx = next(iter(bars.values())).index
    for f in list(bars.values())[1:]:
        idx = idx.union(f.index)
    taker_rate = cost.taker_fee + cost.slippage
    close_hour = exit_hour_utc - 1

    cash = 1.0
    positions: dict[str, dict[str, Any]] = {}
    equity = pd.Series(index=idx, dtype=float)
    turnover = pd.Series(0.0, index=idx)
    exposure = pd.Series(index=idx, dtype=float)
    gross_exposure = pd.Series(index=idx, dtype=float)
    trades: list[TradeFill] = []
    weights_rows: dict[pd.Timestamp, dict[str, float]] = {}
    active_weights_rows: dict[pd.Timestamp, dict[str, float]] = {}

    for ts in idx:
        day = ts.normalize()

        # Session open at the entry bar's open. Entries come before exits
        # so a one-bar window (exit_hour_utc - 1 == entry_hour_utc) still
        # closes on the same bar instead of carrying overnight. The
        # prior-day signal gates the day: sessions past the daily
        # fixture's end still trade when day-1's signal exists.
        prev_day = day - pd.Timedelta(days=1)
        if (
            ts.hour == entry_hour_utc
            and not positions
            and prev_day in daily_signal.index
            and (not weekdays_only or day.day_of_week < 5)
        ):
            row = daily_signal.loc[prev_day]
            actives = [
                (s, w)
                for s in bars
                if s in row and ts in bars[s].index
                for w in (float(row[s]),)
                if np.isfinite(w) and w != 0.0
            ]
            if actives:
                e_mark = cash  # positions are empty by construction
                n = len(actives)
                for s, w in actives:
                    side = 1.0 if w > 0 else -1.0
                    notional = abs(w) / n * max_weight * e_mark
                    if side > 0:
                        notional = min(notional, cash)
                    if notional <= 0:
                        continue
                    price = float(bars[s].loc[ts, "open"])
                    fee = notional * taker_rate
                    units = notional / price
                    cash += -side * notional - fee
                    positions[s] = {
                        "units": units,
                        "side": side,
                        "basis": price,
                        "mark": price,
                        "close_after": day + pd.Timedelta(hours=close_hour),
                    }
                    trades.append(
                        TradeFill(
                            date=ts,
                            symbol=s,
                            side="BUY" if side > 0 else "SELL",
                            size=units,
                            price=price,
                            pnl=0.0,
                            fee=fee,
                            closing=False,
                        )
                    )
                    turnover[ts] += notional

        # Record weights held during this bar (open -> close, before exits)
        # so 1-bar sessions still carry non-zero active weights for G6.
        e_active = cash + sum(
            p["units"]
            * p["side"]
            * (float(bars[s].loc[ts, "open"]) if ts in bars[s].index else p["mark"])
            for s, p in positions.items()
        )
        active_weights_rows[ts] = {
            s: (
                p["units"]
                * p["side"]
                * (float(bars[s].loc[ts, "open"]) if ts in bars[s].index else p["mark"])
                / e_active
                if (p := positions.get(s)) is not None and e_active
                else 0.0
            )
            for s in bars
        }

        # Session close: flat at the close of the ``close_hour`` bar, or at
        # the close of the symbol's first bar at or after that deadline —
        # a gap crossing midnight cannot leave a position marked outside
        # the session. A symbol whose frame simply ends mid-session is
        # closed on its last bar so no fill goes unbooked.
        for s, pos in list(positions.items()):
            if ts not in bars[s].index:
                continue
            if ts >= pos["close_after"] or ts == bars[s].index[-1]:
                price = float(bars[s].loc[ts, "close"])
                notional = pos["units"] * price
                fee = notional * taker_rate
                cash += pos["side"] * notional - fee
                trades.append(
                    TradeFill(
                        date=ts,
                        symbol=s,
                        side="SELL" if pos["side"] > 0 else "BUY",
                        size=pos["units"],
                        price=price,
                        pnl=(price - pos["basis"]) * pos["units"] * pos["side"],
                        fee=fee,
                        closing=True,
                    )
                )
                turnover[ts] += notional
                del positions[s]

        # Mark open positions at this bar's close, or at their last seen
        # close when a symbol's frame skips this timestamp.
        for s, pos in positions.items():
            if ts in bars[s].index:
                pos["mark"] = float(bars[s].loc[ts, "close"])

        e_bar = cash + sum(
            p["units"] * p["side"] * p["mark"] for p in positions.values()
        )
        equity[ts] = e_bar
        gross = sum(abs(p["units"] * p["mark"]) for p in positions.values())
        exposure[ts] = (e_bar - cash) / e_bar if e_bar else np.nan
        gross_exposure[ts] = gross / e_bar if e_bar else np.nan
        weights_rows[ts] = {
            s: (
                p["units"] * p["side"] * p["mark"] / e_bar
                if (p := positions.get(s)) is not None and e_bar
                else 0.0
            )
            for s in bars
        }

    weights = pd.DataFrame.from_dict(weights_rows, orient="index").fillna(0.0)
    held_weights = pd.DataFrame.from_dict(active_weights_rows, orient="index").fillna(
        0.0
    )
    return BacktestResult(
        equity=equity,
        weights=weights,
        turnover=turnover / equity,
        exposure=exposure,
        gross_exposure=gross_exposure,
        trades=trades,
        nav_equity=equity,
        held_weights=held_weights,
    )
