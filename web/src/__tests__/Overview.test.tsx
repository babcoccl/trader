import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { StrategiesOut, StrategyPositionOut, SubsidyOut, YieldJson, YieldSummaryOut } from "../api/client";
import { Overview } from "../pages/Overview";
import { liveYieldSummary, makeDecision, makeStatus } from "./fixtures";

vi.mock("../api/client", () => ({
  api: {
    status: vi.fn(),
    decisions: vi.fn(),
    strategies: vi.fn(),
    subsidy: vi.fn(),
    yieldSummary: vi.fn(),
  },
}));

const { api } = await import("../api/client");
const statusMock = vi.mocked(api.status);
const decisionsMock = vi.mocked(api.decisions);
const strategiesMock = vi.mocked(api.strategies);
const subsidyMock = vi.mocked(api.subsidy);
const yieldSummaryMock = vi.mocked(api.yieldSummary);

function spotPosition(overrides: Partial<StrategyPositionOut> = {}): StrategyPositionOut {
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
    opened_at: "2026-11-25T00:05:00Z",
    ...overrides,
  };
}

function optionPosition(overrides: Partial<StrategyPositionOut> = {}): StrategyPositionOut {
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
    expiry: "2026-12-11",
    dte_days: 4,
    legs: [
      { side: "put", is_short: false, strike: 86.5 },
      { side: "put", is_short: true, strike: 90.2 },
    ],
    credit_per_unit: 0.5,
    mtm_debit_per_unit: 0.16,
    max_risk_pct: 0.05,
    tp_target_pct: 0.5,
    tp_progress_pct: 0.68,
    opened_at: "2026-12-01T00:05:00Z",
    ...overrides,
  };
}

function makeStrategiesOut(flatOptions = false): StrategiesOut {
  const series = Array.from({ length: 95 }, (_, index) => {
    const date = new Date(Date.now() - (94 - index) * 24 * 3600_000).toISOString().slice(0, 10);
    const combined = 9950 + index * 5;
    return {
      day: date,
      combined_equity_usd: combined.toFixed(2),
      spot_equity_usd: (7960 + index * 4).toFixed(2),
      options_equity_usd: (1990 + index).toFixed(2),
      drawdown_pct: -0.014 + index * 0.00001,
      btc_benchmark_usd: (9700 + index * 3).toFixed(2),
      btc_eth_benchmark_usd: (9750 + index * 2.8).toFixed(2),
      cone_p10_usd: (9550 + index * 2).toFixed(2),
      cone_p50_usd: (10000 + index * 3).toFixed(2),
      cone_p90_usd: (10400 + index * 4).toFixed(2),
    };
  });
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
      next_rebalance_date: "2027-01-01",
      active_correlation_ref: 0.19,
      cone_dd95_ref: -0.206,
      in_incubation_cone: true,
      incubation: {
        started_on: "2026-11-01",
        days_elapsed: 28,
        target_days: 56,
        progress_pct: 50,
        status: "incubating",
      },
      series,
      cone: [
        { day: 0, p10_pct: -0.12, p50_pct: 0, p90_pct: 0.04 },
        { day: 56, p10_pct: -0.08, p50_pct: 0.06, p90_pct: 0.15 },
      ],
    },
    strategies: [
      {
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
        last_updated: "2026-12-04",
        incubation: {
          started_on: "2026-11-01",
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
          active_structure: "trend",
          allowed_now: true,
          quit_dd_breached: false,
          note: "BTC uptrend 8/9.",
        },
        open_positions: [
          spotPosition(),
          spotPosition({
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
        series: series.map((point) => ({
          day: point.day,
          equity_usd: point.spot_equity_usd ?? "0",
          drawdown_pct: -0.011,
        })),
      },
      {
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
        closed_trades: 5,
        winning_trades: 4,
        fees_usd: "8.14",
        last_updated: "2026-12-04",
        incubation: {
          started_on: "2026-11-01",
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
          allowed_now: !flatOptions,
          quit_dd_breached: false,
          note: flatOptions ? "DVOL percentile below entry gate." : "DVOL percentile above 45.",
        },
        open_positions: flatOptions ? [] : [optionPosition()],
        recent_closed: [],
        series: series.map((point) => ({
          day: point.day,
          equity_usd: point.options_equity_usd ?? "0",
          drawdown_pct: -0.008,
        })),
      },
    ],
  };
}

function makeSubsidy(): SubsidyOut {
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
    recent_fills: Array.from({ length: 6 }, (_, index) => ({
      time: `2026-12-04T${18 - index}:00:00Z`,
      side: index % 2 === 0 ? "buy" : "sell",
      price: (96100 - index).toFixed(0),
      quantity: "0.001",
      notional_usd: (96.1 - index / 100).toFixed(2),
      fee_usd: "0.08",
      pnl_usd: "0.11",
    })),
  };
}

