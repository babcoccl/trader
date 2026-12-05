import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import type { StrategiesOut } from "../api/client";
import { StatusStrip } from "../components/StatusStrip";
import { makeRulesOut, makeStatus } from "./fixtures";

vi.mock("../api/client", () => ({
  api: {
    status: vi.fn(),
    rules: vi.fn(),
    strategies: vi.fn(),
    login: vi.fn(),
  },
  ApiError: class ApiError extends Error {
    constructor(
      public status: number,
      message: string,
    ) {
      super(message);
    }
  },
}));

vi.mock("../pages/Overview", () => ({ Overview: () => <div>Command page</div> }));
vi.mock("../pages/Positions", () => ({ Positions: () => <div>Positions page</div> }));
vi.mock("../pages/Shadow", () => ({ Shadow: () => <div>Shadow page</div> }));
vi.mock("../pages/Approvals", () => ({ Approvals: () => <div>Approvals page</div> }));
vi.mock("../pages/Rules", () => ({ Rules: () => <div>Rules page</div> }));
vi.mock("../pages/Activity", () => ({ Activity: () => <div>Activity page</div> }));
vi.mock("../pages/Reports", () => ({ Reports: () => <div>Reports page</div> }));
vi.mock("../pages/Backtest", () => ({ Backtest: () => <div>Backtest page</div> }));
vi.mock("../pages/Controls", () => ({ Controls: () => <div>Controls page</div> }));

const { api } = await import("../api/client");
const statusMock = vi.mocked(api.status);
const rulesMock = vi.mocked(api.rules);
const strategiesMock = vi.mocked(api.strategies);

const strategiesFixture = {
  portfolio: {},
  strategies: [
    {
      sleeve_type: "options",
      gate: { dvol: 0.542, dvol_pct: 0.68 },
    },
  ],
} as unknown as StrategiesOut;

function renderStrip() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <StatusStrip />
    </QueryClientProvider>,
  );
}

function renderApp() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>,
  );
}

function latestEventSource() {
  const sources = (
    EventSource as unknown as {
      instances: { emit: (type: string, data: unknown) => void }[];
    }
  ).instances;
  return sources[sources.length - 1];
}

beforeEach(() => {
  const rules = makeRulesOut();
  statusMock.mockResolvedValue(makeStatus());
  rulesMock.mockResolvedValue({
    ...rules,
    assets: rules.assets.map((asset) => ({
      ...asset,
      regime: {
        trend: "uptrend",
        volatility: "normal",
        sideways: false,
        vol_percentile: 47,
        adx: 24.6,
        text: "uptrend",
      },
    })),
  });
  strategiesMock.mockResolvedValue(strategiesFixture);
});

afterEach(() => {
  document.documentElement.removeAttribute("data-mode");
  vi.clearAllMocks();
});

describe("TopBar safety chrome", () => {
  it("frames PAPER mode and sets the document mode attribute", async () => {
    renderStrip();
    expect(await screen.findByText("PAPER · SIMULATED")).toBeInTheDocument();
    expect(document.documentElement).toHaveAttribute("data-mode", "paper");
    expect(screen.getByText("RUNNING")).toBeInTheDocument();
    expect(screen.getByText(/UPTREND 2\/9/)).toBeInTheDocument();
    expect(screen.getByText(/54\.2 · P68/)).toBeInTheDocument();
  });

  it("frames LIVE mode as real capital", async () => {
    statusMock.mockResolvedValue(makeStatus({ mode: "live" }));
    renderStrip();
    expect(await screen.findByText("LIVE · REAL CAPITAL")).toBeInTheDocument();
    expect(document.documentElement).toHaveAttribute("data-mode", "live");
  });

  it("shows HALTED with the halt reason", async () => {
    statusMock.mockResolvedValue(
      makeStatus({ halted: true, halt_reason: "drawdown 36% >= 35%" }),
    );
    renderStrip();
    expect(await screen.findByText("HALTED")).toBeInTheDocument();
    expect(screen.getByText(/drawdown 36% >= 35%/)).toBeInTheDocument();
  });

  it("turns crimson and names the service with a heartbeat older than 5 minutes", async () => {
    statusMock.mockResolvedValue(
      makeStatus({
        services: [
          {
            name: "collector",
            status: "ok",
            last_heartbeat_at: new Date(Date.now() - 30 * 60_000).toISOString(),
          },
          {
            name: "engine",
            status: "ok",
            last_heartbeat_at: new Date(Date.now() - 5_000).toISOString(),
          },
        ],
      }),
    );
    renderStrip();
    expect(await screen.findByText("PROBLEM")).toBeInTheDocument();
    expect(screen.getByText(/collector heartbeat stale or failing/)).toBeInTheDocument();
    expect(document.querySelector(".chip--problem")).not.toBeNull();
  });

  it("transitions alarm to alarm_cleared by key", async () => {
    renderStrip();
    expect(await screen.findByText("RUNNING")).toBeInTheDocument();
    const source = latestEventSource();
    act(() => {
      source.emit("alarm", { key: "candle_stale:BTC-USD", message: "BTC stale" });
    });
    expect(await screen.findByText("PROBLEM")).toBeInTheDocument();
    expect(screen.getByText(/BTC stale/)).toBeInTheDocument();
    act(() => {
      source.emit("alarm_cleared", { key: "candle_stale:BTC-USD", message: "cleared" });
    });
    expect(await screen.findByText("RUNNING")).toBeInTheDocument();
    expect(screen.queryByText(/BTC stale/)).toBeNull();
  });

  it("keeps independent alarms open when only one alarm_cleared arrives", async () => {
    renderStrip();
    expect(await screen.findByText("RUNNING")).toBeInTheDocument();
    const source = latestEventSource();
    act(() => {
      source.emit("alarm", { key: "btc", message: "BTC stale" });
      source.emit("alarm", { key: "intraday", message: "No intraday" });
      source.emit("alarm_cleared", { key: "intraday", message: "cleared" });
    });
    expect(await screen.findByText("PROBLEM")).toBeInTheDocument();
    expect(screen.getByText(/BTC stale/)).toBeInTheDocument();
    expect(screen.queryByText(/No intraday/)).toBeNull();
  });

  it("renders the numeric Approvals badge in the grouped navigation", async () => {
    statusMock.mockResolvedValue(makeStatus({ pending_plans: 3 }));
    renderApp();
    const approvals = await screen.findByRole("button", { name: /Approvals/ });
    expect(within(approvals).getByText("3")).toHaveClass("nav__count");
    expect(screen.getByRole("button", { name: "Command" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Backtest Lab" })).toBeInTheDocument();
  });
});
