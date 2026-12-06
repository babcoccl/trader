"""Request and response models for the dashboard API (spec 3.1).

All routes sit under ``/api`` and speak JSON. Money and quantities are
``Decimal`` on the wire: pydantic v2 serializes them as strings, so no
precision is lost between Postgres NUMERIC(38,18) and the dashboard.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class LoginRequest(BaseModel):
    password: str


class ServiceStatus(BaseModel):
    name: str
    status: str
    last_heartbeat_at: datetime


class StatusOut(BaseModel):
    mode: str
    halted: bool
    halt_reason: str | None
    equity_usd: Decimal | None
    invested_fraction: float
    drawdown: float
    halt_at: float
    pending_plans: int
    last_check_at: datetime | None
    last_check_reason: str | None
    next_daily_decision_at: datetime
    last_trade_at: datetime | None
    services: list[ServiceStatus]


class DecisionOut(BaseModel):
    id: int
    cycle: str
    ran_at: datetime
    symbol: str | None
    target_weight: Decimal | None
    current_weight: Decimal | None
    action: str
    reason: str
    details: dict[str, Any]


class OrderOut(BaseModel):
    id: int
    client_order_id: str
    side: str
    type: str
    price: Decimal | None
    stop_price: Decimal | None
    quantity: Decimal
    status: str
    created_at: datetime


class PlanOut(BaseModel):
    id: int
    sleeve: str
    symbol: str
    side: str
    status: str
    reference_price: Decimal
    target_weight: Decimal
    size_fraction: Decimal
    entry_orders: list[Any]
    stop_price: Decimal | None
    worst_case_loss: Decimal
    est_fees: Decimal
    rationale: str
    expires_at: datetime
    decided_at: datetime | None
    decision_id: int
    created_at: datetime


class ApproveRequest(BaseModel):
    size_fraction: float = 1.0

    @field_validator("size_fraction")
    @classmethod
    def _allowed(cls, v: float) -> float:
        if v not in (1.0, 0.5, 0.25):
            raise ValueError("size_fraction must be one of 1.0, 0.5, 0.25")
        return v


class OpenOrderOut(OrderOut):
    symbol: str
    plan_id: int | None


class PositionOut(BaseModel):
    asset: str
    symbol: str
    quantity: Decimal
    price: Decimal | None
    value_usd: Decimal | None
    share: float | None
    avg_cost: Decimal
    unrealised_gain_usd: Decimal | None
    stop_price: Decimal | None
    plan_id: int | None
    resting_orders: list[OrderOut]


class ActivityItem(BaseModel):
    time: datetime
    kind: str
    ref_id: int
    text: str
    details: dict[str, Any]


class FundingRateOut(BaseModel):
    symbol: str
    venue: str
    time: datetime
    rate: Decimal
    interval_hours: int
    annual_rate: Decimal


class FundingOut(BaseModel):
    rates: list[FundingRateOut]
    t_bill_rate: float


class EquityPoint(BaseModel):
    time: datetime
    account: Decimal
    cash: Decimal
    btc: Decimal | None
    btc_eth: Decimal | None


class VetoScorecard(BaseModel):
    plans: int
    shadow_fills: int
    result_usd: Decimal | None


class SummaryOut(BaseModel):
    from_at: datetime | None
    to_at: datetime | None
    return_pct: float | None
    worst_drop_pct: float | None
    fees_usd: Decimal
    vetoes: VetoScorecard
    paper_vs_backtest_gap_pp: float | None


class WeeklyReportOut(BaseModel):
    week_start: str
    week_end: str
    message: str
    body_md: str
    tracking_gap_points: float | None
    paper_return: float | None
    backtest_return: float | None
    mean_uptime: float | None


class DigestOut(BaseModel):
    id: int
    day: date
    body_md: str
    stats: dict[str, Any]


class SettingOut(BaseModel):
    key: str
    value: Any
    updated_at: datetime | None


class SettingPut(BaseModel):
    value: Any


class HaltRequest(BaseModel):
    reason: str = "Manual halt from the dashboard."


class FlattenRequest(BaseModel):
    confirm: Literal["FLATTEN"]


class DailyRunOut(BaseModel):
    ran_at: datetime
    action: str
    reason: str


class RuleOut(BaseModel):
    name: str
    label: str
    positive: bool | None
    level: float | None
    distance: float | None


class RegimeOut(BaseModel):
    trend: str
    volatility: str | None
    sideways: bool | None
    vol_percentile: float | None
    adx: float | None
    text: str


class AssetRulesOut(BaseModel):
    symbol: str
    decided_at: datetime | None
    action: str | None
    reason: str | None
    last_close: float | None
    rules_positive: int | None
    rules: list[RuleOut]
    annual_vol: float | None
    raw_weight: float | None
    target_weight: Decimal | None
    current_weight: Decimal | None
    regime: RegimeOut | None


class IntradayAssetOut(BaseModel):
    symbol: str
    last_price: float | None
    nearest_stop_distance: float | None
    drop_bid: float | None
    drop_bid_distance: float | None


class IntradayRulesOut(BaseModel):
    ran_at: datetime
    action: str
    reason: str
    assets: list[IntradayAssetOut]


class ParameterOut(BaseModel):
    name: str
    value: str


class RulesOut(BaseModel):
    next_daily_decision_at: datetime
    latest_daily: DailyRunOut | None
    assets: list[AssetRulesOut]
    intraday: IntradayRulesOut | None
    parameters: list[ParameterOut]


class ShadowTradeOut(BaseModel):
    symbol: str
    opened_at: datetime
    entry_price: Decimal
    cost_usd: Decimal
    closed_at: datetime | None
    exit_price: Decimal | None
    pnl_usd: Decimal | None
    exit_reason: str | None


class ShadowSleeveOut(BaseModel):
    name: str
    title: str
    description: str
    started_on: date | None
    days: int
    equity_usd: Decimal | None
    return_fraction: float | None
    worst_drawdown: float | None
    account_return_fraction: float | None
    closed_trades: int
    winning_trades: int
    fees_usd: Decimal
    last_note: str | None
    last_day: date | None
    open: list[ShadowTradeOut]
    recent_closed: list[ShadowTradeOut]


class ShadowOut(BaseModel):
    sleeves: list[ShadowSleeveOut]


class OptionLegOut(BaseModel):
    side: Literal["put", "call"]
    is_short: bool
    strike: float


class StrategyPositionOut(BaseModel):
    symbol: str
    kind: Literal["spot", "option_cycle"]
    quantity: Decimal | None = None
    entry_price: Decimal | None = None
    mark_price: Decimal | None = None
    value_usd: Decimal | None = None
    weight: float | None = None
    unrealized_pnl_usd: Decimal | None = None
    stop_price: Decimal | None = None
    structure: str | None = None  # "put_credit" | "iron_condor"
    execution_target: str | None = None  # "IBIT"
    expiry: date | None = None
    dte_days: int | None = None
    legs: list[OptionLegOut] = Field(default_factory=list)
    credit_per_unit: float | None = None
    mtm_debit_per_unit: float | None = None
    max_risk_pct: float | None = None
    tp_target_pct: float | None = None
    tp_progress_pct: float | None = None
    opened_at: datetime | None = None


class StrategyClosedTradeOut(BaseModel):
    symbol: str
    opened_at: datetime
    closed_at: datetime
    entry_price: Decimal
    exit_price: Decimal | None
    pnl_usd: Decimal | None
    exit_reason: str | None
    structure: str | None = None
    dvol_entry: float | None = None


class StrategySeriesPointOut(BaseModel):
    day: date
    equity_usd: Decimal
    drawdown_pct: float


class StrategyIncubationOut(BaseModel):
    started_on: date | None
    days_elapsed: int
    target_days: int = 56
    progress_pct: float
    status: Literal["not_started", "incubating", "ready"]


class StrategyGateStateOut(BaseModel):
    regime: str | None
    rules_positive: int | None
    dvol: float | None
    dvol_pct: float | None
    dvol_gate_passed: bool | None
    active_structure: str
    allowed_now: bool
    quit_dd_breached: bool = False
    note: str | None = None


class StrategyOut(BaseModel):
    id: str
    title: str
    description: str
    sleeve_type: Literal["spot", "options"]
    mode: Literal["paper", "live"]
    target_weight: float
    current_weight: float | None
    drift_pct: float | None
    equity_usd: Decimal | None
    starting_equity_usd: Decimal
    return_pct: float | None
    drawdown_pct: float | None
    worst_drawdown_pct: float | None
    risk_limit_pct: float
    risk_headroom_pct: float | None
    closed_trades: int
    winning_trades: int
    fees_usd: Decimal
    last_updated: date | None
    incubation: StrategyIncubationOut
    gate: StrategyGateStateOut
    open_positions: list[StrategyPositionOut]
    recent_closed: list[StrategyClosedTradeOut]
    series: list[StrategySeriesPointOut]


class IncubationConePointOut(BaseModel):
    day: int
    p10_pct: float
    p50_pct: float
    p90_pct: float


class PortfolioSeriesPointOut(BaseModel):
    day: date
    combined_equity_usd: Decimal
    spot_equity_usd: Decimal | None
    options_equity_usd: Decimal | None
    drawdown_pct: float
    btc_benchmark_usd: Decimal | None
    btc_eth_benchmark_usd: Decimal | None
    cone_p10_usd: Decimal | None
    cone_p50_usd: Decimal | None
    cone_p90_usd: Decimal | None


class PortfolioRollupOut(BaseModel):
    mode: Literal["paper", "live"]
    combined_equity_usd: Decimal | None
    starting_equity_usd: Decimal
    return_pct: float | None
    drawdown_pct: float | None
    halt_limit_pct: float
    target_weights: dict[str, float]
    actual_weights: dict[str, float]
    max_drift_pct: float
    rebalance_cadence: Literal["monthly"] = "monthly"
    days_until_rebalance: int
    next_rebalance_date: date
    active_correlation_ref: float = 0.19
    cone_dd95_ref: float = -0.206
    in_incubation_cone: bool | None
    incubation: StrategyIncubationOut
    series: list[PortfolioSeriesPointOut]
    cone: list[IncubationConePointOut]


class StrategiesOut(BaseModel):
    portfolio: PortfolioRollupOut
    strategies: list[StrategyOut]


class SubsidyFillOut(BaseModel):
    time: datetime
    side: str
    price: Decimal
    quantity: Decimal
    notional_usd: Decimal
    fee_usd: Decimal
    pnl_usd: Decimal


class SubsidyGateOut(BaseModel):
    name: str
    passed: bool
    detail: str


class SubsidyOut(BaseModel):
    mode: str
    status: Literal["active", "throttled", "disabled"]
    reason: str
    trailing_30d_volume_usd: Decimal
    today_booster_volume_usd: Decimal
    booster_trades_30d: int
    booster_volume_30d_usd: Decimal
    booster_fees_30d_usd: Decimal
    tier: str
    maker_bps: float
    taker_bps: float
    target_volume_usd: Decimal
    remaining_to_target_usd: Decimal
    progress_pct: float
    daily_cap_usd: Decimal
    adx: float | None
    adx_max: float
    open_orders_usd: Decimal
    booster_net_pnl_30d_usd: Decimal
    recent_fills: list[SubsidyFillOut]
    expiring_5d_volume_usd: Decimal
    projected_30d_volume_usd: Decimal
    gates: list[SubsidyGateOut]


class BacktestParams(BaseModel):
    strategy_sleeve: str = "trend_momentum"
    asset_universe: list[str] = ["BTC-USD", "ETH-USD"]
    start_date: str = "2024-01-01"
    end_date: str = "2024-12-31"
    starting_capital: Decimal = Field(
        default=Decimal("10000.0"), gt=0, allow_inf_nan=False
    )
    assumed_fee_tier: str = "tier_1_maker"
    vol_target: float = 0.40
    drawdown_limit: float = 0.35
    extra_params: dict[str, Any] = Field(default_factory=dict)
    # Candidate-runner fields: named venue fee tier, execution style, the
    # preset's own params (merged over extra_params), trend blend and
    # whether to return the full series (sweeps set it False).
    fee_tier: str | None = None
    execution_mode: Literal["maker", "taker", "mixed"] = "maker"
    params: dict[str, Any] = Field(default_factory=dict)
    combine_trend: bool = False
    # Core-satellite blend: mix (1 - core_weight) of the candidate with
    # core_weight of the locked-in regime_composite baseline.
    combine_core: bool = False
    core_weight: float = Field(default=0.80, gt=0.0, lt=1.0)
    include_series: bool = True
    # Number of trials the strategy was selected over, for the Deflated
    # Sharpe Ratio multiple-testing correction (backtest statistics only).
    n_trials: int = Field(default=60, ge=1)

    @field_validator("start_date", "end_date")
    @classmethod
    def _iso_date(cls, v: str) -> str:
        date.fromisoformat(v)
        return v

    @model_validator(mode="after")
    def _ordered_dates(self) -> "BacktestParams":
        if date.fromisoformat(self.start_date) >= date.fromisoformat(self.end_date):
            raise ValueError("start_date must be before end_date")
        return self


class BacktestSummaryMetrics(BaseModel):
    cagr: float
    benchmark_cagr: float
    max_drawdown: float
    total_trades: int
    win_rate: float
    total_fees_paid: Decimal


class BacktestPoint(BaseModel):
    timestamp: str
    equity: Decimal
    benchmark_equity: Decimal
    drawdown: float
    asset_price: Decimal


class BacktestTrade(BaseModel):
    date: str
    asset: str
    side: Literal["BUY", "SELL"]
    size: Decimal
    price: Decimal
    pnl: Decimal
    fee: Decimal


class BacktestResult(BaseModel):
    summary_metrics: BacktestSummaryMetrics
    timeseries_data: list[BacktestPoint]
    trade_log: list[BacktestTrade]
    compact_summary: dict[str, Any] | None = None
    compact_report: str | None = None


class BacktestSweepParams(BaseModel):
    """Sweep candidate presets across fee tiers; series are not returned."""

    strategies: list[str] | None = None  # None: all candidate presets
    fee_tiers: list[str] | None = None  # None: spot/fut defaults per preset
    base: BacktestParams = Field(default_factory=BacktestParams)


class BacktestSweepResult(BaseModel):
    rows: list[dict[str, Any]]
    combined_markdown: str


class BacktestPresetsOut(BaseModel):
    fee_tiers: dict[str, Any]
    candidate_presets: dict[str, Any]
    data_availability: dict[str, Any]


FactorRegime = Literal["all", "uptrend", "mixed", "downtrend"]


class FactorBoardParams(BaseModel):
    """Factor board request: None/empty ``factors`` scores every spec."""

    # Bounded: the board scores assets x factors x horizons per request.
    assets: list[str] = Field(default=["BTC", "ETH"], max_length=10)
    horizons: list[int] = Field(default=[1, 3, 5, 10], max_length=10)
    regime_filter: FactorRegime = "all"
    factors: list[str] | None = Field(default=None, max_length=50)
    param_overrides: dict[str, dict[str, Any]] = Field(default_factory=dict)
    start_date: str | None = None
    end_date: str | None = None

    @field_validator("start_date", "end_date")
    @classmethod
    def _iso_date(cls, v: str | None) -> str | None:
        if v is not None:
            date.fromisoformat(v)
        return v

    @field_validator("param_overrides")
    @classmethod
    def _valid_overrides(
        cls, v: dict[str, dict[str, Any]]
    ) -> dict[str, dict[str, Any]]:
        # Deferred import: factors -> service -> schemas would be a cycle.
        from trader.backtest.factors import validate_param_overrides

        validate_param_overrides(v)
        return v


class FactorScoreRow(BaseModel):
    factor: str
    asset: str
    h: int
    data_status: str
    is_ic: float | str | None
    is_t_eff: float | str | None
    oos_ic: float | None
    oos_t_eff: float | None
    oos_n: int
    oos_q5_q1_bps: float | None
    full_ic: float | None
    verdict: str
    oos_p: float | None = None
    oos_q: float | None = None


class FactorBoardResult(BaseModel):
    rows: list[FactorScoreRow]
    compact_report: str
    data_range: dict[str, Any]
    data_availability: dict[str, Any]


class FactorPresetsOut(BaseModel):
    factors: dict[str, Any]
    default_horizons: list[int]
    assets: list[str]
    regimes: list[str]
    data_availability: dict[str, Any]


class OkOut(BaseModel):
    status: str = "ok"
    detail: dict[str, Any] = Field(default_factory=dict)


class YieldSummaryOut(BaseModel):
    configured: bool
    reachable: bool
    error: str | None = None
    health: dict[str, Any] | None = None
    briefing: dict[str, Any] | None = None
    scan: dict[str, Any] | None = None


class YieldNavOut(BaseModel):
    configured: bool
    reachable: bool
    error: str | None = None
    count: int = 0
    rows: list[dict[str, Any]] = Field(default_factory=list)


class YieldTradesOut(BaseModel):
    configured: bool
    reachable: bool
    error: str | None = None
    count: int = 0
    rows: list[dict[str, Any]] = Field(default_factory=list)


class YieldBriefingHistoryOut(BaseModel):
    configured: bool
    reachable: bool
    error: str | None = None
    dates: list[str] = Field(default_factory=list)


class YieldBriefingDocOut(BaseModel):
    date: str
    markdown: str
