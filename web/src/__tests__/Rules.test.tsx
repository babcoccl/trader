import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Rules } from "../pages/Rules";
import { makeOptionsStrategy, makeRulesOut, makeStrategiesOut } from "./fixtures";

vi.mock("../api/client", () => ({
  api: {
    rules: vi.fn(),
    strategies: vi.fn(),
  },
}));

const { api } = await import("../api/client");
const rulesMock = vi.mocked(api.rules);
const strategiesMock = vi.mocked(api.strategies);

function renderRules() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <Rules />
    </QueryClientProvider>,
  );
}

function mockBase() {
  rulesMock.mockResolvedValue(makeRulesOut());
  strategiesMock.mockResolvedValue(makeStrategiesOut());
}

afterEach(() => vi.restoreAllMocks());

describe("Rules", () => {
  it("renders a 9-cell heat matrix per asset with on/off classes", async () => {
    mockBase();
    const { container } = renderRules();

    expect(await screen.findByText("Regime & 9-Rule Visual Heat Matrix")).toBeInTheDocument();
    expect(screen.getByText("BTC-USD · 9-Rule Trend Matrix")).toBeInTheDocument();
    expect(screen.getByText("ETH-USD · 9-Rule Trend Matrix")).toBeInTheDocument();

    const cells = container.querySelectorAll(".rule-cell");
    expect(cells).toHaveLength(18);
    expect(container.querySelectorAll(".rule-cell--on")).toHaveLength(4);
    expect(container.querySelectorAll(".rule-cell--off")).toHaveLength(12);
    expect(container.querySelectorAll(".rule-cell--missing")).toHaveLength(2);
    for (const label of ["SMA 50", "SMA 100", "SMA 200", "MOM 30", "MOM 90", "MOM 180", "BRK 20", "BRK 55", "BRK 100"]) {
      expect(screen.getAllByText(label)).toHaveLength(2);
    }
    expect(screen.getAllByText("MIXED · 2 / 9 ON")).toHaveLength(2);
    expect(screen.getAllByText("Exact rule levels")).toHaveLength(2);
  });

  it("renders DVOL gate gauges with 45% and 50th percentile threshold ticks", async () => {
    mockBase();
    renderRules();

    expect(await screen.findByText("VRP Options Volatility Gate")).toBeInTheDocument();
    const dvolGauge = screen.getByRole("progressbar", { name: "DVOL >= 45%" });
    const percentileGauge = screen.getByRole("progressbar", { name: "365d Percentile >= 50th" });
    expect(Number(dvolGauge.getAttribute("aria-valuenow"))).toBeCloseTo(54.2, 1);
    expect(Number(percentileGauge.getAttribute("aria-valuenow"))).toBeCloseTo(68, 1);
    expect(screen.getByText("54.2% ✓")).toBeInTheDocument();
    expect(screen.getByText("68th ✓")).toBeInTheDocument();
    expect(screen.getByText("UP→Put Credit · MIX→Condor · DN→Cash")).toBeInTheDocument();
    expect(screen.getByText("SAFE")).toBeInTheDocument();

    const ticks = screen.getAllByTestId("gauge-tick").map((tick) => tick.getAttribute("style"));
    expect(ticks.some((style) => style?.includes("left: 45%"))).toBe(true);
    expect(ticks.some((style) => style?.includes("left: 50%"))).toBe(true);
  });

  it("marks a closed volatility gate and Davey quit breach", async () => {
    rulesMock.mockResolvedValue(makeRulesOut());
    strategiesMock.mockResolvedValue(
      makeStrategiesOut({
        strategies: [
          makeStrategiesOut().strategies[0],
          makeOptionsStrategy({
            gate: {
              ...makeOptionsStrategy().gate,
              dvol: 0.39,
              dvol_pct: 0.41,
              dvol_gate_passed: false,
              quit_dd_breached: true,
            },
          }),
        ],
      }),
    );
    renderRules();

    expect(await screen.findByText("CLOSED")).toBeInTheDocument();
    expect(screen.getByText("39.0% ✕")).toBeInTheDocument();
    expect(screen.getByText("41th ✕")).toBeInTheDocument();
    expect(screen.getByText("BREACHED")).toBeInTheDocument();
  });

  it("does not claim the Davey quit-point is safe before any options mark", async () => {
    rulesMock.mockResolvedValue(makeRulesOut());
    strategiesMock.mockResolvedValue(
      makeStrategiesOut({
        strategies: [
          makeStrategiesOut().strategies[0],
          makeOptionsStrategy({ drawdown_pct: null }),
        ],
      }),
    );
    renderRules();

    expect(await screen.findByText("NO DATA")).toBeInTheDocument();
    expect(screen.queryByText("SAFE")).not.toBeInTheDocument();
  });

  it("keeps the compact five-minute check and fixed settings surfaces", async () => {
    mockBase();
    renderRules();

    expect(await screen.findByText("Five-Minute Check")).toBeInTheDocument();
    expect(screen.getAllByText("54,000")).toHaveLength(2);
    expect(screen.getByText("Fixed Settings")).toBeInTheDocument();
    expect(screen.getByText("BTC-USD, ETH-USD")).toBeInTheDocument();
    expect(screen.getByText("40%")).toBeInTheDocument();
  });

  it("renders the empty state when no daily decision exists", async () => {
    const data = makeRulesOut();
    data.assets = data.assets.map((asset) => ({ ...asset, decided_at: null }));
    rulesMock.mockResolvedValue(data);
    strategiesMock.mockResolvedValue(makeStrategiesOut());
    renderRules();

    expect(await screen.findAllByText("No daily decision recorded yet.")).toHaveLength(2);
  });
});
