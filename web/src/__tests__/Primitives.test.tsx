import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { StrategyPositionOut } from "../api/client";
import { KpiCard } from "../components/primitives/KpiCard";
import { LimitGauge } from "../components/primitives/LimitGauge";
import { OptionPayoffStrip } from "../components/primitives/OptionPayoffStrip";
import { Sparkline } from "../components/primitives/Sparkline";

function optionPosition(overrides: Partial<StrategyPositionOut>): StrategyPositionOut {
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
    legs: [],
    credit_per_unit: 0.5,
    mtm_debit_per_unit: 0.16,
    max_risk_pct: 5,
    tp_target_pct: 50,
    tp_progress_pct: 68,
    opened_at: "2026-12-01T00:05:00Z",
    ...overrides,
  };
}

describe("visual primitives", () => {
  it("renders KpiCard with a tabular monospace value", () => {
    render(<KpiCard label="80/20 Portfolio Equity" value="$10,412" delta="+4.12%" />);
    expect(screen.getByText("80/20 Portfolio Equity")).toBeInTheDocument();
    expect(screen.getByText("$10,412")).toHaveClass("mono");
    expect(screen.getByText("+4.12%")).toHaveClass("gain");
  });

  it("renders LimitGauge with progressbar ARIA values and a threshold tick", () => {
    render(<LimitGauge label="DVOL Percentile" valueText="P68" pct={68} fillColor="var(--accent-options)" tickPct={45} />);
    const gauge = screen.getByRole("progressbar", { name: "DVOL Percentile" });
    expect(gauge).toHaveAttribute("aria-valuemin", "0");
    expect(gauge).toHaveAttribute("aria-valuemax", "100");
    expect(gauge).toHaveAttribute("aria-valuenow", "68");
    expect(screen.getByTestId("gauge-tick")).toHaveStyle({ left: "45%" });
  });

  it("renders an autoscaled Sparkline polyline", () => {
    const { container } = render(<Sparkline values={[4, 8, 3, 10, 12]} />);
    const polyline = container.querySelector("polyline");
    expect(polyline).not.toBeNull();
    expect(polyline?.getAttribute("points")?.split(" ")).toHaveLength(5);
    expect(polyline).toHaveAttribute("stroke", "var(--accent-gain)");
  });

  it("renders a two-leg put_credit payoff strip", () => {
    render(
      <OptionPayoffStrip
        position={optionPosition({
          legs: [
            { side: "put", is_short: false, strike: 86.5 },
            { side: "put", is_short: true, strike: 90.2 },
          ],
        })}
      />,
    );
    expect(screen.getByText(/10Δ LP/)).toBeInTheDocument();
    expect(screen.getByText(/20Δ SP/)).toBeInTheDocument();
    expect(screen.queryByText(/20Δ SC/)).toBeNull();
    expect(screen.getByText("Net Credit")).toBeInTheDocument();
    expect(screen.getByText("50% TP Progress")).toBeInTheDocument();
  });

  it("renders a four-leg iron_condor payoff strip", () => {
    render(
      <OptionPayoffStrip
        position={optionPosition({
          structure: "iron_condor",
          legs: [
            { side: "put", is_short: false, strike: 86 },
            { side: "put", is_short: true, strike: 90 },
            { side: "call", is_short: true, strike: 102 },
            { side: "call", is_short: false, strike: 106 },
          ],
        })}
      />,
    );
    expect(screen.getByText(/10Δ LP/)).toBeInTheDocument();
    expect(screen.getByText(/20Δ SP/)).toBeInTheDocument();
    expect(screen.getByText(/20Δ SC/)).toBeInTheDocument();
    expect(screen.getByText(/10Δ LC/)).toBeInTheDocument();
  });

  it("falls back gracefully when an option cycle has no legs", () => {
    render(<OptionPayoffStrip position={optionPosition({ legs: [] })} />);
    expect(screen.getByText(/No open defined-risk option cycle legs/)).toBeInTheDocument();
  });
});
