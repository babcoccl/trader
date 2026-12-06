/// <reference types="vite/client" />

import type { RulesOut, StatusOut, StrategiesOut, YieldJson } from "../api/client";

function iso(msAgo = 0): string {
  return new Date(Date.now() - msAgo).toISOString();
}

function day(msAgo: number): string {
  return iso(msAgo).slice(0, 10);
}

function makeSeries(start: number, drift: number, days = 30) {
  const equities = Array.from({ length: days }, (_, i) => {
    const wave = Math.sin(i / 3.2) * 90 + Math.cos(i / 5.1) * 45;
    return start + (i / (days - 1)) * drift + wave;
  });
  let peak = equities[0];
  return equities.map((equity, i) => {
    peak = Math.max(peak, equity);
    return {
      day: day((days - 1 - i) * 24 * 3600_000),
      equity_usd: equity.toFixed(2),
      drawdown_pct: equity / peak - 1,
    };
  });
}

function ruleSet(positiveCount: number) {
  const names = [
    ["sma50", "Price above its 50-day average"],
    ["sma100", "Price above its 100-day average"],
    ["sma200", "Price above its 200-day average"],
    ["momentum30", "Price above its level 30 days ago"],
    ["momentum90", "Price above its level 90 days ago"],
    ["momentum180", "Price above its level 180 days ago"],
    ["breakout20", "20-day breakout"],
    ["breakout55", "55-day breakout"],
    ["breakout100", "100-day breakout"],
  ] as const;
  return names.map(([name, label], i) => {
    const positive = i < positiveCount;
    return {
      name,
      label,
      positive,
      level: 88000 + i * 900,
      distance: (positive ? 1 : -1) * (0.015 + i * 0.004),
    };
  });
}

const demoStatus: StatusOut = {
  mode: "paper",
  halted: false,
  halt_reason: null,
  equity_usd: "10412.30",
  invested_fraction: 0.64,
  drawdown: 0.014,
  halt_at: 0.35,
  pending_plans: 1,
  last_check_at: iso(38_000),
  last_check_reason: "BTC $96,150 · ETH $3,410. Stops clear; no action.",
  next_daily_decision_at: new Date(Date.now() + 11.8 * 3600_000).toISOString(),
  last_trade_at: iso(4 * 3600_000),
  services: [
    { name: "collector", status: "ok", last_heartbeat_at: iso(38_000) },
    { name: "engine", status: "ok", last_heartbeat_at: iso(41_000) },
    { name: "executor", status: "ok", last_heartbeat_at: iso(44_000) },
  ],
};

