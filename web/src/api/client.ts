// Typed client for the dashboard API (docs/API.md).
// Money and quantities are JSON strings (NUMERIC(38,18) on the wire);
// timestamps are ISO 8601 UTC strings.

import { demoFixtureActive, demoFixtureResponse } from "../lib/demoFixtures";

export interface ServiceStatus {
  name: string;
  status: string;
  last_heartbeat_at: string | null;
}

export interface StatusOut {
  mode: "paper" | "live";
  halted: boolean;
  halt_reason: string | null;
  equity_usd: string;
  invested_fraction: number;
  drawdown: number;
  halt_at: number;
  pending_plans: number;
  last_check_at: string | null;
  last_check_reason: string | null;
  next_daily_decision_at: string | null;
  last_trade_at: string | null;
  services: ServiceStatus[];
}

export interface DecisionOut {
  id: number;
  cycle: "daily" | "intraday";
  ran_at: string;
  symbol: string | null;
  target_weight: string | null;
  current_weight: string | null;
  action: "none" | "plan_proposed" | "blocked" | "error";
  reason: string;
  details: Record<string, unknown>;
}

export interface OrderOut {
  id: number;
  client_order_id: string;
  side: "buy" | "sell";
  type: "limit" | "market" | "stop";
  price: string | null;
  stop_price: string | null;
  quantity: string;
  status: string;
  created_at: string;
}

export interface PlanOrderSpec {
  side: "buy" | "sell";
  type: "limit" | "market" | "stop";
  price: string | null;
  stop_price: string | null;
  quantity: string;
  market_after_seconds?: number;
  maker_or_cancel?: boolean;
  reprice_seconds?: number;
}

export interface PlanOut {
  id: number;
  sleeve: "trend" | "dip_bid";
  symbol: string;
  side: "buy" | "sell";
  status: "pending" | "approved" | "denied" | "expired" | "voided" | "completed";
  reference_price: string;
  target_weight: string;
  size_fraction: string;
  entry_orders: PlanOrderSpec[];
  stop_price: string | null;
  worst_case_loss: string;
  est_fees: string;
  rationale: string;
  expires_at: string;
  decided_at: string | null;
  decision_id: number | null;
  created_at: string;
}

export interface OpenOrderOut extends OrderOut {
  symbol: string;
  plan_id: number | null;
}

export interface PositionOut {
  asset: string;
  symbol: string;
  quantity: string;
  price: string;
  value_usd: string;
  share: number;
  avg_cost: string | null;
  unrealised_gain_usd: string | null;
  stop_price: string | null;
  plan_id: number | null;
  resting_orders: OrderOut[];
}

export interface ActivityItem {
  time: string;
  kind: string;
  ref_id: number;
  text: string;
  details: Record<string, unknown>;
}

export interface FundingRateOut {
  symbol: string;
  venue: string;
  time: string;
  rate: string;
  interval_hours: number;
  annual_rate: string;
}

export interface FundingOut {
  rates: FundingRateOut[];
  t_bill_rate: number;
}

export interface EquityPoint {
  time: string;
  account: string;
  cash: string | null;
  btc: string | null;
  btc_eth: string | null;
}

export interface SummaryOut {
  from_at: string | null;
  to_at: string | null;
  return_pct: number | null;
  worst_drop_pct: number | null;
  fees_usd: string;
  vetoes: { plans: number; shadow_fills: number; result_usd: string | null };
  paper_vs_backtest_gap_pp: number | null;
}

export interface WeeklyReportOut {
  week_start: string;
  week_end: string;
  message: string;
  body_md: string;
  tracking_gap_points: number | null;
  paper_return: number | null;
  backtest_return: number | null;
  mean_uptime: number | null;
}

export interface DigestOut {
  id: number;
  day: string;
  body_md: string;
  stats: Record<string, unknown>;
}

export interface DailyRunOut {
  ran_at: string;
  action: string;
  reason: string;
}

export interface RuleOut {
  name: string;
  label: string;
  positive: boolean | null;
  level: number | null;
  distance: number | null;
}

