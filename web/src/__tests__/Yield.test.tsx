import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { YieldSummaryOut } from "../api/client";
import {
  demoYieldBriefingDoc,
  demoYieldBriefings,
  demoYieldNav,
  demoYieldSummary,
  demoYieldTrades,
} from "../lib/demoFixtures";
import { Yield } from "../pages/Yield";
import { liveYieldSummary, liveYieldTrades } from "./fixtures";

vi.mock("../api/client", () => ({
  api: {
    yieldSummary: vi.fn(),
    yieldNav: vi.fn(),
    yieldTrades: vi.fn(),
    yieldBriefings: vi.fn(),
    yieldBriefing: vi.fn(),
  },
}));

const { api } = await import("../api/client");
const summaryMock = vi.mocked(api.yieldSummary);
const navMock = vi.mocked(api.yieldNav);
const tradesMock = vi.mocked(api.yieldTrades);
const briefingsMock = vi.mocked(api.yieldBriefings);
const briefingMock = vi.mocked(api.yieldBriefing);

function renderYield() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <Yield />
    </QueryClientProvider>,
  );
}

function mockPopulated() {
  summaryMock.mockResolvedValue(demoYieldSummary as unknown as YieldSummaryOut);
  navMock.mockResolvedValue(demoYieldNav);
  tradesMock.mockResolvedValue(demoYieldTrades);
  briefingsMock.mockResolvedValue(demoYieldBriefings);
  briefingMock.mockResolvedValue(demoYieldBriefingDoc);
}

beforeEach(() => {
  vi.resetAllMocks();
  mockPopulated();
});

