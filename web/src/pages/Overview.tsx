import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useMemo, useState } from "react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type {
  DecisionOut,
  PortfolioSeriesPointOut,
  StrategiesOut,
  StrategyOut,
  StrategyPositionOut,
} from "../api/client";
import { api } from "../api/client";
import { SubsidyStrip } from "../components/SubsidyStrip";
import { YieldSummaryCard } from "../components/YieldSummaryCard";
import { ChartTooltip } from "../components/primitives/ChartTooltip";
import { KpiCard } from "../components/primitives/KpiCard";
import { LimitGauge } from "../components/primitives/LimitGauge";
import { OptionPayoffStrip } from "../components/primitives/OptionPayoffStrip";
import { Sparkline } from "../components/primitives/Sparkline";
import { fmtQty } from "../lib/format";
import { countdown, timeAgo, usd } from "../lib/time";

const COMMAND_CSS = `
.seg {
  display: inline-flex;
  background: var(--bg-inset);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-sm);
  padding: 2px;
  gap: 2px;
}
.seg button {
  border: none;
  background: transparent;
  color: var(--text-secondary);
  font-family: var(--font-mono);
  font-size: 11px;
  padding: 3px 8px;
  border-radius: 3px;
  cursor: pointer;
}
.seg button.active {
  background: var(--bg-elevated);
  color: var(--text-primary);
  font-weight: 600;
}
.chart-frame {
  background: var(--bg-inset);
  border: 1px solid var(--border-subtle);
  border-radius: 6px;
  padding: 12px;
  min-width: 0;
}
.chart-legend {
  display: flex;
  gap: 16px;
  margin-top: 8px;
  font-size: 11px;
  color: var(--text-secondary);
  flex-wrap: wrap;
  align-items: center;
}
.swatch {
  width: 8px;
  height: 8px;
  border-radius: 2px;
  display: inline-block;
  margin-right: 5px;
}
.sleeve-card {
  width: 100%;
  background: var(--bg-elevated);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  padding: 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  cursor: pointer;
  transition: border-color 0.12s ease, background 0.12s ease;
  color: var(--text-primary);
  font: inherit;
  text-align: left;
}
.sleeve-card:hover {
  border-color: var(--border-strong);
  background: var(--bg-hover);
}
.sleeve-card__top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.sleeve-card__name {
  font-weight: 600;
  font-size: 13px;
  display: flex;
  align-items: center;
  gap: 6px;
}
.sleeve-card .mini-stat__k,
.sleeve-card .mini-stat__v { display: block; }
.sleeve-card__metrics {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
  padding: 6px 0;
  border-top: 1px solid var(--border-subtle);
  border-bottom: 1px solid var(--border-subtle);
}
.table-wrap { overflow-x: auto; }
table.blotter {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}
table.blotter th {
  font-size: 10px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: var(--text-muted);
  text-align: left;
  padding: 6px 8px;
  border-bottom: 1px solid var(--border-default);
  white-space: nowrap;
}
table.blotter th.num { text-align: right; }
table.blotter td {
  padding: 7px 8px;
  border-bottom: 1px solid var(--border-subtle);
  vertical-align: middle;
  white-space: nowrap;
}
table.blotter td.num { text-align: right; }
table.blotter tbody tr:hover { background: rgba(148, 163, 184, 0.04); }
.feed {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.feed__item {
  display: grid;
  grid-template-columns: 58px 54px 1fr;
  gap: 8px;
  align-items: baseline;
  font-size: 12px;
  padding-bottom: 6px;
  border-bottom: 1px solid var(--border-subtle);
}
.feed__item:last-child { border-bottom: none; padding-bottom: 0; }
.flat-option {
  background: var(--bg-inset);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  padding: 12px;
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--text-secondary);
  font-size: 12px;
}
.command-card--stretch { height: 100%; }
.command-positions { gap: 12px; }
.strategy-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.strategy-group__head {
  width: 100%;
  background: var(--bg-inset);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-sm);
  padding: 6px 10px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  cursor: pointer;
  color: var(--text-secondary);
  font-family: var(--font-sans);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.05em;
  text-transform: uppercase;
}
.strategy-group__head:hover {
  border-color: var(--border-default);
  color: var(--text-primary);
}
.strategy-group__title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.strategy-group__dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  display: inline-block;
}
.strategy-group__dot--active { background: var(--accent-gain); }
.strategy-group__dot--inactive { background: var(--text-muted); }
.strategy-group__body {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.strategy-group__empty {
  margin: 0;
  padding: 6px 8px;
  font-size: 12px;
  color: var(--text-muted);
}
`;