function makeStrategies(): StrategiesOut {
  const spotSeries = makeSeries(7900, 340);
  const optionsSeries = makeSeries(2100, 72);
  const portfolioSeries = spotSeries.map((p, i) => {
    const opt = optionsSeries[i];
    const combined = Number(p.equity_usd) + Number(opt.equity_usd);
    return {
      day: p.day,
      combined_equity_usd: combined.toFixed(2),
      spot_equity_usd: p.equity_usd,
      options_equity_usd: opt.equity_usd,
      drawdown_pct: -Math.max(0, (10580 - combined) / 10580),
      btc_benchmark_usd: (9600 + i * 24).toFixed(2),
      btc_eth_benchmark_usd: (9850 + i * 19).toFixed(2),
      cone_p10_usd: (9600 + i * 8).toFixed(2),
      cone_p50_usd: (10000 + i * 18).toFixed(2),
      cone_p90_usd: (10400 + i * 30).toFixed(2),
    };
  });
  return {
    portfolio: {
      mode: "paper",
      combined_equity_usd: "10412.30",
      starting_equity_usd: "10000.00",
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
      incubation: {
        started_on: day(28 * 24 * 3600_000),
        days_elapsed: 28,
        target_days: 56,
        progress_pct: 50,
        status: "incubating",
      },
      series: portfolioSeries,
      cone: Array.from({ length: 57 }, (_, d) => ({
        day: d,
        p10_pct: -0.12 + d * 0.0006,
        p50_pct: d * 0.0011,
        p90_pct: 0.04 + d * 0.002,
      })),
    },
    strategies: [
      {
        id: "regime_composite",
        title: "Regime Composite Spot",
        description: "Cross-sectional BTC/ETH momentum with volatility sizing and monthly 80/20 rebalancing.",
        sleeve_type: "spot",
        mode: "paper",
        target_weight: 0.8,
        current_weight: 0.798,
        drift_pct: -0.002,
        equity_usd: "8311.20",
        starting_equity_usd: "8000.00",
        return_pct: 0.0389,
        drawdown_pct: -0.011,
        worst_drawdown_pct: -0.036,
        risk_limit_pct: -0.35,
        risk_headroom_pct: 0.339,
        closed_trades: 8,
        winning_trades: 6,
        fees_usd: "31.42",
        last_updated: day(0),
        incubation: {
          started_on: day(28 * 24 * 3600_000),
          days_elapsed: 28,
          target_days: 56,
          progress_pct: 50,
          status: "incubating",
        },
        gate: {
          regime: "uptrend",
          rules_positive: 8,
          dvol: null,
          dvol_pct: null,
          dvol_gate_passed: null,
          active_structure: "spot",
          allowed_now: true,
          quit_dd_breached: false,
          note: "BTC uptrend 8/9; target 42%.",
        },
        open_positions: [
          {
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
          },
          {
            symbol: "ETH-USD",
            kind: "spot",
            quantity: "0.542",
            entry_price: "3280",
            mark_price: "3410",
            value_usd: "1848.22",
            weight: 0.178,
            unrealized_pnl_usd: "70.46",
            stop_price: "2990",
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
            opened_at: iso(7 * 24 * 3600_000),
          },
        ],
        recent_closed: [],
        series: spotSeries,
      },
      {
        id: "vrp_regime_options",
        title: "VRP Regime Options",
        description: "Defined-risk IBIT put credits and iron condors gated by regime, DVOL rank, and Davey quit-point drawdown.",
        sleeve_type: "options",
        mode: "paper",
        target_weight: 0.2,
        current_weight: 0.202,
        drift_pct: 0.002,
        equity_usd: "2101.10",
        starting_equity_usd: "2000.00",
        return_pct: 0.0506,
        drawdown_pct: -0.008,
        worst_drawdown_pct: -0.031,
        risk_limit_pct: -0.086,
        risk_headroom_pct: 0.078,
        closed_trades: 5,
        winning_trades: 4,
        fees_usd: "8.14",
        last_updated: day(0),
        incubation: {
          started_on: day(28 * 24 * 3600_000),
          days_elapsed: 28,
          target_days: 56,
          progress_pct: 50,
          status: "incubating",
        },
        gate: {
          regime: "uptrend",
          rules_positive: 8,
          dvol: 0.542,
          dvol_pct: 0.68,
          dvol_gate_passed: true,
          active_structure: "put_credit",
          allowed_now: true,
          quit_dd_breached: false,
          note: "DVOL percentile above 45; put credit allowed.",
        },
        open_positions: [
          {
            symbol: "IBIT",
            kind: "option_cycle",
            quantity: "1",
            entry_price: "0.50",
            mark_price: "96.15",
            value_usd: "16.00",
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
          },
        ],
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
            pnl_usd: "61.50",
            exit_reason: "expiry",
            structure: "iron_condor",
            dvol_entry: 0.613,
          },
        ],
        series: optionsSeries,
      },
    ],
  };
}

