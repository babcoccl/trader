import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, api } from "../api/client";
import type {
  BacktestResult,
  BacktestSweepResult,
  FactorBoardResult,
  FactorPresets,
} from "../api/client";
import { Backtest } from "../pages/Backtest";

function renderBacktest() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <Backtest />
    </QueryClientProvider>,
  );
}

const MOCK_RESULT: BacktestResult = {
  summary_metrics: {
    cagr: 0.184,
    benchmark_cagr: 0.121,
    max_drawdown: 0.147,
    total_trades: 2,
    win_rate: 0.61,
    total_fees_paid: "87.40",
  },
  timeseries_data: [
    {
      timestamp: "2024-01-01",
      equity: "10000.0",
      benchmark_equity: "10000.0",
      drawdown: 0,
      asset_price: "42300.0",
    },
    {
      timestamp: "2024-02-01",
      equity: "10420.0",
      benchmark_equity: "10250.0",
      drawdown: 0.01,
      asset_price: "43100.0",
    },
  ],
  trade_log: [
    {
      date: "2024-01-15",
      asset: "BTC-USD",
      side: "BUY",
      size: "0.12",
      price: "42800",
      pnl: "0",
      fee: "5.14",
    },
    {
      date: "2024-06-20",
      asset: "ETH-USD",
      side: "SELL",
      size: "0.05",
      price: "2420",
      pnl: "82.50",
      fee: "2.18",
    },
  ],
};

const MOCK_COMPACT_RESULT: BacktestResult = {
  ...MOCK_RESULT,
  compact_summary: {
    strategy: "funding_downtrend",
    fee_tier: "adv2_spot",
    execution_mode: "maker",
    data_status: "ok",
    splits: {
      oos_2022_plus: {
        cagr: 0.067,
        sharpe: 0.55,
        max_dd: -0.12,
        trades_per_mo: 3.2,
        win_rate: 0.52,
        sortino: 0.71,
        cvar_99: -0.023,
        top5_pnl_share: 0.42,
      },
    },
    oos_regimes: {
      downtrend: { days_pct: 0.4, contrib_cagr: 0.05, trades: 10, net_pnl_pct: 0.08 },
    },
    dsr: {
      dsr: 0.973,
      sr_hat: 0.08,
      sr_star: 0.05,
      skewness: -0.2,
      excess_kurtosis: 1.1,
      n_obs: 720,
      n_trials: 12,
    },
    monte_carlo: {
      mc_sufficient: true,
      mc_median_ret: 0.11,
      mc_median_dd: -0.14,
      mc_dd95: -0.281,
      mc_ruin_prob: 0.064,
      mc_ret_dd: 0.79,
      quit_dd_limit: -0.18,
    },
    overfit_warnings: ["HIGH_CONCENTRATION_TOP5"],
    gates: {
      G1_OOS_SHARPE: "FAIL",
      G2_NON_UPTREND: "PASS",
      G3_DD_LIMIT: "PASS",
      G4_ADV1_SURVIVAL: "PASS",
      G5_CADENCE: "PASS",
      G7_DSR: "PASS",
    },
  },
  compact_report: "# funding_downtrend @ adv2_spot (maker)\nsummary",
};

const MOCK_LEGACY_COMPACT_RESULT: BacktestResult = {
  ...MOCK_RESULT,
  compact_summary: {
    strategy: "funding_downtrend",
    data_status: "ok",
    splits: {
      oos_2022_plus: {
        cagr: 0.067,
        sharpe: 0.55,
        max_dd: -0.12,
        trades_per_mo: 3.2,
        win_rate: 0.52,
      },
    },
    gates: { G1_OOS_SHARPE: "FAIL" },
  },
};

const MOCK_FACTOR_PRESETS: FactorPresets = {
  factors: {
    funding_level: {
      category: "positioning",
      params: { window: 7 },
      bounds: { window: [1, 14] },
    },
  },
  default_horizons: [1, 3, 5, 10],
  assets: ["BTC", "ETH"],
  regimes: ["all", "uptrend", "mixed", "downtrend"],
  data_availability: {
    daily: { status: "ok", start: "2018-01-01", end: "2025-01-01" },
    funding: { status: "ok" },
    external_factors: { status: "missing" },
  },
};

