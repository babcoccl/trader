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
    expect(screen.getByText("PT-weETH-27JUN")).toBeInTheDocument();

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
