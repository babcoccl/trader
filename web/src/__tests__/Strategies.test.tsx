import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { PositionOut } from "../api/client";
import { Strategies } from "../pages/Strategies";
import {
  makeOpenOrder,
  makeOptionPosition,
  makeOptionsStrategy,
  makePlan,
  makeStrategiesOut,
} from "./fixtures";

vi.mock("../api/client", () => ({
  api: {
    strategies: vi.fn(),
    positions: vi.fn(),
    openOrders: vi.fn(),
    funding: vi.fn(),
    plan: vi.fn(),
  },
}));

const { api } = await import("../api/client");
const strategiesMock = vi.mocked(api.strategies);
const positionsMock = vi.mocked(api.positions);
const openOrdersMock = vi.mocked(api.openOrders);
const fundingMock = vi.mocked(api.funding);
const planMock = vi.mocked(api.plan);

const POSITION: PositionOut = {
  asset: "BTC",
  symbol: "BTC-USD",
  quantity: "0.036500000000000000",
  price: "96150",
  value_usd: "3509.48",
  share: 0.337,
  avg_cost: "92400",
  unrealised_gain_usd: "136.88",
  stop_price: "84200",
  plan_id: 5,
  resting_orders: [],
};

function renderStrategies() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <Strategies />
    </QueryClientProvider>,
  );
}

function mockBase(strategies = makeStrategiesOut()) {
  strategiesMock.mockResolvedValue(strategies);
  positionsMock.mockResolvedValue([POSITION]);
  openOrdersMock.mockResolvedValue([makeOpenOrder()]);
  fundingMock.mockResolvedValue({
    rates: [
      {
        symbol: "BTC-USD",
        venue: "coinbase_perp",
        time: new Date().toISOString(),
        rate: "0.0001",
        interval_hours: 8,
        annual_rate: "0.12",
      },
    ],
    t_bill_rate: 0.041,
  });
  planMock.mockResolvedValue(makePlan());
}

afterEach(() => vi.restoreAllMocks());