type ChartMode = "combined" | "sleeves" | "dd";
type ChartWindow = 30 | 90 | 0;

type ChartRow = {
  day: string;
  combined: number | null;
  spot: number | null;
  options: number | null;
  drawdown: number | null;
  btc: number | null;
  btcEth: number | null;
  coneP50: number | null;
  coneRange: [number, number] | null;
};

function numberOrNull(value: string | null): number | null {
  return value === null ? null : Number(value);
}

function pctFraction(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined) return "—";
  return `${(value * 100).toFixed(digits)}%`;
}

function signedPctFraction(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined) return "—";
  const pctValue = value * 100;
  return `${pctValue >= 0 ? "+" : ""}${pctValue.toFixed(digits)}%`;
}

function signedUsd(value: string | null | undefined): string {
  if (value === null || value === undefined) return "—";
  const amount = Number(value);
  return `${amount >= 0 ? "+" : ""}${usd(amount)}`;
}

function normalizedPercent(value: number | null | undefined): number {
  if (value === null || value === undefined) return 0;
  return Math.abs(value) <= 1 ? value * 100 : value;
}

function modeBadge(mode: "paper" | "live") {
  return <span className={`pill ${mode === "paper" ? "pill--paper" : "pill--live"}`}>{mode.toUpperCase()}</span>;
}

function regimeTone(regime: string | null | undefined): string {
  if (regime === "uptrend") return "pill--gain";
  if (regime === "downtrend") return "pill--loss";
  return "pill--warn";
}

function structureLabel(structure: string | null | undefined): string {
  if (!structure) return "CASH";
  if (structure === "trend" || structure === "spot") return "TREND ON";
  if (structure === "put_credit") return "PUT CREDIT";
  if (structure === "iron_condor") return "IRON CONDOR";
  if (structure === "cash") return "CASH";
  return structure.replaceAll("_", " ").toUpperCase();
}

function dvolText(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return (value <= 1 ? value * 100 : value).toFixed(1);
}

function percentileText(value: number | null | undefined): string {
  if (value === null || value === undefined) return "P—";
  return `P${Math.round(normalizedPercent(value))}`;
}

function filterSeries(series: PortfolioSeriesPointOut[], window: ChartWindow): PortfolioSeriesPointOut[] {
  if (window === 0 || series.length === 0) return series;
  const lastTime = Date.parse(`${series[series.length - 1].day}T00:00:00Z`);
  const cutoff = lastTime - (window - 1) * 24 * 3600_000;
  return series.filter((point) => Date.parse(`${point.day}T00:00:00Z`) >= cutoff);
}

function optionsDrawdownByDay(options: StrategyOut | undefined): ReadonlyMap<string, number> {
  const out = new Map<string, number>();
  if (!options) return out;
  const start = Number(options.starting_equity_usd);
  let peak = Number.isFinite(start) && start > 0 ? start : null;
  for (const point of options.series) {
    const equity = Number(point.equity_usd);
    if (!Number.isFinite(equity) || equity <= 0) continue;
    peak = peak === null ? equity : Math.max(peak, equity);
    out.set(point.day, (equity / peak - 1) * 100);
  }
  return out;
}

function chartRows(
  series: PortfolioSeriesPointOut[],
  optionsDrawdownByDay: ReadonlyMap<string, number>,
): ChartRow[] {
  return series.map((point) => {
    const p10 = numberOrNull(point.cone_p10_usd);
    const p90 = numberOrNull(point.cone_p90_usd);
    return {
      day: point.day,
      combined: numberOrNull(point.combined_equity_usd),
      spot: numberOrNull(point.spot_equity_usd),
      options: numberOrNull(point.options_equity_usd),
      drawdown: optionsDrawdownByDay.get(point.day) ?? null,
      btc: numberOrNull(point.btc_benchmark_usd),
      btcEth: numberOrNull(point.btc_eth_benchmark_usd),
      coneP50: numberOrNull(point.cone_p50_usd),
      coneRange: p10 !== null && p90 !== null ? [p10, p90] : null,
    };
  });
}