describe("Yield", () => {
  it("renders the unconfigured setup state cleanly", async () => {
    summaryMock.mockResolvedValue({ configured: false, reachable: false });
    renderYield();

    expect(await screen.findByText("Yield Harvester not configured")).toBeInTheDocument();
    expect(screen.getByText("TRADER_YIELD_HARVESTER_URL=http://yield-harvester-api:8088")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Copy" })).toBeInTheDocument();
  });

  it("renders the offline error banner", async () => {
    summaryMock.mockResolvedValue({
      configured: true,
      reachable: false,
      error: "upstream timeout after 3.0s",
    });
    renderYield();

    expect(await screen.findByText("Yield Harvester offline")).toBeInTheDocument();
    expect(screen.getByText("upstream timeout after 3.0s")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  it("renders the populated all-5-portfolios dark terminal view", async () => {
    renderYield();

    expect(await screen.findByText("DEFI · PAPER (5 PORTFOLIOS)")).toBeInTheDocument();
    expect(screen.getByText("Yield Harvester · DeFi Paper Trial")).toBeInTheDocument();
    expect(screen.getByText("Leading $5k Strategy")).toBeInTheDocument();
    expect(screen.getByText("Best Yield Alpha vs HODL")).toBeInTheDocument();
    expect(screen.getByText("Mode A Native Coin Growth")).toBeInTheDocument();
    expect(screen.getByText("Phase 2D Readiness Gate")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("SOL is within 2%");
    expect(screen.getByTestId("eth-radar-row")).toHaveTextContent("ETH vs 50d SMA");
    expect(screen.getByTestId("sol-radar-row")).toHaveTextContent("NEAR ±2%");
    expect(screen.getByText("Combined DeFi TVL (60d Peak)")).toBeInTheDocument();
    expect(screen.getByText(/tvl_below_floor/)).toBeInTheDocument();

    const scorecard = within(screen.getByTestId("yield-scorecard"));
    expect(scorecard.getByText("Mode A Yield")).toBeInTheDocument();
    expect(scorecard.getByText("Mode B Trend")).toBeInTheDocument();
    expect(scorecard.getByText("Mode B Trend+TVL")).toBeInTheDocument();
    expect(scorecard.getByText("USDC Only")).toBeInTheDocument();
    expect(scorecard.getByText("Spot HODL")).toBeInTheDocument();
  });

  it("renders an exact live yield-harvester payload and filters holdings from the scorecard", async () => {
    const user = userEvent.setup();
    summaryMock.mockResolvedValue(liveYieldSummary);
    tradesMock.mockResolvedValue(liveYieldTrades);
    renderYield();

    expect(await screen.findByText(/FRESH/)).toHaveTextContent("2026-12-26");
    expect(screen.getByText(/Last snapshot:/)).toHaveTextContent("04:05 UTC · 6/7 sources ok");
    expect(screen.getAllByText("$5,124.80").length).toBeGreaterThan(0);
    expect(screen.getByText("0.02% so far")).toHaveClass("warn");
    expect(screen.getByText("+0.24%")).toBeInTheDocument();
    expect(screen.getByText(/SOL \+0\.41%/)).toBeInTheDocument();
    expect(screen.getByText(/Day 5/)).toBeInTheDocument();

    expect(screen.getByTestId("eth-radar-row")).toHaveTextContent("Spot $3,412.55");
    expect(screen.getByTestId("eth-radar-row")).toHaveTextContent("CLEAR");
    expect(screen.getByTestId("sol-radar-row")).toHaveTextContent("NEAR ±2%");
    expect(screen.getByTestId("sol-radar-row")).toHaveTextContent("Spot $212.4");
    expect(screen.getByText("Combined DeFi TVL (60d Peak)")).toBeInTheDocument();
    expect(screen.getByText("-27.8% / -15% trigger")).toBeInTheDocument();
    expect(screen.getByText(/oracle_not_live/)).toHaveTextContent("1");
    expect(screen.getByText(/tvl_below_floor/)).toHaveTextContent("2");

    const scorecard = within(screen.getByTestId("yield-scorecard"));
    expect(scorecard.getAllByText("$5,000.00").length).toBe(5);
    expect(scorecard.getByText("+$8.24")).toBeInTheDocument();
    expect(scorecard.getByText("Mode A — Always-In Yield ($5,000)")).toBeInTheDocument();

    const trades = within(screen.getByTestId("yield-trades-table"));
    expect(await trades.findByText("2026-12-26")).toBeInTheDocument();
    expect(trades.getByText(/Aave v3 -> Pendle/)).toBeInTheDocument();
    expect(trades.getByText("$1,240.20")).toBeInTheDocument();
    expect(trades.getByText("$3.21")).toBeInTheDocument();
    expect(trades.getByText(/Score APY advantage/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Top Ranked Scan" }));
    const scanTable = within(await screen.findByTestId("yield-scan-table"));
    expect(scanTable.getByText("pendle / PT-weETH-27JUN")).toBeInTheDocument();
    expect(scanTable.getByText("Pendle")).toBeInTheDocument();
    expect(scanTable.getByText("ETH")).toBeInTheDocument();
    expect(scanTable.getByText("SOL")).toBeInTheDocument();
    expect(scanTable.getByText("USDC_EVM")).toBeInTheDocument();
    expect(scanTable.getByText("USDC_SOLANA")).toBeInTheDocument();
    expect(scanTable.getByText("8.4%")).toBeInTheDocument();
    expect(scanTable.getByText("7.9%")).toBeInTheDocument();
    expect(scanTable.getByText("$182.0M")).toBeInTheDocument();
    expect(scanTable.getByText("$3.20")).toBeInTheDocument();
    expect(scanTable.getAllByText("live").length).toBeGreaterThan(0);
    expect(scanTable.getByText("degraded")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Scaling $1k/$5k/$10k" }));
    const scalingTable = within(await screen.findByTestId("yield-scaling-table"));
    expect(scalingTable.getByText("$1,000")).toBeInTheDocument();
    expect(scalingTable.getByText("$1,008.40")).toBeInTheDocument();
    expect(scalingTable.getByText("0.04% so far")).toBeInTheDocument();
    expect(scalingTable.getByText("$5,000")).toBeInTheDocument();
    expect(scalingTable.getByText("$10,000")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Holdings" }));
    const holdingsBefore = within(await screen.findByTestId("yield-holdings-table"));
    expect(holdingsBefore.getAllByText("$1,240.20").length).toBeGreaterThan(0);
    expect(holdingsBefore.getAllByText("7.9%").length).toBeGreaterThan(0);
    expect(holdingsBefore.getByText(/solana/)).toBeInTheDocument();

    await user.click(scorecard.getByText("Mode A — Always-In Yield ($5,000)"));
    const holdings = within(screen.getByTestId("yield-holdings-table"));
    expect(holdings.getAllByText("Mode A Yield")).toHaveLength(2);
    expect(holdings.queryByText("Mode B Trend")).not.toBeInTheDocument();
    expect(holdings.queryByText("USDC Only")).not.toBeInTheDocument();
    expect(within(screen.getByTestId("yield-trades-table")).queryByText(/Trend brake active/)).not.toBeInTheDocument();
  });

  it("toggles chart and panel modes, loads dated briefings, and filters by scorecard portfolio", async () => {
    const user = userEvent.setup();
    renderYield();

    await screen.findByText("DEFI · PAPER (5 PORTFOLIOS)");
    const alphaButton = screen.getByRole("button", { name: "Yield Alpha ($)" });
    await user.click(alphaButton);
    expect(alphaButton).toHaveClass("active");
    await user.click(screen.getByRole("button", { name: "90D" }));
    expect(screen.getByRole("button", { name: "90D" })).toHaveClass("active");

    await user.click(screen.getByRole("button", { name: "Top Ranked Scan" }));
    expect(await screen.findByText("Score APY")).toBeInTheDocument();
    expect(screen.getByText("Pendle / PT-weETH-27JUN")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Scaling $1k/$5k/$10k" }));
    expect(await screen.findByText("Annualized Friction")).toBeInTheDocument();
    expect(screen.getByText("Inside 0.50%/yr gate")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Briefing (MD)" }));
    const dateSelect = await screen.findByLabelText("Briefing date");
    await waitFor(() => expect(dateSelect).not.toHaveValue(""));
    const secondOption = within(dateSelect).getAllByRole("option")[1] as HTMLOptionElement;
    await user.selectOptions(dateSelect, secondOption.value);
    expect(await screen.findByText(/DeFi Paper Trial Briefing/)).toBeInTheDocument();
    expect(briefingMock).toHaveBeenCalledWith(secondOption.value);

    await user.click(screen.getByRole("button", { name: "Trade Blotter" }));
    expect(await screen.findByTestId("yield-trades-table")).toHaveTextContent("ROTATE");

    await user.click(screen.getByRole("button", { name: "Holdings" }));
    const scorecard = within(screen.getByTestId("yield-scorecard"));
    await user.click(scorecard.getByText("Mode A Yield"));
    const holdings = within(await screen.findByTestId("yield-holdings-table"));
    expect(holdings.getAllByText("Mode A Yield").length).toBeGreaterThan(0);
    expect(holdings.queryByText("Mode B Trend+TVL")).not.toBeInTheDocument();
    expect(screen.getByTestId("yield-trades-table")).not.toHaveTextContent("USDC Only");

    await user.click(scorecard.getByText("Mode A Yield"));
    expect(await screen.findByTestId("yield-holdings-table")).toHaveTextContent("Mode B Trend+TVL");
  });
});