function makeRules(): RulesOut {
  const asset = (symbol: string, positive: number, close: number) => ({
    symbol,
    decided_at: iso(12 * 3600_000),
    action: "none",
    reason: `${symbol} uptrend (${positive}/9). Inside rebalance band; hold.`,
    last_close: close,
    rules_positive: positive,
    rules: ruleSet(positive),
    annual_vol: 0.52,
    raw_weight: 0.42,
    target_weight: "0.42",
    current_weight: symbol === "BTC-USD" ? "0.337" : "0.178",
    regime: {
      trend: "uptrend",
      volatility: "normal",
      sideways: false,
      vol_percentile: 47,
      adx: 24.6,
      text: `${positive} of 9 trend rules positive`,
    },
  });
  return {
    next_daily_decision_at: new Date(Date.now() + 11.8 * 3600_000).toISOString(),
    latest_daily: {
      ran_at: iso(12 * 3600_000),
      action: "none",
      reason: "Inside rebalance bands; no approval required.",
    },
    assets: [asset("BTC-USD", 8, 96150), asset("ETH-USD", 7, 3410)],
    intraday: {
      ran_at: iso(4 * 60_000),
      action: "none",
      reason: "Stops clear; no action.",
      assets: [
        { symbol: "BTC-USD", last_price: 96150, nearest_stop_distance: 0.124, drop_bid: 91000, drop_bid_distance: 0.054 },
        { symbol: "ETH-USD", last_price: 3410, nearest_stop_distance: 0.123, drop_bid: 3200, drop_bid_distance: 0.062 },
      ],
    },
    parameters: [
      { name: "Assets", value: "BTC-USD, ETH-USD" },
      { name: "80/20 target", value: "80% spot / 20% options" },
    ],
  };
}

const yieldPortfolioNames: Record<string, string> = {
  mode_a_5k: "Mode A Yield",
  mode_b_trend_5k: "Mode B Trend",
  mode_b_trend_and_tvl_5k: "Mode B Trend+TVL",
  usdc_only_5k: "USDC Only",
  spot_hodl_5k: "Spot HODL",
};

function yieldScorecardRow(
  portfolio: string,
  value: number,
  today: number,
  extraVsHodl: number | null,
  maxDd: number,
  moves: number,
  fees: number,
): YieldJson {
  return {
    portfolio,
    label: yieldPortfolioNames[portfolio],
    started: day(13 * 24 * 3600_000),
    value_usd: value.toFixed(2),
    today_usd: today.toFixed(2),
    total_pnl_usd: (value - 5000).toFixed(2),
    total_return_pct: (value - 5000) / 5000,
    extra_vs_hodl_usd: extraVsHodl === null ? null : extraVsHodl.toFixed(2),
    max_drawdown_pct: maxDd,
    moves,
    fees_usd: fees.toFixed(2),
  };
}

export const demoYieldNav: YieldJson[] = Array.from({ length: 14 }, (_, i) => {
  const t = i / 13;
  const wave = Math.sin(i / 2.4) * 11;
  const modeA = 5000 + 124.8 * t + wave;
  const modeB = 5000 + 98.4 * t + wave * 0.72;
  const modeBTvl = 5000 + 91.2 * t + wave * 0.62;
  const hodl = 5000 + 83.6 * t + wave * 0.86;
  const usdc = 5000 + 16.4 * t;
  return {
    day: day((13 - i) * 24 * 3600_000),
    mode_a_5k: Number(modeA.toFixed(2)),
    mode_b_trend_5k: Number(modeB.toFixed(2)),
    mode_b_trend_and_tvl_5k: Number(modeBTvl.toFixed(2)),
    usdc_only_5k: Number(usdc.toFixed(2)),
    spot_hodl_5k: Number(hodl.toFixed(2)),
    yield_alpha_usd: {
      mode_a_5k: Number((modeA - hodl).toFixed(2)),
      mode_b_trend_5k: Number((modeB - hodl).toFixed(2)),
      mode_b_trend_and_tvl_5k: Number((modeBTvl - hodl).toFixed(2)),
      usdc_only_5k: Number((usdc - hodl).toFixed(2)),
    },
  };
});