function moneyTick(value: number): string {
  return `$${(value / 1000).toFixed(1)}k`;
}

function allocationSegments(strategy: StrategyOut) {
  const spots = strategy.open_positions.filter((position) => position.kind === "spot");
  const sleeveEquity = Number(strategy.equity_usd ?? 0);
  const weights = { BTC: 0, ETH: 0 };
  for (const position of spots) {
    const asset = position.symbol.split("-")[0] as "BTC" | "ETH";
    const sleeveWeight =
      position.value_usd !== null && sleeveEquity > 0
        ? Number(position.value_usd) / sleeveEquity
        : (position.weight ?? 0);
    if (asset in weights) weights[asset] += sleeveWeight;
  }
  const cash = Math.max(0, 1 - weights.BTC - weights.ETH);
  return [
    { label: "BTC", fraction: weights.BTC, color: "#38bdf8" },
    { label: "ETH", fraction: weights.ETH, color: "#0ea5e9" },
    { label: "USD", fraction: cash, color: "#334155" },
  ];
}

function StrategyCard({
  strategy,
  onNavigate,
}: {
  strategy: StrategyOut;
  onNavigate?: (tab: "Strategies" | "Yield") => void;
}) {
  const isSpot = strategy.sleeve_type === "spot";
  const accent = isSpot ? "var(--accent-spot)" : "var(--accent-options)";
  const label = isSpot ? "Core Spot" : "VRP Options";
  const currentWeight = strategy.current_weight ?? strategy.target_weight;
  const tpProgress = normalizedPercent(
    strategy.open_positions.find((position) => position.kind === "option_cycle")?.tp_progress_pct,
  );

  return (
    <button type="button" className="sleeve-card" onClick={() => onNavigate?.("Strategies")}>
      <span className="sleeve-card__top">
        <span className="sleeve-card__name">
          <span className="swatch" style={{ background: accent }} />
          {label} · {strategy.id}
        </span>
        {modeBadge(strategy.mode)}
      </span>
      <span className="sleeve-card__metrics">
        <span>
          <span className="mini-stat__k">Equity</span>
          <span className="mini-stat__v">{usd(strategy.equity_usd)}</span>
        </span>
        <span>
          <span className="mini-stat__k">Return</span>
          <span className={`mini-stat__v ${Number(strategy.return_pct ?? 0) >= 0 ? "gain" : "loss"}`}>
            {signedPctFraction(strategy.return_pct)}
          </span>
        </span>
        <span>
          <span className="mini-stat__k">Weight</span>
          <span className="mini-stat__v">
            {pctFraction(currentWeight)} <span className="dim">/{Math.round(strategy.target_weight * 100)}</span>
          </span>
        </span>
      </span>
      {isSpot ? (
        <>
          <span className="bar" aria-label="BTC ETH USD allocation">
            {allocationSegments(strategy).map((segment) => (
              <span
                key={segment.label}
                className="bar__seg"
                title={`${segment.label} ${(segment.fraction * 100).toFixed(0)}%`}
                style={{ width: `${segment.fraction * 100}%`, background: segment.color }}
              />
            ))}
          </span>
          <span className="kpi__sub">
            <span className="mono">
              {allocationSegments(strategy)
                .map((segment) => `${segment.label} ${(segment.fraction * 100).toFixed(0)}%`)
                .join(" · ")}
            </span>
            <span className="gain mono">
              {(strategy.gate.regime ?? "MIXED").toUpperCase()} {strategy.gate.rules_positive ?? "—"}/9
            </span>
          </span>
        </>
      ) : (
        <>
          <span style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <span className="pill pill--opt">{structureLabel(strategy.gate.active_structure)}</span>
            <span className={`pill ${strategy.gate.dvol_gate_passed ? "pill--gain" : "pill--warn"}`}>
              DVOL {dvolText(strategy.gate.dvol)} {strategy.gate.dvol_gate_passed ? "✓" : "✕"}
            </span>
            <span className={`pill ${strategy.gate.dvol_gate_passed ? "pill--gain" : "pill--warn"}`}>
              {percentileText(strategy.gate.dvol_pct)} {strategy.gate.dvol_gate_passed ? "✓" : "✕"}
            </span>
            {strategy.open_positions[0]?.dte_days !== null && strategy.open_positions[0]?.dte_days !== undefined ? (
              <span className="pill">{strategy.open_positions[0].dte_days} DTE</span>
            ) : null}
          </span>
          <LimitGauge
            label="50% TP Target Progress"
            valueText={`${tpProgress.toFixed(0)}%`}
            pct={tpProgress}
            fillColor="var(--accent-gain)"
          />
        </>
      )}
    </button>
  );
}