export interface RegimeOut {
  trend: string;
  volatility: string | null;
  sideways: boolean | null;
  vol_percentile: number | null;
  adx: number | null;
  text: string;
}

export interface AssetRulesOut {
  symbol: string;
  decided_at: string | null;
  action: string | null;
  reason: string | null;
  last_close: number | null;
  rules_positive: number | null;
  rules: RuleOut[];
  annual_vol: number | null;
  raw_weight: number | null;
  target_weight: string | null;
  current_weight: string | null;
  regime: RegimeOut | null;
}

export interface IntradayAssetOut {
  symbol: string;
  last_price: number | null;
  nearest_stop_distance: number | null;
  drop_bid: number | null;
  drop_bid_distance: number | null;
}

export interface IntradayRulesOut {
  ran_at: string;
  action: string;
  reason: string;
  assets: IntradayAssetOut[];
}

export interface ParameterOut {
  name: string;
  value: string;
}

export interface RulesOut {
  next_daily_decision_at: string;
  latest_daily: DailyRunOut | null;
  assets: AssetRulesOut[];
  intraday: IntradayRulesOut | null;
  parameters: ParameterOut[];
}

export interface OptionLegOut {
  side: "put" | "call";
  is_short: boolean;
  strike: number;
}

export interface StrategyPositionOut {
  symbol: string;
  kind: "spot" | "option_cycle";
  quantity: string | null;
  entry_price: string | null;
  mark_price: string | null;
  value_usd: string | null;
  weight: number | null;
  unrealized_pnl_usd: string | null;
  stop_price: string | null;
  structure: string | null;
  execution_target: string | null;
  expiry: string | null;
  dte_days: number | null;
  legs: OptionLegOut[];
  credit_per_unit: number | null;
  mtm_debit_per_unit: number | null;
  max_risk_pct: number | null;
  tp_target_pct: number | null;
  tp_progress_pct: number | null;
  opened_at: string | null;
}

export interface StrategyClosedTradeOut {
  symbol: string;
  opened_at: string;
  closed_at: string;
  entry_price: string;
  exit_price: string | null;
  pnl_usd: string | null;
  exit_reason: string | null;
  structure: string | null;
  dvol_entry: number | null;
}

export interface StrategySeriesPointOut {
  day: string;
  equity_usd: string;
  drawdown_pct: number;
}

export interface StrategyIncubationOut {
  started_on: string | null;
  days_elapsed: number;
  target_days: number;
  progress_pct: number;
  status: "not_started" | "incubating" | "ready";
}

export interface StrategyGateStateOut {
  regime: string | null;
  rules_positive: number | null;
  dvol: number | null;
  dvol_pct: number | null;
  dvol_gate_passed: boolean | null;
  active_structure: string;
  allowed_now: boolean;
  quit_dd_breached: boolean;
  note: string | null;
}

export interface StrategyOut {
  id: string;
  title: string;
  description: string;
  sleeve_type: "spot" | "options";
  mode: "paper" | "live";
  target_weight: number;
  current_weight: number | null;
  drift_pct: number | null;
  equity_usd: string | null;
  starting_equity_usd: string;
  return_pct: number | null;
  drawdown_pct: number | null;
  worst_drawdown_pct: number | null;
  risk_limit_pct: number;
  risk_headroom_pct: number | null;
  closed_trades: number;
  winning_trades: number;
  fees_usd: string;
  last_updated: string | null;
  incubation: StrategyIncubationOut;
  gate: StrategyGateStateOut;
  open_positions: StrategyPositionOut[];
  recent_closed: StrategyClosedTradeOut[];
  series: StrategySeriesPointOut[];
}

export interface IncubationConePointOut {
  day: number;
  p10_pct: number;
  p50_pct: number;
  p90_pct: number;
}

export interface PortfolioSeriesPointOut {
  day: string;
  combined_equity_usd: string;
  spot_equity_usd: string | null;
  options_equity_usd: string | null;
  drawdown_pct: number;
  btc_benchmark_usd: string | null;
  btc_eth_benchmark_usd: string | null;
  cone_p10_usd: string | null;
  cone_p50_usd: string | null;
  cone_p90_usd: string | null;
}