describe("Strategies", () => {
  it("renders both unified strategy cards, holdings, orders, funding, option payoff, and closed blotter", async () => {
    mockBase();
    const { container } = renderStrategies();

    expect(await screen.findByText(/Core Spot · regime_composite/)).toBeInTheDocument();
    expect(screen.getByText(/VRP Options · vrp_regime_options/)).toBeInTheDocument();
    expect(screen.getAllByText("PAPER").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Book Equity")).toHaveLength(2);
    expect(screen.getByText("Max DD / -35%")).toBeInTheDocument();
    expect(screen.getByText("DD / -8.6% Quit")).toBeInTheDocument();

    expect(screen.getByText("Spot Holdings")).toBeInTheDocument();
    expect(screen.getByText("BTC-USD")).toBeInTheDocument();
    expect(screen.getByText("0.0365")).toBeInTheDocument();
    expect(screen.getByText("42.2%")).toBeInTheDocument();
    expect(screen.getByText("+$136.88")).toBeInTheDocument();
    expect(screen.getByText("USD Cash")).toBeInTheDocument();

    expect(screen.getByText("Resting Open Orders")).toBeInTheDocument();
    expect(screen.getByText("$290 committed")).toBeInTheDocument();
    expect(screen.getByText("ETH-USD")).toBeInTheDocument();
    expect(screen.getByText("Funding Watch")).toBeInTheDocument();
    expect(screen.getByText(/BTC-USD 12\.0%\/yr/)).toBeInTheDocument();
    expect(screen.getByText(/T-bill 4\.1%/)).toBeInTheDocument();

    expect(screen.getByText("DVOL 54.2")).toBeInTheDocument();
    expect(screen.getByText("P68")).toBeInTheDocument();
    expect(screen.getByText(/10Δ LP/)).toBeInTheDocument();
    expect(screen.getByText(/20Δ SP/)).toBeInTheDocument();
    expect(screen.getByText("Win Rate")).toBeInTheDocument();
    expect(screen.getByText("75.0% (3/4)")).toBeInTheDocument();
    expect(screen.getByText("5.0%")).toBeInTheDocument();
    expect(screen.getByText("68% reached")).toBeInTheDocument();
    expect(screen.getByText("58%")).toBeInTheDocument();
    expect(screen.getByText("Collateral APY")).toBeInTheDocument();
    expect(screen.getByText("7.8 pp")).toBeInTheDocument();
    expect(screen.getByText("Closed Option Cycles")).toBeInTheDocument();
    expect(screen.getByText("take_profit")).toBeInTheDocument();
    expect(screen.getByText("early_assign")).toBeInTheDocument();
    expect(screen.getByText("+$48.20")).toBeInTheDocument();
    expect(screen.getByText("-$37.30")).toBeInTheDocument();
    expect(screen.getByText("Sleeve Equity & Underwater Drawdown")).toBeInTheDocument();
    expect(screen.getByText("QUIT -8.6%")).toBeInTheDocument();

    expect(container.textContent?.toLowerCase()).not.toContain("shadow");
  });

  it("opens and closes the plan inspector drawer from a holding plan link", async () => {
    mockBase();
    const user = userEvent.setup();
    renderStrategies();

    await user.click((await screen.findAllByRole("button", { name: "Plan #5" }))[0]);
    await waitFor(() => expect(planMock).toHaveBeenCalledWith(5));
    expect(await screen.findByTestId("plan-panel")).toBeInTheDocument();
    expect(screen.getByText("Plan Inspector")).toBeInTheDocument();
    expect(screen.getByText(/raise BTC-USD inside/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Close" }));
    await waitFor(() => expect(screen.queryByTestId("plan-panel")).not.toBeInTheDocument());
  });

  it("renders both sides of an iron condor payoff strip", async () => {
    const condor = makeOptionPosition({
      structure: "iron_condor",
      legs: [
        { side: "put", is_short: false, strike: 84 },
        { side: "put", is_short: true, strike: 89 },
        { side: "call", is_short: true, strike: 103 },
        { side: "call", is_short: false, strike: 108 },
      ],
    });
    const data = makeStrategiesOut({
      strategies: [
        makeStrategiesOut().strategies[0],
        makeOptionsStrategy({ open_positions: [condor] }),
      ],
    });
    mockBase(data);
    renderStrategies();

    expect(await screen.findByText(/IRON CONDOR/)).toBeInTheDocument();
    expect(screen.getByText(/20Δ SC/)).toBeInTheDocument();
    expect(screen.getByText(/10Δ LC/)).toBeInTheDocument();
  });

  it("renders clean empty and flat-gate states", async () => {
    const data = makeStrategiesOut({
      strategies: [
        makeStrategiesOut().strategies[0],
        makeOptionsStrategy({
          open_positions: [],
          recent_closed: [],
          gate: {
            ...makeOptionsStrategy().gate,
            allowed_now: false,
            dvol_gate_passed: false,
            note: "DVOL percentile below entry gate.",
          },
        }),
      ],
    });
    mockBase(data);
    positionsMock.mockResolvedValue([]);
    openOrdersMock.mockResolvedValue([]);
    fundingMock.mockResolvedValue({ rates: [], t_bill_rate: 0.041 });
    renderStrategies();

    expect(await screen.findByText("All cash. No spot holdings.")).toBeInTheDocument();
    expect(screen.getByText("No open orders.")).toBeInTheDocument();
    expect(screen.getByText(/no funding rates recorded yet/)).toBeInTheDocument();
    expect(screen.getByTestId("flat-options-state")).toBeInTheDocument();
    expect(screen.getByText(/Options flat: DVOL percentile below entry gate/)).toBeInTheDocument();
    expect(screen.getByText("No closed option cycles yet.")).toBeInTheDocument();
  });
});
