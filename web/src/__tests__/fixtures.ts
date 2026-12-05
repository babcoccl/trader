import type {
  DecisionOut,
  OpenOrderOut,
  PlanOut,
  RuleOut,
  RulesOut,
  StatusOut,
  StrategiesOut,
  StrategyOut,
  StrategyPositionOut,
  SubsidyOut,
  WeeklyReportOut,
} from "../api/client";

function iso(msAgo: number): string {
  return new Date(Date.now() - msAgo).toISOString();
}

function day(msAgo: number): string {
  return iso(msAgo).slice(0, 10);
}

export function makeStatus(overrides: Partial<StatusOut> = {}): StatusOut {
  return {
    mode: "paper",
    halted: false,
    halt_reason: null,
    equity_usd: "10420.500000000000000000",
    invested_fraction: 0.42,
    drawdown: 0.03,
    halt_at: 0.35,
    pending_plans: 1,
    last_check_at: iso(10_000),
    last_check_reason: "Checked prices. Nothing to do.",
    next_daily_decision_at: new Date(Date.now() + 5 * 3600_000).toISOString(),
    last_trade_at: iso(2 * 24 * 3600_000),
    services: [
      { name: "collector", status: "ok", last_heartbeat_at: iso(5_000) },
      { name: "engine", status: "ok", last_heartbeat_at: iso(5_000) },
      { name: "executor", status: "ok", last_heartbeat_at: iso(5_000) },
    ],
    ...overrides,
  };
}

export function makeDecision(overrides: Partial<DecisionOut> = {}): DecisionOut {
  return {
    id: 61,
    cycle: "intraday",
    ran_at: iso(60_000),
    symbol: null,
    target_weight: null,
    current_weight: null,
    action: "none",
    reason: "Checked prices. Nothing to do.",
    details: {},
    ...overrides,
  };
}

export function makeOpenOrder(overrides: Partial<OpenOrderOut> = {}): OpenOrderOut {
  return {
    id: 9,
    client_order_id: "5-1",
    symbol: "ETH-USD",
    side: "buy",
    type: "limit",
    price: "2900",
    stop_price: null,
    quantity: "0.1",
    status: "open",
    plan_id: 5,
    created_at: iso(3600_000),
    ...overrides,
  };
}

export function makePlan(overrides: Partial<PlanOut> = {}): PlanOut {
  return {
    id: 5,
    sleeve: "trend",
    symbol: "BTC-USD",
    side: "buy",
    status: "completed",
    reference_price: "60000",
    target_weight: "0.06",
    size_fraction: "1",
    entry_orders: [
      {
        side: "buy",
        type: "limit",
        price: "59800",
        stop_price: null,
        quantity: "0.01",
      },
    ],
    stop_price: "45000",
    worst_case_loss: "10",
    est_fees: "2",
    rationale: "raise BTC-USD inside the monthly rebalance band",
    expires_at: new Date(Date.now() + 4 * 3600_000).toISOString(),
    decided_at: null,
    decision_id: 1,
    created_at: iso(2 * 3600_000),
    ...overrides,
  };
}

const RULE_FIXTURE: [string, string, boolean | null][] = [
  ["sma50", "Price above its 50-day average", true],
  ["sma100", "Price above its 100-day average", false],
  ["sma200", "Price above its 200-day average", false],
  ["momentum30", "Price above its level 30 days ago", true],
  ["momentum90", "Price above its level 90 days ago", false],
  ["momentum180", "Price above its level 180 days ago", false],
  [
    "breakout20",
    "20-day breakout (on at a 20-day high, off at a 10-day low)",
    false,
  ],
  [
    "breakout55",
    "55-day breakout (on at a 55-day high, off at a 27-day low)",
    false,
  ],
  [
    "breakout100",
    "100-day breakout (on at a 100-day high, off at a 50-day low)",
    null,
  ],
];