export const demoYieldSummary: YieldJson = {
  configured: true,
  reachable: true,
  error: null,
  health: {
    status: "degraded",
    last_snapshot_at: iso(31 * 60_000),
    sources_ok: 6,
    sources_total: 6,
    stale: false,
  },
  scan: {
    generated_at: iso(35 * 60_000),
    rankings: [
      { sleeve: "ETH Core", venue: "Pendle", protocol: "Pendle", chain: "Ethereum", pool: "PT-weETH-27JUN", score_apy: 0.084, live_apy: 0.079, tvl_usd: 182_000_000, gas_usd: 3.2, oracle: "live" },
      { sleeve: "ETH Core", venue: "Aave v3", protocol: "Aave", chain: "Ethereum", pool: "wstETH", score_apy: 0.041, live_apy: 0.039, tvl_usd: 6_400_000_000, gas_usd: 2.1, oracle: "live" },
      { sleeve: "SOL Core", venue: "Kamino", protocol: "Kamino", chain: "Solana", pool: "JitoSOL", score_apy: 0.072, live_apy: 0.071, tvl_usd: 410_000_000, gas_usd: 0.02, oracle: "live" },
      { sleeve: "Stable Carry", venue: "Ethena", protocol: "Ethena", chain: "Ethereum", pool: "sUSDe", score_apy: 0.068, live_apy: 0.066, tvl_usd: 3_100_000_000, gas_usd: 2.8, oracle: "live" },
      { sleeve: "Stable Carry", venue: "Sky", protocol: "Sky", chain: "Ethereum", pool: "sUSDS", score_apy: 0.052, live_apy: 0.051, tvl_usd: 1_800_000_000, gas_usd: 2.4, oracle: "live" },
    ],
  },
  briefing: {
    date: day(0),
    fresh: true,
    alerts: ["SOL is within 2% of its 50-day average crash-brake trigger (+1.4% above SMA50)."],
    scorecard: [
      yieldScorecardRow("mode_a_5k", 5124.8, 8.24, 41.2, -0.012, 9, 4.21),
      yieldScorecardRow("mode_b_trend_5k", 5098.4, 5.11, 14.8, -0.017, 7, 3.74),
      yieldScorecardRow("mode_b_trend_and_tvl_5k", 5091.2, 4.66, 7.6, -0.015, 8, 3.91),
      yieldScorecardRow("usdc_only_5k", 5016.4, 1.12, -67.2, 0, 2, 0.38),
      yieldScorecardRow("spot_hodl_5k", 5083.6, 4.92, null, -0.024, 0, 0),
    ],
    readiness: {
      days_completed: 11,
      days_required: 14,
      passed: false,
      stale_freezes: 0,
      duplicate_checks: 0,
    },
    coin_growth: {
      mode_a_5k: { eth_pct: 0.0024, sol_pct: 0.0041, venue_count: 5 },
    },
    friction: {
      mode_a_annualized_pct: 0.0021,
    },
    crash_brake: {
      eth: { spot: 3410, sma50: 3260, pct_from_sma: 0.046, days_below_sma: 0, status: "clear" },
      sol: { spot: 212.4, sma50: 209.5, pct_from_sma: 0.014, days_below_sma: 0, status: "near" },
    },
    defi_tvl: {
      current_usd: 118_400_000_000,
      peak_60d_usd: 134_200_000_000,
      vs_peak_pct: -0.118,
      trigger_pct: -0.25,
    },
    scan_blocks: {
      oracle_not_live: 0,
      tvl_below_floor: 1,
      pt_expiry_too_close: 0,
      bad_debt_quarantine: 0,
    },
    holdings: [
      { portfolio: "mode_a_5k", sleeve: "ETH Core", venue: "Pendle", protocol: "Pendle", chain: "Ethereum", asset: "PT-weETH", value_usd: "1240.20", live_apy: 0.079, days_held: 11 },
      { portfolio: "mode_a_5k", sleeve: "SOL Core", venue: "Kamino", protocol: "Kamino", chain: "Solana", asset: "JitoSOL", value_usd: "986.40", live_apy: 0.071, days_held: 11 },
      { portfolio: "mode_a_5k", sleeve: "Stable Carry", venue: "Ethena", protocol: "Ethena", chain: "Ethereum", asset: "sUSDe", value_usd: "1112.70", live_apy: 0.066, days_held: 9 },
      { portfolio: "mode_b_trend_5k", sleeve: "ETH Core", venue: "Aave v3", protocol: "Aave", chain: "Ethereum", asset: "wstETH", value_usd: "1420.80", live_apy: 0.039, days_held: 11 },
      { portfolio: "mode_b_trend_5k", sleeve: "Stable Carry", venue: "Sky", protocol: "Sky", chain: "Ethereum", asset: "sUSDS", value_usd: "1008.20", live_apy: 0.051, days_held: 7 },
      { portfolio: "mode_b_trend_and_tvl_5k", sleeve: "ETH Core", venue: "Pendle", protocol: "Pendle", chain: "Ethereum", asset: "PT-eETH", value_usd: "1322.10", live_apy: 0.074, days_held: 10 },
      { portfolio: "mode_b_trend_and_tvl_5k", sleeve: "SOL Core", venue: "Kamino", protocol: "Kamino", chain: "Solana", asset: "JitoSOL", value_usd: "903.30", live_apy: 0.071, days_held: 10 },
      { portfolio: "usdc_only_5k", sleeve: "Stable Carry", venue: "Sky", protocol: "Sky", chain: "Ethereum", asset: "sUSDS", value_usd: "5016.40", live_apy: 0.051, days_held: 13 },
    ],
    scan_top: [
      { sleeve: "ETH Core", venue: "Pendle", protocol: "Pendle", chain: "Ethereum", pool: "PT-weETH-27JUN", score_apy: 0.084, live_apy: 0.079, tvl_usd: 182_000_000, gas_usd: 3.2, oracle: "live" },
      { sleeve: "SOL Core", venue: "Kamino", protocol: "Kamino", chain: "Solana", pool: "JitoSOL", score_apy: 0.072, live_apy: 0.071, tvl_usd: 410_000_000, gas_usd: 0.02, oracle: "live" },
      { sleeve: "Stable Carry", venue: "Ethena", protocol: "Ethena", chain: "Ethereum", pool: "sUSDe", score_apy: 0.068, live_apy: 0.066, tvl_usd: 3_100_000_000, gas_usd: 2.8, oracle: "live" },
    ],
    scaling: [
      { size: "$1k", annualized_friction_pct: 0.0118, l1_pendle_active: false, note: "Ethereum gas dominates; L2 preferred" },
      { size: "$5k", annualized_friction_pct: 0.0021, l1_pendle_active: true, note: "Inside 0.50%/yr gate" },
      { size: "$10k", annualized_friction_pct: 0.0011, l1_pendle_active: true, note: "Deeper Pendle clips available" },
    ],
  },
};