function makeYieldSummary(): YieldSummaryOut {
  const row = (
    portfolio: string,
    value: number,
    extraVsHodl: number | null,
    maxDrawdown: number,
  ) => ({
    portfolio,
    value_usd: value.toFixed(2),
    total_pnl_usd: (value - 5000).toFixed(2),
    total_return_pct: (value - 5000) / 5000,
    extra_vs_hodl_usd: extraVsHodl,
    max_drawdown_pct: maxDrawdown,
  });
  return {
    configured: true,
    reachable: true,
    error: null,
    health: { status: "ok", stale: false },
    briefing: {
      fresh: true,
      alerts: ["SOL is near its crash-brake trigger."],
      readiness: { days_completed: 11, days_required: 14 },
      crash_brake: {
        eth: { pct_from_sma: 0.046, status: "clear" },
        sol: { pct_from_sma: 0.014, status: "near" },
      },
      defi_tvl: { vs_peak_pct: -0.118, trigger_pct: -0.25 },
      scorecard: [
        row("mode_a_5k", 5124.8, 41.2, -0.018),
        row("mode_b_trend_5k", 5098.1, 14.5, -0.014),
        row("mode_b_trend_and_tvl_5k", 5091.4, 7.8, -0.014),
        row("spot_hodl_5k", 5083.6, null, -0.021),
        row("usdc_only_5k", 5016.2, -67.4, 0),
      ],
    },
  };
}

function mockBase(flatOptions = false) {
  statusMock.mockResolvedValue(makeStatus({ drawdown: 0.014, halt_at: 0.35 }));
  yieldSummaryMock.mockResolvedValue({ configured: false, reachable: false });
  strategiesMock.mockResolvedValue(makeStrategiesOut(flatOptions));
  decisionsMock.mockResolvedValue(
    Array.from({ length: 6 }, (_, index) =>
      makeDecision({
        id: 100 + index,
        cycle: index % 2 === 0 ? "intraday" : "daily",
        reason: `Cycle decision ${index + 1}: inside rebalance bands; no action.`,
      }),
    ),
  );
  subsidyMock.mockResolvedValue(makeSubsidy());
}

function renderOverview(onNavigate?: (tab: "Strategies" | "Yield") => void) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <Overview onNavigate={onNavigate} />
    </QueryClientProvider>,
  );
}

afterEach(() => vi.clearAllMocks());