function makeRuleOut(
  [name, label, positive]: [string, string, boolean | null],
  i: number,
): RuleOut {
  const level = 50000 + i * 100;
  return {
    name,
    label,
    positive,
    level,
    distance: (i % 3 === 0 ? 1 : -1) * (0.012 + i * 0.003),
  };
}

export function makeRulesOut(overrides: Partial<RulesOut> = {}): RulesOut {
  return {
    next_daily_decision_at: new Date(Date.now() + 5 * 3600_000).toISOString(),
    latest_daily: {
      ran_at: iso(3600_000),
      action: "none",
      reason: "Checked. Nothing to do.",
    },
    assets: ["BTC-USD", "ETH-USD"].map((symbol) => ({
      symbol,
      decided_at: iso(3600_000),
      action: "none",
      reason: `Checked ${symbol}. 2 of 9 rules positive. Target 0%, holding 0%.`,
      last_close: 60000,
      rules_positive: 2,
      rules: RULE_FIXTURE.map(makeRuleOut),
      annual_vol: 0.55,
      raw_weight: 0.11,
      target_weight: "0.000000000000000000",
      current_weight: "0.000000000000000000",
      regime: {
        trend: "mixed",
        volatility: "normal",
        sideways: false,
        vol_percentile: 0.5,
        adx: 18,
        text: "Mixed regime",
      },
    })),
    intraday: {
      ran_at: iso(60_000),
      action: "none",
      reason: "Checked prices. No stop is near. Nothing to do.",
      assets: ["BTC-USD", "ETH-USD"].map((symbol) => ({
        symbol,
        last_price: 60000,
        nearest_stop_distance: null,
        drop_bid: 54000,
        drop_bid_distance: 0.1,
      })),
    },
    parameters: [
      { name: "Assets", value: "BTC-USD, ETH-USD" },
      { name: "Volatility target", value: "40%" },
    ],
    ...overrides,
  };
}

export function makeWeeklyReport(
  overrides: Partial<WeeklyReportOut> = {},
): WeeklyReportOut {
  return {
    week_start: "2026-11-09",
    week_end: "2026-11-15",
    message: "Weekly paper report 2026-11-09 to 2026-11-15",
    body_md: "# Weekly paper report — 2026-11-09 to 2026-11-15\n",
    tracking_gap_points: 1.5,
    paper_return: 0.02,
    backtest_return: 0.005,
    mean_uptime: 0.99,
    ...overrides,
  };
}

function series(start: number, drift: number, days = 30) {
  return Array.from({ length: days }, (_, index) => {
    const equity = start + (index / (days - 1)) * drift + Math.sin(index / 3) * 18;
    return {
      day: day((days - 1 - index) * 24 * 3600_000),
      equity_usd: equity.toFixed(2),
      drawdown_pct: -0.008 - index * 0.00004,
    };
  });
}

export function makeSpotPosition(
  overrides: Partial<StrategyPositionOut> = {},
): StrategyPositionOut {
  return {
    symbol: "BTC-USD",
    kind: "spot",
    quantity: "0.0365",
    entry_price: "92400",
    mark_price: "96150",
    value_usd: "3509.48",
    weight: 0.337,
    unrealized_pnl_usd: "136.88",
    stop_price: "84200",
    structure: null,
    execution_target: null,
    expiry: null,
    dte_days: null,
    legs: [],
    credit_per_unit: null,
    mtm_debit_per_unit: null,
    max_risk_pct: null,
    tp_target_pct: null,
    tp_progress_pct: null,
    opened_at: iso(9 * 24 * 3600_000),
    ...overrides,
  };
}