export const demoYieldTrades: YieldJson[] = [
  { time: iso(2 * 3600_000), portfolio: "mode_a_5k", action: "ROTATE", venue: "Pendle", asset: "PT-weETH", amount: "0.361", cost_usd: "1240.20", reason: "Score APY advantage exceeded rotation threshold" },
  { time: iso(7 * 3600_000), portfolio: "mode_b_trend_5k", action: "ENTER", venue: "Sky", asset: "sUSDS", amount: "1008.20", cost_usd: "1008.20", reason: "Trend gate reopened" },
  { time: iso(28 * 3600_000), portfolio: "mode_b_trend_and_tvl_5k", action: "ENTER", venue: "Kamino", asset: "JitoSOL", amount: "4.22", cost_usd: "903.30", reason: "TVL confirmation active" },
  { time: iso(52 * 3600_000), portfolio: "mode_a_5k", action: "RISK_ON", venue: "Ethena", asset: "sUSDe", amount: "1112.70", cost_usd: "1112.70", reason: "Crash brake cleared" },
  { time: iso(76 * 3600_000), portfolio: "mode_b_trend_5k", action: "RISK_OFF", venue: "Aave v3", asset: "wstETH", amount: "0.118", cost_usd: "402.10", reason: "SOL trend check failed" },
  { time: iso(100 * 3600_000), portfolio: "usdc_only_5k", action: "ENTER", venue: "Sky", asset: "sUSDS", amount: "5016.40", cost_usd: "5016.40", reason: "Initial stable carry allocation" },
];