export interface PortfolioRollupOut {
  mode: "paper" | "live";
  combined_equity_usd: string | null;
  starting_equity_usd: string;
  return_pct: number | null;
  drawdown_pct: number | null;
  halt_limit_pct: number;
  target_weights: Record<string, number>;
  actual_weights: Record<string, number>;
  max_drift_pct: number;
  rebalance_cadence: "monthly";
  days_until_rebalance: number;
  next_rebalance_date: string;
  active_correlation_ref: number;
  cone_dd95_ref: number;
  in_incubation_cone: boolean | null;
  incubation: StrategyIncubationOut;
  series: PortfolioSeriesPointOut[];
  cone: IncubationConePointOut[];
}

export interface StrategiesOut {
  portfolio: PortfolioRollupOut;
  strategies: StrategyOut[];
}

export interface SubsidyFillOut {
  time: string;
  side: string;
  price: string;
  quantity: string;
  notional_usd: string;
  fee_usd: string;
  pnl_usd: string;
}

export interface SubsidyGateOut {
  name: string;
  passed: boolean;
  detail: string;
}

export interface SubsidyOut {
  mode: string;
  status: "active" | "throttled" | "disabled";
  reason: string;
  trailing_30d_volume_usd: string;
  today_booster_volume_usd: string;
  booster_trades_30d: number;
  booster_volume_30d_usd: string;
  booster_fees_30d_usd: string;
  tier: string;
  maker_bps: number;
  taker_bps: number;
  target_volume_usd: string;
  remaining_to_target_usd: string;
  progress_pct: number;
  daily_cap_usd: string;
  adx: number | null;
  adx_max: number;
  open_orders_usd: string;
  booster_net_pnl_30d_usd: string;
  recent_fills: SubsidyFillOut[];
  expiring_5d_volume_usd: string;
  projected_30d_volume_usd: string;
  gates: SubsidyGateOut[];
}

export interface SettingOut {
  key: string;
  value: unknown;
  updated_at: string | null;
}

export interface BacktestParams {
  strategy_sleeve?: string;
  asset_universe?: string[];
  start_date?: string;
  end_date?: string;
  starting_capital?: number | string;
  assumed_fee_tier?: string;
  vol_target?: number;
  drawdown_limit?: number;
  extra_params?: Record<string, unknown>;
  fee_tier?: string;
  execution_mode?: "maker" | "taker" | "mixed";
  params?: Record<string, unknown>;
  combine_trend?: boolean;
  include_series?: boolean;
}

export interface BacktestSummaryMetrics {
  cagr: number;
  benchmark_cagr: number;
  max_drawdown: number;
  total_trades: number;
  win_rate: number;
  total_fees_paid: string;
}

export interface BacktestPoint {
  timestamp: string;
  equity: string;
  benchmark_equity: string;
  drawdown: number;
  asset_price: string;
}

export interface BacktestTrade {
  date: string;
  asset: string;
  side: "BUY" | "SELL";
  size: string;
  price: string;
  pnl: string;
  fee: string;
}

export interface BacktestResult {
  summary_metrics: BacktestSummaryMetrics;
  timeseries_data: BacktestPoint[];
  trade_log: BacktestTrade[];
  compact_summary?: Record<string, unknown> | null;
  compact_report?: string | null;
}

export interface BacktestPresets {
  fee_tiers: Record<
    string,
    { maker_bps: number; taker_bps: number; default_slippage_bps: number }
  >;
  candidate_presets: Record<
    string,
    {
      label: string;
      kind: string;
      requires: string[];
      defaults: Record<string, unknown>;
      bounds: Record<string, unknown>;
      default_fee_tier?: string;
    }
  >;
  data_availability: Record<
    string,
    { status: string; start?: string; end?: string }
  >;
}

export interface BacktestSweepResult {
  rows: Record<string, unknown>[];
  combined_markdown: string;
}