// Deliberately unsorted: the UI must rank PASS > WATCH > FAIL, then |oos_t_eff|.
const MOCK_FACTOR_RESULT: FactorBoardResult = {
  rows: [
    {
      factor: "funding_level",
      asset: "ETH",
      h: 1,
      data_status: "ok",
      is_ic: 0.01,
      is_t_eff: 0.4,
      oos_ic: -0.02,
      oos_t_eff: -0.8,
      oos_n: 1000,
      oos_q5_q1_bps: -10.2,
      full_ic: 0.0,
      verdict: "FAIL",
      oos_q: 0.62,
    },
    {
      factor: "funding_level",
      asset: "BTC",
      h: 5,
      data_status: "ok",
      is_ic: 0.04,
      is_t_eff: 2.1,
      oos_ic: 0.05,
      oos_t_eff: 2.3,
      oos_n: 900,
      oos_q5_q1_bps: 42.5,
      full_ic: 0.045,
      verdict: "PASS",
      oos_q: 0.032,
    },
    {
      factor: "funding_level",
      asset: "BTC",
      h: 3,
      data_status: "ok",
      is_ic: 0.03,
      is_t_eff: 1.4,
      oos_ic: 0.02,
      oos_t_eff: 1.6,
      oos_n: 950,
      oos_q5_q1_bps: 20.1,
      full_ic: 0.02,
      verdict: "WATCH",
      oos_q: 0.18,
    },
    {
      factor: "funding_level",
      asset: "ETH",
      h: 10,
      data_status: "ok",
      is_ic: 0.05,
      is_t_eff: 2.8,
      oos_ic: 0.06,
      oos_t_eff: 3.1,
      oos_n: 800,
      oos_q5_q1_bps: 51.0,
      full_ic: 0.05,
      verdict: "PASS",
      oos_q: 0.021,
    },
  ],
  compact_report: "factor | asset | h |\nfunding_level | BTC | 5 |",
  data_range: { start: "2018-01-01", end: "2025-01-01" },
  data_availability: MOCK_FACTOR_PRESETS.data_availability,
};