export function makeOptionPosition(
  overrides: Partial<StrategyPositionOut> = {},
): StrategyPositionOut {
  return {
    symbol: "IBIT",
    kind: "option_cycle",
    quantity: "1",
    entry_price: "0.50",
    mark_price: "96.15",
    value_usd: "16",
    weight: 0.002,
    unrealized_pnl_usd: "42.10",
    stop_price: null,
    structure: "put_credit",
    execution_target: "IBIT",
    expiry: day(-4 * 24 * 3600_000),
    dte_days: 4,
    legs: [
      { side: "put", is_short: false, strike: 86.5 },
      { side: "put", is_short: true, strike: 90.2 },
    ],
    credit_per_unit: 0.5,
    mtm_debit_per_unit: 0.16,
    max_risk_pct: 0.05,
    tp_target_pct: 50,
    tp_progress_pct: 0.68,
    opened_at: iso(3 * 24 * 3600_000),
    ...overrides,
  };
}

function incubation() {
  return {
    started_on: day(28 * 24 * 3600_000),
    days_elapsed: 28,
    target_days: 56,
    progress_pct: 50,
    status: "incubating" as const,
  };
}

export function makeSpotStrategy(overrides: Partial<StrategyOut> = {}): StrategyOut {
  return {
    id: "regime_composite",
    title: "Regime Composite Spot",
    description: "Core spot strategy",
    sleeve_type: "spot",
    mode: "paper",
    target_weight: 0.8,
    current_weight: 0.798,
    drift_pct: -0.002,
    equity_usd: "8311.20",
    starting_equity_usd: "8000",
    return_pct: 0.0389,
    drawdown_pct: -0.011,
    worst_drawdown_pct: -0.036,
    risk_limit_pct: -0.35,
    risk_headroom_pct: 0.339,
    closed_trades: 8,
    winning_trades: 6,
    fees_usd: "31.42",
    last_updated: day(0),
    incubation: incubation(),
    gate: {
      regime: "uptrend",
      rules_positive: 8,
      dvol: null,
      dvol_pct: null,
      dvol_gate_passed: null,
      active_structure: "spot",
      allowed_now: true,
      quit_dd_breached: false,
      note: "BTC uptrend 8/9.",
    },
    open_positions: [
      makeSpotPosition(),
      makeSpotPosition({
        symbol: "ETH-USD",
        quantity: "0.542",
        entry_price: "3280",
        mark_price: "3410",
        value_usd: "1848.22",
        weight: 0.178,
        unrealized_pnl_usd: "70.46",
        stop_price: "2990",
      }),
    ],
    recent_closed: [],
    series: series(7900, 410),
    ...overrides,
  };
}

export function makeOptionsStrategy(
  overrides: Partial<StrategyOut> = {},
): StrategyOut {
  return {
    id: "vrp_regime_options",
    title: "VRP Regime Options",
    description: "Defined-risk options strategy",
    sleeve_type: "options",
    mode: "paper",
    target_weight: 0.2,
    current_weight: 0.202,
    drift_pct: 0.002,
    equity_usd: "2101.10",
    starting_equity_usd: "2000",
    return_pct: 0.0506,
    drawdown_pct: -0.008,
    worst_drawdown_pct: -0.031,
    risk_limit_pct: -0.086,
    risk_headroom_pct: 0.078,
    closed_trades: 4,
    winning_trades: 3,
    fees_usd: "18.40",
    last_updated: day(0),
    incubation: incubation(),
    gate: {
      regime: "uptrend",
      rules_positive: 8,
      dvol: 0.542,
      dvol_pct: 0.68,
      dvol_gate_passed: true,
      active_structure: "put_credit",
      allowed_now: true,
      quit_dd_breached: false,
      note: "DVOL percentile above entry gate.",
    },
    open_positions: [makeOptionPosition()],
    recent_closed: [
      {
        symbol: "IBIT",
        opened_at: iso(18 * 24 * 3600_000),
        closed_at: iso(11 * 24 * 3600_000),
        entry_price: "0.62",
        exit_price: "0.18",
        pnl_usd: "48.20",
        exit_reason: "take_profit",
        structure: "put_credit",
        dvol_entry: 0.578,
      },
      {
        symbol: "IBIT",
        opened_at: iso(29 * 24 * 3600_000),
        closed_at: iso(22 * 24 * 3600_000),
        entry_price: "0.88",
        exit_price: "0.22",
        pnl_usd: "-37.30",
        exit_reason: "early_assign",
        structure: "iron_condor",
        dvol_entry: 0.51,
      },
    ],
    series: series(1980, 120),
    ...overrides,
  };
}