export interface FactorSpec {
  category: string;
  params: Record<string, number>;
  bounds: Record<string, [number, number]>;
}

export interface FactorPresets {
  factors: Record<string, FactorSpec>;
  default_horizons: number[];
  assets: string[];
  regimes: string[];
  data_availability: Record<
    string,
    { status: string; start?: string; end?: string }
  >;
}

export interface FactorBoardParams {
  assets?: string[];
  horizons?: number[];
  regime_filter?: string;
  factors?: string[] | null;
  param_overrides?: Record<string, Record<string, number>>;
  start_date?: string | null;
  end_date?: string | null;
}

export interface FactorScoreRow {
  factor: string;
  asset: string;
  h: number;
  data_status: string;
  is_ic: number | string | null;
  is_t_eff: number | string | null;
  oos_ic: number | null;
  oos_t_eff: number | null;
  oos_n: number;
  oos_q5_q1_bps: number | null;
  full_ic: number | null;
  verdict: string;
  oos_p?: number | null;
  oos_q?: number | null;
}

export interface FactorBoardResult {
  rows: FactorScoreRow[];
  compact_report: string;
  data_range: Record<string, unknown>;
  data_availability: Record<
    string,
    { status: string; start?: string; end?: string }
  >;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

const DEMO_SAFE_COMPUTATION_POSTS = new Set([
  "/api/backtests/run",
  "/api/backtests/sweep",
  "/api/backtest/factors",
]);

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const method = init?.method?.toUpperCase() ?? "GET";
  const cleanPath = path.split("?")[0];
  if (
    demoFixtureActive() &&
    method !== "GET" &&
    !(method === "POST" && DEMO_SAFE_COMPUTATION_POSTS.has(cleanPath))
  ) {
    throw new ApiError(405, "Demo fixture mode is read-only; no mutation was sent.");
  }
  if (method === "GET") {
    const fixture = demoFixtureResponse<T>(path);
    if (fixture !== undefined) return fixture;
  }
  const res = await fetch(path, {
    credentials: "same-origin",
    headers: init?.body ? { "Content-Type": "application/json" } : undefined,
    ...init,
  });
  if (!res.ok) {
    const body = await res.text().catch(() => "");
    throw new ApiError(res.status, body || res.statusText);
  }
  return (await res.json()) as T;
}

export type YieldJson = Record<string, unknown>;

export interface YieldSummaryOut extends YieldJson {
  configured: boolean;
  reachable: boolean;
  error?: string | null;
  health?: YieldJson | null;
  scan?: YieldJson | null;
  briefing?: YieldJson | null;
}

export type YieldNavOut = YieldJson[] | YieldJson;
export type YieldTradesOut = YieldJson[] | YieldJson;
export type YieldBriefingsOut = Array<YieldJson | string> | YieldJson;
export type YieldBriefingDocOut = YieldJson | string;