export const demoYieldBriefings: YieldJson[] = [
  { date: day(0), title: "DeFi paper trial daily briefing" },
  { date: day(24 * 3600_000), title: "DeFi paper trial daily briefing" },
  { date: day(2 * 24 * 3600_000), title: "DeFi paper trial daily briefing" },
];

export const demoYieldBriefingDoc: YieldJson = {
  date: day(0),
  markdown: `# DeFi Paper Trial Briefing — ${day(0)}\n\n## Portfolio concert\nMode A leads the trial at $5,124.80, $41.20 ahead of Spot HODL.\n\n## Safety gates\nSOL remains within 2% of SMA50. One scan candidate is blocked by the TVL floor.\n\n## Operations\nNo stale freezes. No duplicate ledger checks. Phase 2D readiness is day 11 of 14.`,
};

function fixtureData(): Record<string, unknown> {
  const strategies = makeStrategies();
  const spot = strategies.strategies[0].open_positions;
  return {
    "/api/status": demoStatus,
    "/api/yield/summary": demoYieldSummary,
    "/api/yield/nav": demoYieldNav,
    "/api/yield/trades": demoYieldTrades,
    "/api/yield/briefings": demoYieldBriefings,
    "/api/strategies": strategies,
    "/api/rules": makeRules(),
    "/api/decisions": [
      {
        id: 91,
        cycle: "intraday",
        ran_at: iso(4 * 60_000),
        symbol: null,
        target_weight: null,
        current_weight: null,
        action: "none",
        reason: "BTC $96,150 · ETH $3,410. Stops clear; no action.",
        details: {},
      },
      {
        id: 88,
        cycle: "daily",
        ran_at: iso(12 * 3600_000),
        symbol: "BTC-USD",
        target_weight: "0.42",
        current_weight: "0.337",
        action: "plan_proposed",
        reason: "BTC-USD uptrend (8/9). Small monthly rebalance buy proposed.",
        details: {},
      },
      {
        id: 87,
        cycle: "daily",
        ran_at: iso(12 * 3600_000),
        symbol: "ETH-USD",
        target_weight: "0.22",
        current_weight: "0.178",
        action: "none",
        reason: "ETH-USD uptrend (7/9). Inside 20% rebalance band; hold.",
        details: {},
      },
    ],
    "/api/plans": [
      {
        id: 42,
        sleeve: "trend",
        symbol: "BTC-USD",
        side: "buy",
        status: "pending",
        reference_price: "96150",
        target_weight: "0.42",
        size_fraction: "1.0",
        entry_orders: [
          { side: "buy", type: "limit", price: "95880", stop_price: null, quantity: "0.006", market_after_seconds: 90 },
        ],
        stop_price: "87200",
        worst_case_loss: "52.40",
        est_fees: "1.15",
        rationale: "BTC remains in uptrend (8/9); small rebalance buy inside monthly band.",
        expires_at: new Date(Date.now() + 4 * 3600_000).toISOString(),
        decided_at: null,
        decision_id: 91,
        created_at: iso(50 * 60_000),
      },
    ],
    "/api/positions": spot.map((p) => ({
      asset: p.symbol.replace("-USD", ""),
      symbol: p.symbol,
      quantity: p.quantity,
      price: p.mark_price,
      value_usd: p.value_usd,
      share: p.weight,
      avg_cost: p.entry_price,
      unrealised_gain_usd: p.unrealized_pnl_usd,
      stop_price: p.stop_price,
      plan_id: 42,
      resting_orders: [],
    })),
    "/api/orders/open": [
      {
        id: 77,
        client_order_id: "42-1",
        symbol: "BTC-USD",
        side: "buy",
        type: "limit",
        price: "95880",
        stop_price: null,
        quantity: "0.006",
        status: "open",
        plan_id: 42,
        created_at: iso(48 * 60_000),
      },
    ],
    "/api/funding": {
      rates: [
        {
          symbol: "BTC-USD",
          venue: "coinbase_perp",
          time: iso(42 * 60_000),
          rate: "0.0001",
          interval_hours: 8,
          annual_rate: "0.1095",
        },
      ],
      t_bill_rate: 0.041,
    },
    "/api/activity": [
      { time: iso(4 * 60_000), kind: "decision", ref_id: 91, text: "BTC $96,150 · ETH $3,410. Stops clear; no action.", details: {} },
      { time: iso(12 * 3600_000), kind: "decision", ref_id: 88, text: "BTC-USD uptrend (8/9). Inside 20% rebalance band; hold 42%.", details: {} },
      { time: iso(26 * 3600_000), kind: "fill", ref_id: 77, text: "IBIT put_credit marked at $0.16 debit; 68% to 50% TP.", details: {} },
    ],
    "/api/reports/equity": makeSeries(9800, 612).map((p, i) => ({
      time: `${p.day}T00:05:00Z`,
      account: p.equity_usd,
      cash: (4100 - i * 8).toFixed(2),
      btc: (9600 + i * 24).toFixed(2),
      btc_eth: (9850 + i * 19).toFixed(2),
    })),
    "/api/reports/summary": {
      from_at: day(30 * 24 * 3600_000),
      to_at: day(0),
      return_pct: 0.0412,
      worst_drop_pct: 0.036,
      fees_usd: "39.56",
      vetoes: { plans: 2, shadow_fills: 3, result_usd: "74.20" },
      paper_vs_backtest_gap_pp: 0.4,
    },
    "/api/reports/weekly": [],
    "/api/digests": [],
    "/api/subsidy": {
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
        { name: "Net PnL", passed: true, detail: "+$6.04" },
      ],
      recent_fills: [
        { time: iso(90 * 60_000), side: "buy", price: "96100", quantity: "0.001", notional_usd: "96.10", fee_usd: "0.08", pnl_usd: "0.11" },
        { time: iso(3 * 3600_000), side: "sell", price: "96180", quantity: "0.001", notional_usd: "96.18", fee_usd: "0.08", pnl_usd: "0.19" },
      ],
    },
    "/api/settings": [],
    "/api/backtests/presets": { presets: {} },
    "/api/backtest/factors/presets": { factors: [], presets: {} },
  };
}

let cache: Record<string, unknown> | null = null;

export function demoFixtureActive(): boolean {
  return Boolean(
    import.meta.env.DEV &&
      typeof window !== "undefined" &&
      window.location.search.includes("fixture=demo"),
  );
}

export function demoFixtureResponse<T>(path: string): T | undefined {
  if (!demoFixtureActive()) return undefined;
  cache ??= fixtureData();
  const [clean, queryString] = path.split("?");
  if (clean === "/api/decisions" && Array.isArray(cache[clean])) {
    const cycle = new URLSearchParams(queryString ?? "").get("cycle");
    const rows = cache[clean] as { cycle?: string }[];
    return (cycle ? rows.filter((row) => row.cycle === cycle) : rows) as T;
  }
  if (clean.startsWith("/api/yield/briefings/")) return demoYieldBriefingDoc as T;
  if (clean in cache) return cache[clean] as T;
  const collection = Object.keys(cache)
    .filter((key) => clean.startsWith(`${key}/`))
    .sort((a, b) => b.length - a.length)[0];
  if (!collection) return undefined;
  const rows = cache[collection];
  return (Array.isArray(rows) ? rows[0] : rows) as T;
}