function PositionRows({ positions }: { positions: StrategyPositionOut[] }) {
  if (positions.length === 0) {
    return (
      <tr>
        <td colSpan={7} className="muted">
          No open spot positions.
        </td>
      </tr>
    );
  }
  return (
    <>
      {positions.map((position) => (
        <tr key={position.symbol}>
          <td><strong>{position.symbol}</strong></td>
          <td><span className="pill">SPOT</span></td>
          <td className="num mono">{fmtQty(position.quantity)}</td>
          <td className="num mono">{usd(position.entry_price)}</td>
          <td className="num mono">{usd(position.mark_price)}</td>
          <td className="num mono dim">{position.stop_price ? usd(position.stop_price) : "—"}</td>
          <td className={`num mono ${Number(position.unrealized_pnl_usd ?? 0) >= 0 ? "gain" : "loss"}`}>
            {signedUsd(position.unrealized_pnl_usd)}
          </td>
        </tr>
      ))}
    </>
  );
}

function normalizedOptionPosition(position: StrategyPositionOut): StrategyPositionOut {
  return {
    ...position,
    tp_progress_pct:
      position.tp_progress_pct === null || position.tp_progress_pct === undefined
        ? null
        : normalizedPercent(position.tp_progress_pct),
    max_risk_pct:
      position.max_risk_pct === null || position.max_risk_pct === undefined
        ? null
        : normalizedPercent(position.max_risk_pct),
  };
}

function flatOptionsReason(options: StrategyOut | undefined): string {
  if (!options) return "Options strategy data unavailable.";
  if (options.gate.quit_dd_breached) return "Options flat: Davey quit-point drawdown is breached.";
  if (!options.gate.allowed_now) {
    return options.gate.note
      ? `Options flat: ${options.gate.note}`
      : "Options flat: regime / DVOL gate is closed.";
  }
  return "Options flat: no active defined-risk cycle is open.";
}

function cycleBadge(decision: DecisionOut): string {
  return decision.cycle === "daily" ? "DAILY" : "5m";
}

function StrategyGroup({
  label,
  count,
  tone,
  open,
  onToggle,
  emptyText,
  children,
}: {
  label: string;
  count: number;
  tone: "active" | "inactive";
  open: boolean;
  onToggle: () => void;
  emptyText: string;
  children: ReactNode;
}) {
  return (
    <div className="strategy-group">
      <button
        type="button"
        className="strategy-group__head"
        aria-expanded={open}
        onClick={onToggle}
      >
        <span className="strategy-group__title">
          <span className={`strategy-group__dot strategy-group__dot--${tone}`} />
          <span>{label}</span>
          <span className="mono dim">({count})</span>
        </span>
        <span className="mono dim">{open ? "▾" : "▸"}</span>
      </button>
      {open ? (
        <div className="strategy-group__body">
          {count === 0 ? <p className="strategy-group__empty">{emptyText}</p> : children}
        </div>
      ) : null}
    </div>
  );
}