export const api = {
  login: (password: string) =>
    request<{ status: string }>("/api/login", {
      method: "POST",
      body: JSON.stringify({ password }),
    }),
  logout: () => request<{ status: string }>("/api/logout", { method: "POST" }),
  status: () => request<StatusOut>("/api/status"),
  yieldSummary: () => request<YieldSummaryOut>("/api/yield/summary"),
  yieldNav: (window?: "30D" | "90D" | "ALL") =>
    request<YieldNavOut>(`/api/yield/nav${window && window !== "ALL" ? `?days=${window === "30D" ? 30 : 90}` : ""}`),
  yieldTrades: () => request<YieldTradesOut>("/api/yield/trades"),
  yieldBriefings: () => request<YieldBriefingsOut>("/api/yield/briefings"),
  yieldBriefing: (date: string) =>
    request<YieldBriefingDocOut>(`/api/yield/briefings/${encodeURIComponent(date)}`),
  strategies: () => request<StrategiesOut>("/api/strategies"),
  decisions: (params?: { cycle?: string; limit?: number; before?: string }) => {
    const q = new URLSearchParams();
    if (params?.cycle) q.set("cycle", params.cycle);
    if (params?.limit) q.set("limit", String(params.limit));
    if (params?.before) q.set("before", params.before);
    const qs = q.toString();
    return request<DecisionOut[]>(`/api/decisions${qs ? `?${qs}` : ""}`);
  },
  plans: (status?: string) =>
    request<PlanOut[]>(`/api/plans${status ? `?status=${status}` : ""}`),
  plan: (id: number) => request<PlanOut>(`/api/plans/${id}`),
  approvePlan: (id: number, sizeFraction: number) =>
    request<PlanOut>(`/api/plans/${id}/approve`, {
      method: "POST",
      body: JSON.stringify({ size_fraction: sizeFraction }),
    }),
  denyPlan: (id: number) =>
    request<PlanOut>(`/api/plans/${id}/deny`, { method: "POST" }),
  positions: () => request<PositionOut[]>("/api/positions"),
  openOrders: () => request<OpenOrderOut[]>("/api/orders/open"),
  funding: () => request<FundingOut>("/api/funding"),
  activity: (params?: {
    kind?: string;
    q?: string;
    limit?: number;
    before?: ActivityItem;
  }) => {
    const q = new URLSearchParams();
    if (params?.kind) q.set("kind", params.kind);
    if (params?.q) q.set("q", params.q);
    if (params?.limit) q.set("limit", String(params.limit));
    if (params?.before) {
      q.set("before", params.before.time);
      q.set("before_kind", params.before.kind);
      q.set("before_id", String(params.before.ref_id));
    }
    const qs = q.toString();
    return request<ActivityItem[]>(`/api/activity${qs ? `?${qs}` : ""}`);
  },
  equityReport: (params?: { from?: string; to?: string }) => {
    const q = new URLSearchParams();
    if (params?.from) q.set("from", params.from);
    if (params?.to) q.set("to", params.to);
    const qs = q.toString();
    return request<EquityPoint[]>(`/api/reports/equity${qs ? `?${qs}` : ""}`);
  },
  summary: () => request<SummaryOut>("/api/reports/summary"),
  weeklyReports: (limit?: number) =>
    request<WeeklyReportOut[]>(
      `/api/reports/weekly${limit ? `?limit=${limit}` : ""}`,
    ),
  digests: (limit?: number) =>
    request<DigestOut[]>(`/api/digests${limit ? `?limit=${limit}` : ""}`),
  rules: () => request<RulesOut>("/api/rules"),
  subsidy: () => request<SubsidyOut>("/api/subsidy"),
  runBacktest: (params: BacktestParams) =>
    request<BacktestResult>("/api/backtests/run", {
      method: "POST",
      body: JSON.stringify(params),
    }),
  backtestPresets: () => request<BacktestPresets>("/api/backtests/presets"),
  runBacktestSweep: (params: {
    strategies?: string[];
    fee_tiers?: string[];
    base?: BacktestParams;
  }) =>
    request<BacktestSweepResult>("/api/backtests/sweep", {
      method: "POST",
      body: JSON.stringify(params),
    }),
  getFactorPresets: () =>
    request<FactorPresets>("/api/backtest/factors/presets"),
  runFactorScan: (params: FactorBoardParams) =>
    request<FactorBoardResult>("/api/backtest/factors", {
      method: "POST",
      body: JSON.stringify(params),
    }),
  settings: () => request<SettingOut[]>("/api/settings"),
  putSetting: (key: string, value: unknown) =>
    request<SettingOut>(`/api/settings/${key}`, {
      method: "PUT",
      body: JSON.stringify({ value }),
    }),
  halt: () =>
    request<{ status: string }>("/api/controls/halt", {
      method: "POST",
      body: JSON.stringify({}),
    }),
  resume: () =>
    request<{ status: string }>("/api/controls/resume", { method: "POST" }),
  flatten: (confirm: string) =>
    request<{ status: string }>("/api/controls/flatten", {
      method: "POST",
      body: JSON.stringify({ confirm }),
    }),
};