const MOCK_SWEEP: BacktestSweepResult = {
  rows: [
    {
      strategy: "funding_downtrend",
      fee_tier: "adv2_spot",
      data_status: "ok",
      splits: { oos_2022_plus: { cagr: 0.067, sharpe: 0.55, max_dd: -0.12 } },
      oos_regimes: { downtrend: { net_pnl_pct: 0.08 } },
      gates: { G1_OOS_SHARPE: "FAIL" },
    },
  ],
  combined_markdown: "| strategy | tier |\n|funding_downtrend|adv2_spot|",
};

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Backtest", () => {
  it("renders the empty state, textarea and run button on load", () => {
    renderBacktest();

    expect(screen.getByLabelText("Backtest parameters")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Run Backtest" })).toBeInTheDocument();
    expect(
      screen.getByText("Configure parameters and click Run Backtest to simulate."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Net CAGR")).not.toBeInTheDocument();
  });

  it("shows an inline error on invalid JSON and does not call the API", async () => {
    const runMock = vi.spyOn(api, "runBacktest");
    renderBacktest();
    const textarea = screen.getByLabelText("Backtest parameters");

    await userEvent.clear(textarea);
    await userEvent.type(textarea, "not json");
    await userEvent.click(screen.getByRole("button", { name: "Run Backtest" }));

    expect(screen.getByText(/Unexpected token|JSON/)).toBeInTheDocument();
    expect(runMock).not.toHaveBeenCalled();
  });

  it("calls the API with parsed params and renders the results", async () => {
    const runMock = vi.spyOn(api, "runBacktest").mockResolvedValue(MOCK_RESULT);
    renderBacktest();
    const textarea = screen.getByLabelText("Backtest parameters");

    fireEvent.change(textarea, {
      target: {
        value:
          '{"strategy_sleeve":"trend_momentum","start_date":"2024-01-01","end_date":"2024-12-31"}',
      },
    });
    await userEvent.click(screen.getByRole("button", { name: "Run Backtest" }));

    expect(runMock).toHaveBeenCalledWith(
      {
        strategy_sleeve: "trend_momentum",
        start_date: "2024-01-01",
        end_date: "2024-12-31",
      },
      expect.anything(),
    );

    expect(await screen.findByText("Net CAGR")).toBeInTheDocument();
    expect(screen.getByText("18.4%")).toBeInTheDocument();
    expect(screen.getByText("benchmark 12.1%")).toBeInTheDocument();
    expect(screen.getByText("Max Drawdown")).toBeInTheDocument();
    expect(screen.getByText("win rate 61.0%")).toBeInTheDocument();
    expect(screen.getByText("$87.40")).toBeInTheDocument();

    expect(screen.getByText("Equity vs benchmark")).toBeInTheDocument();
    expect(screen.getByText("Drawdown")).toBeInTheDocument();

    expect(screen.getByText("Trade log")).toBeInTheDocument();
    expect(screen.getByText("Cost")).toBeInTheDocument();
    expect(screen.getByText("$5,136.00")).toBeInTheDocument();
    expect(screen.getByText("$121.00")).toBeInTheDocument();
    expect(screen.getByText("2024-01-15")).toBeInTheDocument();
    expect(screen.getByText("BTC-USD")).toBeInTheDocument();
    expect(screen.getByText("ETH-USD")).toBeInTheDocument();
  });

  it("renders the API error detail inline on failure", async () => {
    vi.spyOn(api, "runBacktest").mockRejectedValue(
      new ApiError(400, '{"detail":"vol_target must be positive"}'),
    );
    renderBacktest();

    await userEvent.click(screen.getByRole("button", { name: "Run Backtest" }));

    expect(await screen.findByText("vol_target must be positive")).toBeInTheDocument();
  });

  it("shows candidate selectors and sends candidate fields", async () => {
    const runMock = vi.spyOn(api, "runBacktest").mockResolvedValue(MOCK_COMPACT_RESULT);
    renderBacktest();

    // Pick a candidate sleeve from the strategy dropdown.
    fireEvent.change(screen.getByRole("combobox"), {
      target: { value: "funding_downtrend" },
    });

    // Candidate controls appear.
    expect(screen.getByText("Fee tier")).toBeInTheDocument();
    expect(screen.getByText("Execution")).toBeInTheDocument();
    expect(screen.getByText("Combine w/ Trend")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Run Backtest" }));

    const sent = runMock.mock.calls[0][0];
    expect(sent.strategy_sleeve).toBe("funding_downtrend");
    expect(sent.execution_mode).toBe("maker");

    // Compact scorecard + gate badges + copy button render.
    expect(await screen.findByText("Compact scorecard")).toBeInTheDocument();
    expect(screen.getByText("G1_OOS_SHARPE FAIL")).toBeInTheDocument();
    expect(screen.getByText("Copy LLM Report")).toBeInTheDocument();
  });

  it("renders forensics, Monte Carlo, warnings, and the G7_DSR badge", async () => {
    vi.spyOn(api, "runBacktest").mockResolvedValue(MOCK_COMPACT_RESULT);
    renderBacktest();

    await userEvent.click(screen.getByRole("button", { name: "Run Backtest" }));

    expect(await screen.findByText("Forensics & Monte Carlo")).toBeInTheDocument();
    expect(screen.getAllByText("G7_DSR PASS").length).toBeGreaterThan(0);
    expect(screen.getByText("DSR")).toBeInTheDocument();
    expect(screen.getByText("0.973 (N=12)")).toBeInTheDocument();
    expect(screen.getByText("Sortino")).toBeInTheDocument();
    expect(screen.getByText("0.71")).toBeInTheDocument();
    expect(screen.getByText("CVaR-99")).toBeInTheDocument();
    expect(screen.getByText("-2.3%")).toBeInTheDocument();
    expect(screen.getByText("Top-5 Share")).toBeInTheDocument();
    expect(screen.getByText("42.0%")).toBeInTheDocument();
    expect(screen.getByText("MC DD95")).toBeInTheDocument();
    expect(screen.getByText("-28.1%")).toBeInTheDocument();
    expect(screen.getByText("Ruin40")).toBeInTheDocument();
    expect(screen.getByText("6.4%")).toBeInTheDocument();
    expect(screen.getByText("Quit DD")).toBeInTheDocument();
    expect(screen.getByText("-18.0%")).toBeInTheDocument();
    expect(screen.getByText("HIGH_CONCENTRATION_TOP5")).toBeInTheDocument();
  });

  it("hides the forensics card for legacy compact summaries", async () => {
    vi.spyOn(api, "runBacktest").mockResolvedValue(MOCK_LEGACY_COMPACT_RESULT);
    renderBacktest();

    await userEvent.click(screen.getByRole("button", { name: "Run Backtest" }));

    expect(await screen.findByText("Compact scorecard")).toBeInTheDocument();
    expect(screen.queryByText("Forensics & Monte Carlo")).not.toBeInTheDocument();
  });

  it("copies the LLM report to the clipboard", async () => {
    vi.spyOn(api, "runBacktest").mockResolvedValue(MOCK_COMPACT_RESULT);
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    renderBacktest();
    fireEvent.change(screen.getByRole("combobox"), {
      target: { value: "funding_downtrend" },
    });
    await userEvent.click(screen.getByRole("button", { name: "Run Backtest" }));
    await userEvent.click(
      await screen.findByRole("button", { name: "Copy LLM Report" }),
    );
    expect(writeText).toHaveBeenCalledWith(MOCK_COMPACT_RESULT.compact_report);
  });

  it("renders the sweep leaderboard and copies the full sweep", async () => {
    const sweepMock = vi
      .spyOn(api, "runBacktestSweep")
      .mockResolvedValue(MOCK_SWEEP);
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    renderBacktest();

    await userEvent.click(
      screen.getByRole("button", { name: "Run Candidate Sweep" }),
    );

    expect(sweepMock).toHaveBeenCalled();
    expect(await screen.findByText("Candidate sweep")).toBeInTheDocument();
    expect(screen.getByText("funding_downtrend")).toBeInTheDocument();
    expect(screen.getByText("adv2_spot")).toBeInTheDocument();

    await userEvent.click(
      screen.getByRole("button", { name: "Copy Full Sweep for LLM" }),
    );
    expect(writeText).toHaveBeenCalledWith(MOCK_SWEEP.combined_markdown);
  });

  it("runs a factor scan from the Factor Board tab", async () => {
    vi.spyOn(api, "getFactorPresets").mockResolvedValue(MOCK_FACTOR_PRESETS);
    const scanMock = vi
      .spyOn(api, "runFactorScan")
      .mockResolvedValue(MOCK_FACTOR_RESULT);
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    renderBacktest();

    await userEvent.click(screen.getByRole("button", { name: "Factor Board" }));

    // Data badges from presets.
    expect(await screen.findByText("daily: ok")).toBeInTheDocument();
    expect(screen.getByText("funding: ok")).toBeInTheDocument();
    expect(screen.getByText("external_factors: missing")).toBeInTheDocument();

    // Change regime filter and one factor param override.
    fireEvent.change(screen.getByLabelText(/Regime/), {
      target: { value: "downtrend" },
    });
    fireEvent.change(screen.getByLabelText("funding_level.window"), {
      target: { value: "10" },
    });

    await userEvent.click(
      screen.getByRole("button", { name: "Run Factor Scan" }),
    );

    expect(scanMock).toHaveBeenCalledWith(
      {
        assets: ["BTC", "ETH"],
        horizons: [1, 3, 5, 10],
        regime_filter: "downtrend",
        param_overrides: { funding_level: { window: 10 } },
      },
      expect.anything(),
    );

    // Ranked rows + verdict pills: mock is unsorted, so DOM order proves
    // client-side ranking (PASS > WATCH > FAIL, then |oos_t_eff| desc).
    expect((await screen.findAllByText("PASS")).length).toBe(2);
    const bodyRows = screen
      .getAllByRole("row")
      .slice(1)
      .map((tr) =>
        Array.from(tr.querySelectorAll("td")).map((td) => td.textContent),
      );
    expect(bodyRows.map((c) => [c[1], c[2], c[6], c[8]].join("|"))).toEqual([
      "ETH|10d|0.021|PASS",
      "BTC|5d|0.032|PASS",
      "BTC|3d|0.180|WATCH",
      "ETH|1d|0.620|FAIL",
    ]);
    expect(screen.getByText("OOS q (FDR)")).toBeInTheDocument();
    expect(screen.getByText("OOS Q5-Q1 (bps)")).toBeInTheDocument();

    // Copy for LLM + raw report fallback.
    await userEvent.click(
      screen.getByRole("button", { name: "Copy Factor Board for LLM" }),
    );
    expect(writeText).toHaveBeenCalledWith(MOCK_FACTOR_RESULT.compact_report);
    expect(screen.getByText("Raw Factor Report")).toBeInTheDocument();
  });

  it("lazy-loads factor presets on tab entry and retries on failure", async () => {
    const presetsMock = vi
      .spyOn(api, "getFactorPresets")
      .mockRejectedValue(new ApiError(500, "boom"));
    renderBacktest();

    // No fetch while the Strategy Backtest tab is showing.
    expect(presetsMock).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole("button", { name: "Factor Board" }));
    expect(presetsMock).toHaveBeenCalledTimes(1);

    // Error banner + Retry; clicking Retry recovers the controls.
    expect(
      await screen.findByText(/Failed to load factor presets/),
    ).toBeInTheDocument();
    presetsMock.mockResolvedValue(MOCK_FACTOR_PRESETS);
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(presetsMock).toHaveBeenCalledTimes(2);
    expect(await screen.findByText("daily: ok")).toBeInTheDocument();
  });

  it("clears the previous report when a scan fails validation", async () => {
    vi.spyOn(api, "getFactorPresets").mockResolvedValue(MOCK_FACTOR_PRESETS);
    vi.spyOn(api, "runFactorScan").mockResolvedValue(MOCK_FACTOR_RESULT);
    renderBacktest();
    await userEvent.click(screen.getByRole("button", { name: "Factor Board" }));
    await userEvent.click(
      screen.getByRole("button", { name: "Run Factor Scan" }),
    );
    expect((await screen.findAllByText("PASS")).length).toBeGreaterThan(0);

    // Invalid override -> error, stale table and copy button gone.
    fireEvent.change(screen.getByLabelText("funding_level.window"), {
      target: { value: "abc" },
    });
    await userEvent.click(
      screen.getByRole("button", { name: "Run Factor Scan" }),
    );
    expect(
      screen.getByText("funding_level.window must be an integer"),
    ).toBeInTheDocument();
    expect(screen.queryByText("PASS")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Copy Factor Board for LLM" }),
    ).not.toBeInTheDocument();
  });
});