export function Overview({ onNavigate }: { onNavigate?: (tab: "Strategies" | "Yield") => void }) {
  const [chartMode, setChartMode] = useState<ChartMode>("combined");
  const [chartWindow, setChartWindow] = useState<ChartWindow>(90);
  const [activeOpen, setActiveOpen] = useState(true);
  const [inactiveOpen, setInactiveOpen] = useState(false);
  const status = useQuery({ queryKey: ["status"], queryFn: api.status, refetchInterval: 30_000 });
  const strategiesQuery = useQuery({ queryKey: ["strategies"], queryFn: api.strategies, refetchInterval: 30_000 });
  const recent = useQuery({
    queryKey: ["decisions", "command", 6],
    queryFn: () => api.decisions({ limit: 6 }),
  });
  const subsidy = useQuery({ queryKey: ["subsidy"], queryFn: api.subsidy, refetchInterval: 15_000 });
  const yieldSummary = useQuery({
    queryKey: ["yield-summary"],
    queryFn: () =>
      typeof api.yieldSummary === "function"
        ? api.yieldSummary()
        : Promise.resolve({ configured: false, reachable: false }),
    refetchInterval: 60_000,
    retry: false,
    enabled: typeof api.yieldSummary === "function",
  });

  const rows = useMemo(() => {
    const strategiesData = strategiesQuery.data;
    const portfolioSeries = strategiesData?.portfolio.series ?? [];
    const optionsStrategy = strategiesData?.strategies.find((strategy) => strategy.sleeve_type === "options");
    return chartRows(
      filterSeries(portfolioSeries, chartWindow),
      optionsDrawdownByDay(optionsStrategy),
    );
  }, [strategiesQuery.data, chartWindow]);

  if (status.isLoading || strategiesQuery.isLoading) return <p>Loading…</p>;
  if (status.isError || !status.data) return <p>Could not load status.</p>;
  if (strategiesQuery.isError || !strategiesQuery.data) return <p>Could not load strategies.</p>;

  const data: StrategiesOut = strategiesQuery.data;
  const portfolio = data.portfolio;
  const spot = data.strategies.find((strategy) => strategy.sleeve_type === "spot");
  const options = data.strategies.find((strategy) => strategy.sleeve_type === "options");
  const equitySeries = portfolio.series.slice(-30).map((point) => Number(point.combined_equity_usd));
  const spotWeight = portfolio.actual_weights[spot?.id ?? "regime_composite"] ?? spot?.current_weight ?? 0;
  const optionsWeight = portfolio.actual_weights[options?.id ?? "vrp_regime_options"] ?? options?.current_weight ?? 0;
  const incubationPct = normalizedPercent(portfolio.incubation.progress_pct);
  const incubationState =
    portfolio.incubation.status === "ready" ? "READY" : portfolio.in_incubation_cone === true ? "IN CONE" : "WATCH";
  const spotDrawdownPct = -Math.abs(status.data.drawdown);
  const spotHaltPct = -Math.abs(status.data.halt_at);
  const spotHaltBreached = status.data.halted || status.data.drawdown >= status.data.halt_at;
  const openSpotPositions = (spot?.open_positions ?? []).filter((position) => position.kind === "spot");
  const optionCycle = (options?.open_positions ?? []).find((position) => position.kind === "option_cycle");
  const activeStrategies = data.strategies.filter((strategy) =>
    strategy.sleeve_type === "spot"
      ? !status.data.halted
      : !strategy.gate.quit_dd_breached,
  );
  const inactiveStrategies = data.strategies.filter((strategy) =>
    strategy.sleeve_type === "spot"
      ? status.data.halted
      : strategy.gate.quit_dd_breached,
  );
  const subsidyActive = subsidy.data?.status === "active";
  const activeCount = activeStrategies.length + (subsidyActive ? 1 : 0);
  const inactiveCount = inactiveStrategies.length + (subsidyActive ? 0 : 1);
  const lastDecisions = recent.data ?? [];
  const now = new Date();

  return (
    <>
      <style>{COMMAND_CSS}</style>
      <div className="kpi-grid">
        <KpiCard
          label="80/20 Portfolio Equity"
          value={usd(portfolio.combined_equity_usd ?? status.data.equity_usd)}
          delta={signedPctFraction(portfolio.return_pct)}
          badge={modeBadge(portfolio.mode)}
          footer={
            <>
              <span>Start {usd(portfolio.starting_equity_usd)} · 30d</span>
              <Sparkline values={equitySeries} label="30d portfolio equity sparkline" />
            </>
          }
        />

        <KpiCard
          label="Allocation & Drift"
          value={
            <>
              {pctFraction(spotWeight)} / {pctFraction(optionsWeight)}
            </>
          }
          delta={`${Math.round((portfolio.target_weights[spot?.id ?? "regime_composite"] ?? 0.8) * 100)} / ${Math.round(
            (portfolio.target_weights[options?.id ?? "vrp_regime_options"] ?? 0.2) * 100,
          )}`}
          deltaTone="muted"
          footer={
            <>
              <span>
                Drift <strong className="mono">±{(portfolio.max_drift_pct * 100).toFixed(1)}%</strong>
              </span>
              <span>
                Monthly rebal in <strong className="mono">{portfolio.days_until_rebalance}d</strong>
              </span>
            </>
          }
        >
          <div className="bar" title={`Spot ${pctFraction(spotWeight)} / Options ${pctFraction(optionsWeight)}`}>
            <div className="bar__seg" style={{ width: `${spotWeight * 100}%`, background: "var(--accent-spot)" }} />
            <div className="bar__seg" style={{ width: `${optionsWeight * 100}%`, background: "var(--accent-options)" }} />
          </div>
        </KpiCard>

        <KpiCard
          label="Regime & Gates"
          value={
            <>
              {spot?.gate.rules_positive ?? "—"} <span className="muted" style={{ fontSize: 13 }}>/ 9 rules</span>
            </>
          }
          delta={`DVOL ${dvolText(options?.gate.dvol)}`}
          deltaTone="muted"
          badge={
            <span className={`pill ${regimeTone(spot?.gate.regime)}`}>
              {(spot?.gate.regime ?? "MIXED").toUpperCase()}
            </span>
          }
          footer={
            <>
              <span>Spot: <strong className="gain">{structureLabel(spot?.gate.active_structure)}</strong></span>
              <span>Opt: <strong style={{ color: "var(--accent-options)" }}>{structureLabel(options?.gate.active_structure)}</strong></span>
            </>
          }
        />

        <section className="card card--compact">
          <div className="card__head">
            <span className="card__label">Guardrails &amp; Headroom</span>
            <span className={`pill ${spotHaltBreached ? "pill--loss" : "pill--gain"}`}>
              {spotHaltBreached ? "HALT" : "SAFE"}
            </span>
          </div>
          <LimitGauge
            label="Spot DD"
            valueText={`${pctFraction(spotDrawdownPct)} / ${pctFraction(spotHaltPct)}`}
            pct={status.data.halt_at === 0 ? 0 : Math.abs(status.data.drawdown / status.data.halt_at) * 100}
            fillColor="var(--accent-spot)"
            tickPct={100}
          />
          <LimitGauge
            label="Options Quit"
            valueText={`${pctFraction(options?.drawdown_pct)} / -8.6%`}
            pct={Math.abs((options?.drawdown_pct ?? 0) / -0.086) * 100}
            fillColor="var(--accent-options)"
            tickPct={100}
          />
        </section>

        <KpiCard
          label="8-Week Incubation"
          value={
            <>
              Day {portfolio.incubation.days_elapsed} <span className="muted" style={{ fontSize: 13 }}>/ {portfolio.incubation.target_days}</span>
            </>
          }
          delta={`${incubationPct.toFixed(0)}%`}
          deltaTone="muted"
          badge={<span className={`pill ${incubationState === "READY" || incubationState === "IN CONE" ? "pill--gain" : "pill--warn"}`}>{incubationState}</span>}
          footer={
            <>
              <span>
                {portfolio.in_incubation_cone === null
                  ? "Awaiting P10–P90 history"
                  : portfolio.in_incubation_cone === false
                    ? "Outside P10–P90 band"
                    : "Inside P10–P90 band"}
              </span>
              <span className="mono">{Math.max(0, portfolio.incubation.target_days - portfolio.incubation.days_elapsed)}d left</span>
            </>
          }
        >
          <div
            className="bar"
            role="progressbar"
            aria-label="8-week incubation progress"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={incubationPct}
          >
            <div className="bar__seg" style={{ width: `${incubationPct}%`, background: "var(--accent-gain)" }} />
          </div>
        </KpiCard>
      </div>

      <div className="grid-12">
        <section className="card col-8">
          <div className="card__head">
            <div>
              <div className="card__title">Portfolio Performance &amp; Davey Incubation Cone</div>
              <div className="dim" style={{ fontSize: 11 }}>
                Monthly-rebalanced 80/20 equity vs. BTC benchmarks and validated P10–P90 expectation cone
              </div>
            </div>
            <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
              <div className="seg" aria-label="Chart mode">
                {([
                  ["combined", "Combined 80/20"],
                  ["sleeves", "By Sleeve"],
                  ["dd", "Underwater DD"],
                ] as const).map(([mode, label]) => (
                  <button
                    key={mode}
                    type="button"
                    className={chartMode === mode ? "active" : ""}
                    onClick={() => setChartMode(mode)}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <div className="seg" aria-label="Chart window">
                {([30, 90, 0] as const).map((window) => (
                  <button
                    key={window}
                    type="button"
                    className={chartWindow === window ? "active" : ""}
                    onClick={() => setChartWindow(window)}
                  >
                    {window === 0 ? "ALL" : `${window}D`}
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="chart-frame">
            {rows.length === 0 ? (
              <p className="muted">No portfolio history yet.</p>
            ) : (
              <ResponsiveContainer width="100%" height={280}>
                <ComposedChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: 8 }}>
                  <defs>
                    <linearGradient id="equityGradient" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#38bdf8" stopOpacity={0.28} />
                      <stop offset="100%" stopColor="#38bdf8" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid stroke="rgba(148,163,184,0.09)" strokeDasharray="3 3" />
                  <XAxis dataKey="day" tick={{ fontSize: 11 }} minTickGap={28} />
                  <YAxis
                    tick={{ fontSize: 11 }}
                    width={70}
                    domain={chartMode === "dd" ? [-10, 0] : ["auto", "auto"]}
                    tickFormatter={(value: number) => (chartMode === "dd" ? `${value.toFixed(0)}%` : moneyTick(value))}
                  />
                  <Tooltip content={<ChartTooltip />} />
                  {chartMode === "combined" ? (
                    <>
                      <Area
                        type="monotone"
                        dataKey="coneRange"
                        name="Davey MC P10–P90"
                        stroke="rgba(56,189,248,0.22)"
                        strokeDasharray="4 4"
                        fill="rgba(56,189,248,0.09)"
                        dot={false}
                        activeDot={false}
                        isAnimationActive={false}
                      />
                      <Line
                        type="monotone"
                        dataKey="coneP50"
                        name="Davey MC P50"
                        stroke="rgba(148,163,184,0.45)"
                        strokeWidth={1.2}
                        strokeDasharray="4 4"
                        dot={false}
                        isAnimationActive={false}
                      />
                      <Area
                        type="monotone"
                        dataKey="combined"
                        name="80/20 Portfolio"
                        stroke="#38bdf8"
                        strokeWidth={2.4}
                        fill="url(#equityGradient)"
                        dot={false}
                        isAnimationActive={false}
                      />
                      <Line
                        type="monotone"
                        dataKey="btc"
                        name="BTC Buy & Hold"
                        stroke="#f59e0b"
                        strokeWidth={1.4}
                        strokeDasharray="3 3"
                        dot={false}
                        opacity={0.75}
                        isAnimationActive={false}
                      />
                      <Line
                        type="monotone"
                        dataKey="btcEth"
                        name="BTC+ETH Buy & Hold"
                        stroke="#10b981"
                        strokeWidth={1.2}
                        strokeDasharray="3 3"
                        dot={false}
                        opacity={0.65}
                        isAnimationActive={false}
                      />
                    </>
                  ) : chartMode === "sleeves" ? (
                    <>
                      <Line type="monotone" dataKey="spot" name="Core Spot" stroke="#38bdf8" strokeWidth={2.2} dot={false} isAnimationActive={false} />
                      <Line type="monotone" dataKey="options" name="VRP Options" stroke="#a78bfa" strokeWidth={2.2} dot={false} isAnimationActive={false} />
                    </>
                  ) : (
                    <>
                      <ReferenceLine
                        y={-8.6}
                        stroke="#f43f5e"
                        strokeDasharray="5 4"
                        label={{ value: "Options Davey Quit -8.6%", position: "insideTopRight", fill: "#f43f5e", fontSize: 10 }}
                      />
                      <Area type="monotone" dataKey="drawdown" name="Underwater DD" stroke="#f43f5e" strokeWidth={2} fill="rgba(244,63,94,0.16)" dot={false} isAnimationActive={false} />
                    </>
                  )}
                </ComposedChart>
              </ResponsiveContainer>
            )}
            <div className="chart-legend">
              {chartMode === "combined" ? (
                <>
                  <span><span className="swatch" style={{ background: "#38bdf8" }} />80/20 Portfolio ({usd(portfolio.combined_equity_usd)})</span>
                  <span><span className="swatch" style={{ background: "rgba(56,189,248,0.4)" }} />Davey MC P10–P90 Cone</span>
                  <span><span className="swatch" style={{ background: "#f59e0b" }} />BTC Buy &amp; Hold</span>
                </>
              ) : chartMode === "sleeves" ? (
                <>
                  <span><span className="swatch" style={{ background: "#38bdf8" }} />Core Spot</span>
                  <span><span className="swatch" style={{ background: "#a78bfa" }} />VRP Options</span>
                </>
              ) : (
                <span><span className="swatch" style={{ background: "#f43f5e" }} />Options underwater drawdown vs quit line</span>
              )}
              <span style={{ marginLeft: "auto" }} className="mono dim">
                Active corr {portfolio.active_correlation_ref >= 0 ? "+" : ""}{portfolio.active_correlation_ref.toFixed(2)} · 180d DD95 {pctFraction(portfolio.cone_dd95_ref)}
              </span>
            </div>
          </div>
        </section>

        <section className="card col-4">
          <div className="card__head">
            <span className="card__title">Strategies</span>
            <span className="dim mono" style={{ fontSize: 11 }}>80 / 20 target</span>
          </div>
          <StrategyGroup
            label="Active"
            count={activeCount}
            tone="active"
            open={activeOpen}
            onToggle={() => setActiveOpen((value) => !value)}
            emptyText="No active strategies."
          >
            {activeStrategies.map((strategy) => (
              <StrategyCard key={strategy.id} strategy={strategy} onNavigate={onNavigate} />
            ))}
            {subsidyActive ? <SubsidyStrip subsidy={subsidy.data} defaultExpanded={false} /> : null}
          </StrategyGroup>
          <StrategyGroup
            label="Inactive"
            count={inactiveCount}
            tone="inactive"
            open={inactiveOpen}
            onToggle={() => setInactiveOpen((value) => !value)}
            emptyText="No inactive strategies."
          >
            {inactiveStrategies.map((strategy) => (
              <StrategyCard key={strategy.id} strategy={strategy} onNavigate={onNavigate} />
            ))}
            {!subsidyActive ? <SubsidyStrip subsidy={subsidy.data} defaultExpanded={false} /> : null}
          </StrategyGroup>
        </section>
      </div>

      <div className="grid-12">
        <section className="card col-7 command-positions">
          <div className="card__head">
            <span className="card__title">Open Positions &amp; Active Option Structure</span>
            <span className="dim mono" style={{ fontSize: 11 }}>
              {openSpotPositions.length} spot · {optionCycle ? 1 : 0} options cycle
            </span>
          </div>
          <div className="table-wrap">
            <table className="blotter">
              <thead>
                <tr>
                  <th>Asset</th>
                  <th>Sleeve</th>
                  <th className="num">Size</th>
                  <th className="num">Avg Entry</th>
                  <th className="num">Mark</th>
                  <th className="num">Stop</th>
                  <th className="num">Unrl PnL</th>
                </tr>
              </thead>
              <tbody>
                <PositionRows positions={openSpotPositions} />
              </tbody>
            </table>
          </div>
          {optionCycle ? (
            <OptionPayoffStrip position={normalizedOptionPosition(optionCycle)} />
          ) : (
            <div className="flat-option">
              <span className="pill pill--opt">OPTIONS FLAT</span>
              <span>{flatOptionsReason(options)}</span>
            </div>
          )}
        </section>

        <section className="card col-5 command-card--stretch">
          <div className="card__head">
            <span className="card__title">Recent Cycle Decisions</span>
            <span className="dim mono" style={{ fontSize: 11 }}>
              Next daily {countdown(status.data.next_daily_decision_at, now)}
            </span>
          </div>
          {recent.isError ? (
            <p className="muted">Could not load decisions.</p>
          ) : lastDecisions.length === 0 ? (
            <p className="muted">No decisions recorded yet.</p>
          ) : (
            <ul className="feed">
              {lastDecisions.slice(0, 6).map((decision) => (
                <li className="feed__item" key={decision.id}>
                  <span className="mono dim">{timeAgo(decision.ran_at, now)}</span>
                  <span className={`pill ${decision.cycle === "daily" ? "pill--gain" : ""}`}>{cycleBadge(decision)}</span>
                  <span>{decision.reason}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <YieldSummaryCard summary={yieldSummary.data} onNavigate={onNavigate} />
    </>
  );
}