describe("Overview command center", () => {
  it("renders all 5 hero KPI cards with guardrail and incubation progressbars", async () => {
    mockBase();
    renderOverview();

    expect(await screen.findByText("80/20 Portfolio Equity")).toBeInTheDocument();
    expect(screen.getByText("$10,412")).toBeInTheDocument();
    expect(screen.getByText("+4.12%")).toBeInTheDocument();
    expect(screen.getByLabelText("30d portfolio equity sparkline")).toBeInTheDocument();

    expect(screen.getByText("Allocation & Drift")).toBeInTheDocument();
    expect(screen.getByText("79.8% / 20.2%")).toBeInTheDocument();
    expect(screen.getByText(/^Drift/)).toBeInTheDocument();
    expect(screen.getByText("±0.2%")).toBeInTheDocument();
    expect(screen.getByText(/Monthly rebal in/)).toBeInTheDocument();
    expect(screen.getByText("12d")).toBeInTheDocument();

    expect(screen.getByText("Regime & Gates")).toBeInTheDocument();
    expect(screen.getByText("UPTREND")).toBeInTheDocument();
    expect(screen.getByText(/\/ 9 rules/)).toBeInTheDocument();
    expect(screen.getByText("DVOL 54.2")).toBeInTheDocument();
    expect(screen.getByText("TREND ON")).toBeInTheDocument();
    expect(screen.getAllByText("PUT CREDIT").length).toBeGreaterThan(0);

    expect(screen.getByText("Guardrails & Headroom")).toBeInTheDocument();
    const spotGauge = screen.getByRole("progressbar", { name: "Spot DD" });
    const optionsGauge = screen.getByRole("progressbar", { name: "Options Quit" });
    expect(Number(spotGauge.getAttribute("aria-valuenow"))).toBeCloseTo(4, 1);
    expect(Number(optionsGauge.getAttribute("aria-valuenow"))).toBeCloseTo(9.3, 1);
    expect(screen.getByText("-1.4% / -35.0%")).toBeInTheDocument();
    expect(screen.getByText("-0.8% / -8.6%")).toBeInTheDocument();

    expect(screen.getByText("8-Week Incubation")).toBeInTheDocument();
    expect(screen.getByText(/Day 28/)).toBeInTheDocument();
    expect(screen.getByText("IN CONE")).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "8-week incubation progress" })).toHaveAttribute(
      "aria-valuenow",
      "50",
    );
  });

  it("switches chart mode and timeframe cleanly", async () => {
    mockBase();
    const user = userEvent.setup();
    renderOverview();

    expect(await screen.findByText("Portfolio Performance & Davey Incubation Cone")).toBeInTheDocument();
    for (const mode of ["By Sleeve", "Underwater DD", "Combined 80/20"]) {
      await user.click(screen.getByRole("button", { name: mode }));
      expect(screen.getByRole("button", { name: mode })).toHaveClass("active");
    }
    for (const window of ["30D", "90D", "ALL"]) {
      await user.click(screen.getByRole("button", { name: window }));
      expect(screen.getByRole("button", { name: window })).toHaveClass("active");
    }
  });

  it("renders Strategies with Active/Inactive collapsers and navigates on click", async () => {
    mockBase();
    const user = userEvent.setup();
    const navigate = vi.fn();
    renderOverview(navigate);

    expect(await screen.findByText("Strategies")).toBeInTheDocument();
    const activeToggle = screen.getByRole("button", { name: /^Active \(3\)/ });
    const inactiveToggle = screen.getByRole("button", { name: /^Inactive \(0\)/ });
    expect(activeToggle).toHaveAttribute("aria-expanded", "true");
    expect(inactiveToggle).toHaveAttribute("aria-expanded", "false");

    expect(screen.getByText(/Core Spot · regime_composite/)).toBeInTheDocument();
    expect(screen.getByText(/VRP Options · vrp_regime_options/)).toBeInTheDocument();
    await user.click(screen.getByText(/Core Spot · regime_composite/));
    expect(navigate).toHaveBeenCalledWith("Strategies");
    await user.click(screen.getByText(/VRP Options · vrp_regime_options/));
    expect(navigate).toHaveBeenCalledTimes(2);

    await user.click(activeToggle);
    expect(activeToggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText(/Core Spot · regime_composite/)).not.toBeInTheDocument();
    expect(screen.queryByText("Fee-Tier Subsidy")).not.toBeInTheDocument();

    await user.click(activeToggle);
    expect(activeToggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(/Core Spot · regime_composite/)).toBeInTheDocument();
  });

  it("groups disabled Fee-Tier Subsidy under Inactive (collapsed by default)", async () => {
    mockBase();
    subsidyMock.mockResolvedValue({ ...makeSubsidy(), status: "disabled" });
    const user = userEvent.setup();
    renderOverview();

    expect(await screen.findByText("Strategies")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Active \(2\)/ })).toHaveAttribute("aria-expanded", "true");
    const inactiveToggle = screen.getByRole("button", { name: /^Inactive \(1\)/ });
    expect(inactiveToggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("Fee-Tier Subsidy")).not.toBeInTheDocument();

    await user.click(inactiveToggle);
    expect(inactiveToggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("Fee-Tier Subsidy")).toBeInTheDocument();
  });

  it("renders the spot blotter and option payoff, then a clean flat-gate reason", async () => {
    mockBase();
    const first = renderOverview();

    expect(await screen.findByText("Open Positions & Active Option Structure")).toBeInTheDocument();
    expect(screen.getByText("BTC-USD")).toBeInTheDocument();
    expect(screen.getByText("ETH-USD")).toBeInTheDocument();
    expect(screen.getByText("Avg Entry")).toBeInTheDocument();
    expect(screen.getByText("+$137")).toBeInTheDocument();
    expect(screen.getByText(/10Δ LP/)).toBeInTheDocument();
    expect(screen.getByText(/20Δ SP/)).toBeInTheDocument();
    expect(screen.getByText("Net Credit")).toBeInTheDocument();
    expect(screen.getAllByText(/5\.0%/).length).toBeGreaterThan(0);
    expect(screen.getByText(/68% reached/)).toBeInTheDocument();
    first.unmount();

    mockBase(true);
    renderOverview();
    expect(await screen.findByText("OPTIONS FLAT")).toBeInTheDocument();
    expect(screen.getByText(/Options flat: DVOL percentile below entry gate/)).toBeInTheDocument();
  });

  it("hides the Yield Harvester strip when yield is not configured", async () => {
    mockBase();
    renderOverview();

    expect(await screen.findByText("80/20 Portfolio Equity")).toBeInTheDocument();
    expect(screen.queryByLabelText("Yield Harvester summary")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Yield Harvester offline")).not.toBeInTheDocument();
  });

  it("renders all five yield portfolios and navigates to Yield", async () => {
    mockBase();
    yieldSummaryMock.mockResolvedValue(makeYieldSummary());
    const user = userEvent.setup();
    const navigate = vi.fn();
    renderOverview(navigate);

    expect(await screen.findByLabelText("Yield Harvester summary")).toBeInTheDocument();
    for (const name of ["Mode A", "Mode B Trend", "Mode B Trend+TVL", "Spot HODL", "USDC Only"]) {
      expect(screen.getByText(name)).toBeInTheDocument();
    }
    expect(screen.getByTestId("eth-radar-chip")).toHaveTextContent("ETH");
    expect(screen.getByTestId("sol-radar-chip")).toHaveTextContent("SOL");
    expect(screen.getByTestId("tvl-radar-chip")).toHaveTextContent("TVL");
    expect(screen.getByText("DAY 11 / 14")).toBeInTheDocument();
    expect(screen.getByText("1 ALERT")).toBeInTheDocument();
    expect(screen.getByText("Baseline ($0.00)")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Open Yield →" }));
    expect(navigate).toHaveBeenCalledWith("Yield");
    await user.click(screen.getByRole("button", { name: /USDC Only/ }));
    expect(navigate).toHaveBeenCalledTimes(2);
    expect(navigate).toHaveBeenLastCalledWith("Yield");
  });

  it("renders live yield-harvester schema values in the Command summary strip", async () => {
    mockBase();
    yieldSummaryMock.mockResolvedValue(liveYieldSummary);
    renderOverview();

    expect(await screen.findByLabelText("Yield Harvester summary")).toBeInTheDocument();
    expect(screen.getByText("FRESH")).toBeInTheDocument();
    expect(screen.getByText("DAY 5 / 14")).toBeInTheDocument();
    expect(screen.getByText("1 ALERT")).toBeInTheDocument();
    expect(screen.getByTestId("eth-radar-chip")).toHaveTextContent("ETH +4.7%");
    expect(screen.getByTestId("sol-radar-chip")).toHaveTextContent("SOL +1.4% ⚠");
    expect(screen.getByTestId("tvl-radar-chip")).toHaveTextContent("TVL -27.8%");
    expect(screen.getByText("$5,125")).toBeInTheDocument();
    expect(screen.getByText("+$41.20 vs HODL")).toBeInTheDocument();
    expect(screen.getByText("DD -1.2%")).toBeInTheDocument();
  });

  it("trusts an explicit calm macro-stress flag over the drawdown fallback", async () => {
    mockBase();
    const calmLive = structuredClone(liveYieldSummary);
    const radar = calmLive.briefing?.radar as YieldJson | undefined;
    const tvl = radar?.defi_tvl as YieldJson | undefined;
    if (tvl) tvl.macro_stress_active = false;
    yieldSummaryMock.mockResolvedValue(calmLive);
    renderOverview();

    expect(await screen.findByLabelText("Yield Harvester summary")).toBeInTheDocument();
    expect(screen.getByTestId("tvl-radar-chip")).toHaveTextContent("TVL OK");
  });

  it("shows unknown yield radar state before the first briefing", async () => {
    mockBase();
    yieldSummaryMock.mockResolvedValue({ configured: true, reachable: true, error: null });
    renderOverview();

    expect(await screen.findByLabelText("Yield Harvester summary")).toBeInTheDocument();
    expect(screen.getByText("STALE")).toBeInTheDocument();
    expect(screen.getByText("DAY — / 14")).toBeInTheDocument();
    expect(screen.getByTestId("eth-radar-chip")).toHaveTextContent("—");
    expect(screen.getByTestId("sol-radar-chip")).toHaveTextContent("—");
    expect(screen.getByTestId("tvl-radar-chip")).toHaveTextContent("—");
    expect(screen.queryByText("FRESH")).not.toBeInTheDocument();
    expect(screen.queryByText("OK")).not.toBeInTheDocument();
  });

  it("renders the compact offline state without breaking Command", async () => {
    mockBase();
    yieldSummaryMock.mockResolvedValue({
      configured: true,
      reachable: false,
      error: "upstream timeout after 3.0s",
    });
    renderOverview();

    expect(await screen.findByText("80/20 Portfolio Equity")).toBeInTheDocument();
    expect(screen.getByLabelText("Yield Harvester offline")).toBeInTheDocument();
    expect(screen.getByText("OFFLINE")).toBeInTheDocument();
    expect(screen.getByText("upstream timeout after 3.0s")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open Yield →" })).toBeInTheDocument();
  });

  it("keeps SubsidyStrip collapsed by default and expands subsidy details on click", async () => {
    mockBase();
    const user = userEvent.setup();
    renderOverview();

    expect(await screen.findByText("Fee-Tier Subsidy")).toBeInTheDocument();
    expect(screen.queryByRole("progressbar", { name: "Fee-tier progress" })).not.toBeInTheDocument();
    expect(screen.getByText(/Tier 1 → 2 · \$5,200 \/ \$10,000 \(52%\)/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Fee-Tier Subsidy/ }));
    expect(screen.getByRole("progressbar", { name: "Fee-tier progress" })).toHaveAttribute(
      "aria-valuenow",
      "52",
    );
    expect(screen.getByText(/ADX\(4h\): 18\.4/)).toBeInTheDocument();
    expect(screen.getByText(/30d Net:/)).toBeInTheDocument();
    expect(screen.getByText("$6.04")).toBeInTheDocument();
    expect(screen.getByText(/✓ ADX: 18\.4 < 25/)).toBeInTheDocument();
    expect(screen.getByText(/✓ Daily Cap: \$180 \/ \$350/)).toBeInTheDocument();
    expect(screen.getByText(/Expiring 5d: \$2,500/)).toBeInTheDocument();
    expect(screen.getByText("$96.05")).toBeInTheDocument();
  });
});
