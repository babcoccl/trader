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
  YieldJson,
  YieldSummaryOut,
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

function makeSpotPosition(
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

function makeSpotStrategy(overrides: Partial<StrategyOut> = {}): StrategyOut {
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

const liveScorecardRow = (
  id: string,
  label: string,
  value: string,
  today: string,
  extraVsHodl: string,
  maxDrawdown: string,
  moves: number,
  fees: string,
): YieldJson => ({
  id,
  label,
  starting: "5000",
  value_usd: value,
  today_change_usd: today,
  total_pnl_usd: (Number(value) - 5000).toFixed(2),
  extra_vs_hodl_usd: extraVsHodl,
  hodl_value_usd: "5083.60",
  max_drawdown_pct: maxDrawdown,
  moves,
  fees_usd: fees,
});

export const liveYieldSummary: YieldSummaryOut = {
  configured: true,
  reachable: true,
  error: null,
  health: {
    status: "ok",
    server_time_utc: "2026-12-26T04:10:00Z",
    data_fresh: true,
    last_scheduled_run: {
      status: "partial",
      started_at_utc: "2026-12-26T04:01:00Z",
      finished_at_utc: "2026-12-26T04:05:12Z",
      source_counts: {
        defillama_pools: 1824,
        defillama_chain_tvl: 4,
        binance_spot: 3,
        pendle: 18,
        vault_risk: 92,
        gas_prices: 4,
      },
      failures: { lifi_quotes: "upstream timeout" },
    },
    ledger: {
      initialized: true,
      start_date: "2026-12-21",
      last_processed_date: "2026-12-25",
      days_completed: 5,
      stale_freeze_count: 0,
    },
    available_reports: { briefing: true, scan: true, backtest: true, nav: true, trades: true },
  },
  scan: {
    as_of: "2026-12-25",
    capital_usd: "5000",
    rankings: {
      ETH: [
        {
          venue_id: "1:pendle:pt-weeth",
          name: "Pendle",
          protocol: "pendle",
          chain_id: "1",
          asset_symbol: "PT-weETH-27JUN",
          kind: "pendle_pt",
          score_apy: "0.084",
          latest_apy: "0.079",
          tvl_usd: "182000000",
          gas_usd: "3.20",
          expiry: "2027-06-27",
          oracle_status: "live",
        },
      ],
      SOL: [
        {
          venue_id: "solana:kamino:jitosol",
          name: "Kamino",
          protocol: "kamino",
          chain_id: "solana",
          asset_symbol: "JitoSOL",
          kind: "lending",
          score_apy: "0.072",
          latest_apy: "0.071",
          tvl_usd: "410000000",
          gas_usd: "0.02",
          oracle_status: "live",
        },
      ],
      USDC_EVM: [
        {
          venue_id: "1:sky:susds",
          name: "Sky",
          protocol: "sky",
          chain_id: "1",
          asset_symbol: "sUSDS",
          kind: "wrapper",
          score_apy: "0.052",
          latest_apy: "0.051",
          tvl_usd: "1800000000",
          gas_usd: "2.40",
          oracle_status: "live",
        },
      ],
      USDC_SOLANA: [
        {
          venue_id: "solana:drift:usdc",
          name: "Drift",
          protocol: "drift",
          chain_id: "solana",
          asset_symbol: "USDC",
          kind: "lending",
          score_apy: "0.048",
          latest_apy: "0.047",
          tvl_usd: "310000000",
          gas_usd: "0.01",
          oracle_status: "degraded",
        },
      ],
    },
    safety_blocks: {
      counts: { oracle_not_live: 1, tvl_below_floor: 2, pt_expiry_too_close: 1, bad_debt_quarantine: 0 },
      venues: { oracle_not_live: ["solana:drift:usdc"] },
    },
    radar: {
      ETH: {
        spot_price: "3412.55",
        sma50: "3260.10",
        pct_from_sma: "0.0467",
        reentry_target: "3325.30",
        days_below_sma: 0,
        days_above_reentry: 9,
        trend_brake_active: false,
        near_trigger: false,
      },
      SOL: {
        spot_price: "212.40",
        sma50: "209.50",
        pct_from_sma: "0.0138",
        reentry_target: "213.69",
        days_below_sma: 0,
        days_above_reentry: 0,
        trend_brake_active: false,
        near_trigger: true,
      },
      defi_tvl: {
        combined_tvl_usd: "96200000000",
        peak_60d_usd: "133000000000",
        drawdown_pct: "0.278",
        macro_stress_active: true,
      },
    },
  },
  briefing: {
    date: "2026-12-26",
    day_n: 5,
    start_date: "2026-12-21",
    data_fresh: true,
    alerts: ["SOL is within 2% of its 50-day average crash-brake trigger"],
    scorecard: [
      liveScorecardRow("mode_a_5k", "Mode A — Always-In Yield ($5,000)", "5124.80", "8.24", "41.20", "-0.012", 9, "4.21"),
      liveScorecardRow("mode_b_trend_5k", "Mode B — Crash Brake trend_only ($5,000)", "5098.40", "5.11", "14.80", "-0.017", 7, "3.74"),
      liveScorecardRow("mode_b_trend_and_tvl_5k", "Mode B — Crash Brake trend_and_tvl ($5,000)", "5091.20", "4.66", "7.60", "-0.015", 8, "3.91"),
      liveScorecardRow("usdc_only_5k", "USDC Yield Only ($5,000)", "5016.40", "1.12", "-67.20", "0", 2, "0.38"),
      liveScorecardRow("spot_hodl_5k", "Just Holding ETH/SOL ($5,000)", "5083.60", "4.92", "0", "-0.024", 0, "0"),
    ],
    scaling: [
      {
        id: "mode_a_1k",
        capital_usd: "1000",
        value_usd: "1008.40",
        cumulative_friction_pct: "0.00042",
        annualized_friction_pct: "0.03066",
        l1_pendle_active: false,
      },
      {
        id: "mode_a_5k",
        capital_usd: "5000",
        value_usd: "5124.80",
        cumulative_friction_pct: "0.00017",
        annualized_friction_pct: "0.01241",
        l1_pendle_active: true,
      },
      {
        id: "mode_a_10k",
        capital_usd: "10000",
        value_usd: "10248.90",
        cumulative_friction_pct: "0.00011",
        annualized_friction_pct: "0.00803",
        l1_pendle_active: true,
      },
    ],
    changes: [],
    radar: {
      ETH: {
        spot_price: "3412.55",
        sma50: "3260.10",
        pct_from_sma: "0.0467",
        reentry_target: "3325.30",
        days_below_sma: 0,
        days_above_reentry: 9,
        trend_brake_active: false,
        near_trigger: false,
      },
      SOL: {
        spot_price: "212.40",
        sma50: "209.50",
        pct_from_sma: "0.0138",
        reentry_target: "213.69",
        days_below_sma: 0,
        days_above_reentry: 0,
        trend_brake_active: false,
        near_trigger: true,
      },
      defi_tvl: {
        combined_tvl_usd: "96200000000",
        peak_60d_usd: "133000000000",
        drawdown_pct: "0.278",
        macro_stress_active: true,
      },
    },
    holdings: {
      mode_a_5k: [
        { sleeve: "ETH", venue: "Pendle", protocol: "pendle", chain_id: "1", value_usd: "1240.20", latest_apy: "0.079", days_held: 4, regime_state: "crypto" },
        { sleeve: "SOL", venue: "Kamino", protocol: "kamino", chain_id: "solana", value_usd: "986.40", latest_apy: "0.071", days_held: 4, regime_state: "crypto" },
      ],
      mode_b_trend_5k: [
        { sleeve: "ETH", venue: "Aave v3", protocol: "aave", chain_id: "1", value_usd: "1420.80", latest_apy: "0.039", days_held: 4, regime_state: "crypto" },
      ],
      usdc_only_5k: [
        { sleeve: "USDC", venue: "Sky", protocol: "sky", chain_id: "1", value_usd: "5016.40", latest_apy: "0.051", days_held: 5, regime_state: "usdc" },
      ],
    },
    coin_growth: {
      mode_a_5k: { ETH: "0.0024", SOL: "0.0041" },
    },
    scan_top: {
      ETH: [
        {
          venue_id: "1:pendle:pt-weeth",
          name: "Pendle",
          protocol: "pendle",
          chain_id: "1",
          asset_symbol: "PT-weETH-27JUN",
          kind: "pendle_pt",
          score_apy: "0.084",
          latest_apy: "0.079",
          tvl_usd: "182000000",
          gas_usd: "3.20",
          oracle_status: "live",
        },
      ],
      SOL: [
        {
          venue_id: "solana:kamino:jitosol",
          name: "Kamino",
          protocol: "kamino",
          chain_id: "solana",
          asset_symbol: "JitoSOL",
          kind: "lending",
          score_apy: "0.072",
          latest_apy: "0.071",
          tvl_usd: "410000000",
          gas_usd: "0.02",
          oracle_status: "live",
        },
      ],
      USDC_EVM: [
        {
          venue_id: "1:sky:susds",
          name: "Sky",
          protocol: "sky",
          chain_id: "1",
          asset_symbol: "sUSDS",
          kind: "wrapper",
          score_apy: "0.052",
          latest_apy: "0.051",
          tvl_usd: "1800000000",
          gas_usd: "2.40",
          oracle_status: "live",
        },
      ],
      USDC_SOLANA: [
        {
          venue_id: "solana:drift:usdc",
          name: "Drift",
          protocol: "drift",
          chain_id: "solana",
          asset_symbol: "USDC",
          kind: "lending",
          score_apy: "0.048",
          latest_apy: "0.047",
          tvl_usd: "310000000",
          gas_usd: "0.01",
          oracle_status: "degraded",
        },
      ],
    },
    scan_blocks: {
      counts: { oracle_not_live: 1, tvl_below_floor: 2, pt_expiry_too_close: 1, bad_debt_quarantine: 0 },
      venues: { oracle_not_live: ["solana:drift:usdc"] },
    },
    live_context: {},
    readiness: {
      days_completed: 5,
      days_required: 14,
      stale_freezes: 0,
      duplicate_nav_dates: 0,
      mode_a_friction_under_0_5pct: null,
      mode_a_coin_growth_positive: true,
      parity_status: "PENDING",
    },
  },
};

export const liveYieldTrades: YieldJson = {
  count: 3,
  rows: [
    {
      portfolio_id: "mode_a_5k",
      step_date: "2026-12-26",
      day: "2026-12-26",
      sleeve: "ETH",
      action: "rotate",
      from_venue: "Aave v3",
      to_venue: "Pendle",
      amount_usd: "1240.20",
      cost_usd: "3.21",
      reason: "Score APY advantage exceeded rotation threshold",
    },
    {
      portfolio_id: "mode_a_5k",
      step_date: "2026-12-25",
      day: "2026-12-25",
      sleeve: "SOL",
      action: "enter",
      from_venue: "",
      to_venue: "Kamino",
      amount_usd: "986.40",
      cost_usd: "0.42",
      reason: "Initial deployment",
    },
    {
      portfolio_id: "mode_b_trend_5k",
      step_date: "2026-12-24",
      day: "2026-12-24",
      sleeve: "ETH",
      action: "risk_off",
      from_venue: "Aave v3",
      to_venue: "",
      amount_usd: "402.10",
      cost_usd: "1.18",
      reason: "Trend brake active",
    },
  ],
};