export function makeStrategiesOut(overrides: Partial<StrategiesOut> = {}): StrategiesOut {
  const spot = makeSpotStrategy();
  const options = makeOptionsStrategy();
  const portfolioSeries = spot.series.map((point, index) => ({
    day: point.day,
    combined_equity_usd: (Number(point.equity_usd) + Number(options.series[index].equity_usd)).toFixed(2),
    spot_equity_usd: point.equity_usd,
    options_equity_usd: options.series[index].equity_usd,
    drawdown_pct: -0.014,
    btc_benchmark_usd: "9900",
    btc_eth_benchmark_usd: "9950",
    cone_p10_usd: "9600",
    cone_p50_usd: "10000",
    cone_p90_usd: "10400",
  }));
  return {
    portfolio: {
      mode: "paper",
      combined_equity_usd: "10412.30",
      starting_equity_usd: "10000",
      return_pct: 0.0412,
      drawdown_pct: -0.014,
      halt_limit_pct: -0.35,
      target_weights: { regime_composite: 0.8, vrp_regime_options: 0.2 },
      actual_weights: { regime_composite: 0.798, vrp_regime_options: 0.202 },
      max_drift_pct: 0.002,
      rebalance_cadence: "monthly",
      days_until_rebalance: 12,
      next_rebalance_date: day(-12 * 24 * 3600_000),
      active_correlation_ref: 0.19,
      cone_dd95_ref: -0.206,
      in_incubation_cone: true,
      incubation: incubation(),
      series: portfolioSeries,
      cone: [
        { day: 0, p10_pct: -0.12, p50_pct: 0, p90_pct: 0.04 },
        { day: 56, p10_pct: -0.08, p50_pct: 0.06, p90_pct: 0.15 },
      ],
    },
    strategies: [spot, options],
    ...overrides,
  };
}

export function makeSubsidy(overrides: Partial<SubsidyOut> = {}): SubsidyOut {
  return {
    mode: "paper",
    status: "active",
    reason: "Volume booster active inside ADX and daily-cap gates.",
    trailing_30d_volume_usd: "5200",
    today_booster_volume_usd: "180",
    booster_trades_30d: 34,
    booster_volume_30d_usd: "5200",
    booster_fees_30d_usd: "4.16",
    tier: "Tier 1 → 2",
    maker_bps: 8,
    taker_bps: 10,
    target_volume_usd: "10000",
    remaining_to_target_usd: "4800",
    progress_pct: 0.52,
    daily_cap_usd: "350",
    adx: 18.4,
    adx_max: 25,
    open_orders_usd: "140",
    booster_net_pnl_30d_usd: "6.04",
    expiring_5d_volume_usd: "2500",
    projected_30d_volume_usd: "7900",
    gates: [
      { name: "ADX", passed: true, detail: "18.4 < 25" },
      { name: "Daily Cap", passed: true, detail: "$180 / $350" },
    ],
    recent_fills: [
      {
        time: iso(90 * 60_000),
        side: "buy",
        price: "96100",
        quantity: "0.001",
        notional_usd: "96.10",
        fee_usd: "0.08",
        pnl_usd: "0.11",
      },
      {
        time: iso(3 * 3600_000),
        side: "sell",
        price: "96180",
        quantity: "0.001",
        notional_usd: "96.18",
        fee_usd: "0.08",
        pnl_usd: "0.19",
      },
    ],
    ...overrides,
  };
}
