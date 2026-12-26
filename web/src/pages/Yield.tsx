import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import {
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api, type YieldJson } from "../api/client";
import { ChartTooltip } from "../components/primitives/ChartTooltip";
import { KpiCard } from "../components/primitives/KpiCard";
import { LimitGauge } from "../components/primitives/LimitGauge";

const PORTFOLIOS = [
  "mode_a_5k",
  "mode_b_trend_5k",
  "mode_b_trend_and_tvl_5k",
  "usdc_only_5k",
  "spot_hodl_5k",
] as const;

const YIELD_STRATEGIES = PORTFOLIOS.filter((id) => id !== "spot_hodl_5k");

const PORTFOLIO_LABELS: Record<string, string> = {
  mode_a_5k: "Mode A Yield",
  mode_b_trend_5k: "Mode B Trend",
  mode_b_trend_and_tvl_5k: "Mode B Trend+TVL",
  usdc_only_5k: "USDC Only",
  spot_hodl_5k: "Spot HODL",
};

const PORTFOLIO_COLORS: Record<string, string> = {
  mode_a_5k: "#2dd4bf",
  mode_b_trend_5k: "#a78bfa",
  mode_b_trend_and_tvl_5k: "#10b981",
  usdc_only_5k: "#94a3b8",
  spot_hodl_5k: "#f59e0b",
};

type ChartMode = "nav" | "alpha";
type ChartWindow = "30D" | "90D" | "ALL";
type VenueTab = "holdings" | "scan" | "scaling";
type LedgerTab = "trades" | "briefing";

interface ScorecardRow {
  id: string;
  label: string;
  started: string;
  valueUsd: number;
  todayUsd: number;
  totalPnlUsd: number;
  totalReturnPct: number;
  extraVsHodlUsd: number | null;
  maxDrawdownPct: number;
  moves: number;
  feesUsd: number;
}

function isObject(value: unknown): value is YieldJson {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function asNumber(value: unknown): number | undefined {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  if (typeof value === "string" && value.trim() !== "") {
    const parsed = Number(value);
    if (Number.isFinite(parsed)) return parsed;
  }
  return undefined;
}

function asString(value: unknown): string | undefined {
  if (typeof value === "string" && value.trim() !== "") return value;
  if (typeof value === "number" && Number.isFinite(value)) return String(value);
  return undefined;
}

function numberAt(row: YieldJson | undefined, keys: string[], fallback = 0): number {
  if (!row) return fallback;
  for (const key of keys) {
    const value = asNumber(row[key]);
    if (value !== undefined) return value;
  }
  return fallback;
}

function stringAt(row: YieldJson | undefined, keys: string[], fallback = ""): string {
  if (!row) return fallback;
  for (const key of keys) {
    const value = asString(row[key]);
    if (value !== undefined) return value;
  }
  return fallback;
}

function objectAt(row: YieldJson | undefined, keys: string[]): YieldJson | undefined {
  if (!row) return undefined;
  for (const key of keys) {
    const value = row[key];
    if (isObject(value)) return value;
  }
  return undefined;
}

function rowsFrom(value: unknown): YieldJson[] {
  if (Array.isArray(value)) return value.filter(isObject);
  if (!isObject(value)) return [];
  for (const key of ["rows", "items", "data", "results", "rankings", "holdings", "trades", "series", "points"]) {
    const nested = rowsFrom(value[key]);
    if (nested.length > 0) return nested;
  }
  return Object.values(value).flatMap((entry) => (Array.isArray(entry) ? entry.filter(isObject) : []));
}

function keyedRowsFrom(value: unknown, keyName: string): YieldJson[] {
  if (Array.isArray(value)) return value.filter(isObject);
  if (!isObject(value)) return [];
  const keyed = Object.entries(value).flatMap(([key, entry]) =>
    Array.isArray(entry) ? entry.filter(isObject).map((row) => ({ ...row, [keyName]: key })) : [],
  );
  return keyed.length > 0 ? keyed : rowsFrom(value);
}

function firstNumberAt(row: YieldJson | undefined, keys: string[]): number | undefined {
  if (!row) return undefined;
  for (const key of keys) {
    const value = asNumber(row[key]);
    if (value !== undefined) return value;
  }
  return undefined;
}

function keyCount(value: unknown): number | undefined {
  if (isObject(value)) return Object.keys(value).length;
  if (Array.isArray(value)) return value.length;
  return undefined;
}

function stringsFrom(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value
    .map((entry) => {
      if (typeof entry === "string") return entry;
      if (isObject(entry)) return stringAt(entry, ["text", "message", "title", "date"]);
      return undefined;
    })
    .filter((entry): entry is string => Boolean(entry));
}

function money(value: number, signed = false, digits = 2): string {
  const prefix = value < 0 ? "-" : value > 0 && signed ? "+" : "";
  return `${prefix}$${Math.abs(value).toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}`;
}

function signedMoney(value: number): string {
  if (value < 0) return `-$${Math.abs(value).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  return `+$${value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function pct(value: number, digits = 1, signed = true): string {
  const sign = value > 0 && signed ? "+" : "";
  return `${sign}${(value * 100).toFixed(digits)}%`;
}

function compactUsd(value: number): string {
  if (Math.abs(value) >= 1_000_000_000) return `$${(value / 1_000_000_000).toFixed(1)}B`;
  if (Math.abs(value) >= 1_000_000) return `$${(value / 1_000_000).toFixed(1)}M`;
  return money(value, false, 0);
}

function portfolioLabel(id: string, explicit?: string): string {
  return explicit || PORTFOLIO_LABELS[id] || id.replaceAll("_", " ");
}

function normalizeScorecard(summary: YieldJson | undefined): ScorecardRow[] {
  const briefing = objectAt(summary, ["briefing"]);
  const rows = rowsFrom(
    summary?.scorecard ?? briefing?.scorecard ?? briefing?.portfolios ?? summary?.portfolios,
  );
  return rows.map((row) => {
    const id = stringAt(row, ["portfolio", "id", "key", "name"], "unknown");
    const valueUsd = numberAt(row, ["value_usd", "now_worth_usd", "current_value_usd", "equity_usd"]);
    const totalPnlUsd = numberAt(row, ["total_pnl_usd", "pnl_usd", "total_return_usd"], valueUsd - 5000);
    return {
      id,
      label: portfolioLabel(id, stringAt(row, ["label", "display_name"])),
      started: firstNumberAt(row, ["starting"]) !== undefined
        ? money(numberAt(row, ["starting"]))
        : stringAt(row, ["started", "started_at", "start_date", "date"], "—").slice(0, 10),
      valueUsd,
      todayUsd: numberAt(row, ["today_change_usd", "today_usd", "daily_pnl_usd", "today_pnl_usd"]),
      totalPnlUsd,
      totalReturnPct: numberAt(row, ["total_return_pct", "return_pct"], totalPnlUsd / 5000),
      extraVsHodlUsd: asNumber(row.extra_vs_hodl_usd) ?? asNumber(row.alpha_vs_hodl_usd) ?? null,
      maxDrawdownPct: numberAt(row, ["max_drawdown_pct", "max_dd_pct", "max_drawdown"]),
      moves: numberAt(row, ["moves", "moves_count", "trade_count", "trades"]),
      feesUsd: numberAt(row, ["fees_usd", "fees"]),
    };
  }).sort((a, b) => {
    const aIndex = PORTFOLIOS.indexOf(a.id as (typeof PORTFOLIOS)[number]);
    const bIndex = PORTFOLIOS.indexOf(b.id as (typeof PORTFOLIOS)[number]);
    return (aIndex === -1 ? 99 : aIndex) - (bIndex === -1 ? 99 : bIndex);
  });
}

function normalizeNav(data: unknown): YieldJson[] {
  const rows = rowsFrom(data);
  const longRows = rows.filter((row) => stringAt(row, ["portfolio_id", "portfolio"]) !== "");
  if (longRows.length === 0) return rows.map((row) => ({ ...row }));

  const byDay = new Map<string, YieldJson>();
  for (const row of longRows) {
    const day = stringAt(row, ["date", "day", "time"]).slice(0, 10);
    const portfolio = stringAt(row, ["portfolio_id", "portfolio"]);
    if (!day || !portfolio) continue;
    const point: YieldJson = byDay.get(day) ?? { day };
    point[portfolio] = numberAt(row, ["nav", "nav_usd", "value_usd", "equity_usd"]);
    const alpha = asNumber(row.yield_alpha_usd) ?? asNumber(row.alpha_usd) ?? asNumber(row.extra_vs_hodl_usd);
    if (alpha !== undefined) point[`${portfolio}_alpha_usd`] = alpha;
    byDay.set(day, point);
  }

  return [...byDay.values()]
    .sort((a, b) => stringAt(a, ["day"]).localeCompare(stringAt(b, ["day"])))
    .map((point) => {
      const hodlNav = navValue(point, "spot_hodl_5k");
      const normalized = { ...point };
      for (const portfolio of YIELD_STRATEGIES) {
        const key = `${portfolio}_alpha_usd`;
        if (normalized[key] === undefined) normalized[key] = navValue(point, portfolio) - hodlNav;
      }
      return normalized;
    });
}

function navValue(row: YieldJson, portfolio: string): number {
  const direct = asNumber(row[portfolio]);
  if (direct !== undefined) return direct;
  const nested = objectAt(row, ["portfolios", "nav", "values"]);
  return asNumber(nested?.[portfolio]) ?? 0;
}

function alphaValue(row: YieldJson, portfolio: string): number {
  const alpha = objectAt(row, ["yield_alpha_usd", "alpha_usd", "yield_alpha"]);
  const nested = asNumber(alpha?.[portfolio]);
  if (nested !== undefined) return nested;
  return asNumber(row[`${portfolio}_alpha_usd`]) ?? 0;
}

function normalizeDateRows(data: unknown): string[] {
  if (isObject(data) && Array.isArray(data.dates)) {
    return data.dates.filter((entry): entry is string => typeof entry === "string").sort().reverse();
  }
  if (Array.isArray(data)) {
    return data
      .map((entry) => (typeof entry === "string" ? entry : isObject(entry) ? stringAt(entry, ["date", "day"]) : ""))
      .filter(Boolean)
      .sort()
      .reverse();
  }
  return rowsFrom(data)
    .map((row) => stringAt(row, ["date", "day"]))
    .filter(Boolean)
    .sort()
    .reverse();
}

function briefingMarkdown(data: unknown): string {
  if (typeof data === "string") return data;
  if (isObject(data)) return stringAt(data, ["markdown", "content", "body", "text"], "No briefing content.");
  return "No briefing content.";
}

function tone(value: number): string {
  return value < 0 ? "loss" : "gain";
}

function tvlDrawdown(row: YieldJson | undefined): number {
  const rawDrawdown = asNumber(row?.drawdown_pct);
  if (rawDrawdown !== undefined) return rawDrawdown > 0 ? -rawDrawdown : rawDrawdown;
  const explicit = firstNumberAt(row, ["vs_peak_pct", "current_vs_peak_pct", "vs_peak"]);
  if (explicit !== undefined) return explicit;
  const current = firstNumberAt(row, ["combined_tvl_usd", "current_usd"]);
  const peak = firstNumberAt(row, ["peak_60d_usd", "peak_usd"]);
  return current !== undefined && peak ? current / peak - 1 : 0;
}

function scalingFriction(row: YieldJson, dayN: number): { value: number; cumulative: boolean; annualized: number | undefined } {
  const annualized = firstNumberAt(row, ["annualized_friction_pct", "friction_pct"]);
  if (dayN > 0 && dayN < 7) {
    const cumulative = firstNumberAt(row, ["cumulative_friction_pct"]);
    if (cumulative !== undefined) return { value: cumulative, cumulative: true, annualized };
  }
  return { value: annualized ?? 0, cumulative: false, annualized };
}

function frictionTone(annualized: number | undefined): string {
  if (annualized === undefined) return "";
  return annualized < 0.005 ? "gain" : "warn";
}

function scalingSize(row: YieldJson): string {
  const capital = firstNumberAt(row, ["capital_usd"]);
  return capital !== undefined ? money(capital, false, 0) : stringAt(row, ["size", "portfolio_size"], "—");
}

function tradeTime(row: YieldJson): string {
  const raw = stringAt(row, ["time", "executed_at", "created_at", "day", "step_date"], "");
  if (!raw) return "—";
  return raw.includes("T") ? formatTime(raw) : raw;
}

function tradeVenue(row: YieldJson, action: string): string {
  const from = stringAt(row, ["from_venue", "from"]);
  const to = stringAt(row, ["to_venue", "to"]);
  if (!from && !to) return stringAt(row, ["venue"], "—");
  if (action.includes("ROTATE") && from && to) return `${from} -> ${to}`;
  if (action.includes("EXIT") || action.includes("RISK_OFF")) return from || to || "—";
  return to || from || "—";
}

function actionTone(action: string): string {
  if (action.includes("RISK_OFF") || action.includes("EMERGENCY")) return "pill--loss";
  if (action.includes("RISK_ON") || action.includes("ENTER")) return "pill--gain";
  return "pill--warn";
}

function formatTime(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toISOString().slice(11, 16);
}

function rowAsset(row: YieldJson, keys: string[]): string {
  return stringAt(row, keys, "—");
}

function rowPortfolio(row: YieldJson): string {
  return stringAt(row, ["portfolio_id", "portfolio", "portfolioId"]);
}

function copyText(text: string): void {
  if (navigator.clipboard?.writeText) {
    void navigator.clipboard.writeText(text).catch(() => legacyCopyText(text));
    return;
  }
  legacyCopyText(text);
}

function legacyCopyText(text: string): void {
  const textarea = document.createElement("textarea");
  textarea.value = text;
  textarea.style.position = "fixed";
  textarea.style.opacity = "0";
  document.body.appendChild(textarea);
  textarea.focus();
  textarea.select();
  try {
    document.execCommand("copy");
  } finally {
    textarea.remove();
  }
}

function StateCard({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="card yield-state-card">
      <div className="card__title">{title}</div>
      {children}
    </section>
  );
}

function RadarRow({ asset, row }: { asset: "ETH" | "SOL"; row: YieldJson | undefined }) {
  const spot = numberAt(row, ["spot_price", "spot", "price", "spot_usd"]);
  const sma = numberAt(row, ["sma50", "sma_50", "sma"]);
  const distance = numberAt(row, ["pct_from_sma", "distance_pct", "vs_sma_pct"], sma ? spot / sma - 1 : 0);
  const daysBelow = numberAt(row, ["days_below_sma", "days_below"]);
  const status = stringAt(row, ["status"], daysBelow > 0 ? "brake" : Math.abs(distance) <= 0.02 ? "near" : "clear").toLowerCase();
  const hasLiveFlags = row?.trend_brake_active !== undefined || row?.near_trigger !== undefined;
  const brake = row?.trend_brake_active === true || (!hasLiveFlags && (status.includes("brake") || daysBelow > 0));
  const near = !brake && (row?.near_trigger === true || (!hasLiveFlags && status.includes("near")));
  const pillClass = brake ? "pill--loss" : near ? "pill--warn" : "pill--gain";
  const label = brake ? "BRAKE ACTIVE" : near ? "NEAR ±2%" : "CLEAR";
  return (
    <div className="radar-row" data-testid={`${asset.toLowerCase()}-radar-row`}>
      <div className="kpi__sub">
        <strong>{asset} vs 50d SMA</strong>
        <span className={`pill ${pillClass}`}>{label} · {pct(distance)}</span>
      </div>
      <div className="kpi__sub mono">
        <span>Spot ${spot.toLocaleString("en-US", { maximumFractionDigits: 2 })}</span>
        <span className="dim">SMA50 ${sma.toLocaleString("en-US", { maximumFractionDigits: 2 })} · {daysBelow}d below</span>
      </div>
    </div>
  );
}

export function Yield() {
  const [chartMode, setChartMode] = useState<ChartMode>("nav");
  const [chartWindow, setChartWindow] = useState<ChartWindow>("30D");
  const [venueTab, setVenueTab] = useState<VenueTab>("holdings");
  const [ledgerTab, setLedgerTab] = useState<LedgerTab>("trades");
  const [selectedPortfolio, setSelectedPortfolio] = useState<string | null>(null);
  const [selectedDate, setSelectedDate] = useState<string>("");

  const summaryQuery = useQuery({
    queryKey: ["yield-summary"],
    queryFn: api.yieldSummary,
    refetchInterval: 60_000,
    retry: false,
  });
  const summary = summaryQuery.data;
  const configured = summary?.configured === true;
  const reachable = configured && summary?.reachable === true;
  const briefing = objectAt(summary, ["briefing"]);
  const scan = objectAt(summary, ["scan"]);
  const health = objectAt(summary, ["health"]);

  const navQuery = useQuery({
    queryKey: ["yield-nav", chartWindow],
    queryFn: () => api.yieldNav(chartWindow),
    enabled: reachable,
    retry: false,
  });
  const tradesQuery = useQuery({
    queryKey: ["yield-trades"],
    queryFn: api.yieldTrades,
    enabled: reachable,
    retry: false,
  });
  const briefingsQuery = useQuery({
    queryKey: ["yield-briefings"],
    queryFn: api.yieldBriefings,
    enabled: reachable,
    retry: false,
  });

  const briefingDates = useMemo(() => normalizeDateRows(briefingsQuery.data), [briefingsQuery.data]);
  useEffect(() => {
    if (!selectedDate && briefingDates.length > 0) setSelectedDate(briefingDates[0]);
  }, [briefingDates, selectedDate]);

  const briefingDocQuery = useQuery({
    queryKey: ["yield-briefing", selectedDate],
    queryFn: () => api.yieldBriefing(selectedDate),
    enabled: reachable && selectedDate !== "",
    retry: false,
  });

  const scorecard = useMemo(() => normalizeScorecard(summary), [summary]);
  const navRows = useMemo(() => normalizeNav(navQuery.data), [navQuery.data]);
  const holdings = useMemo(
    () => keyedRowsFrom(briefing?.holdings ?? summary?.holdings, "portfolio_id"),
    [briefing, summary],
  );
  const scanRows = useMemo(
    () => keyedRowsFrom(briefing?.scan_top ?? scan?.rankings ?? briefing?.scan_rankings, "sleeve"),
    [briefing, scan],
  );
  const scalingRows = useMemo(() => rowsFrom(briefing?.scaling), [briefing]);
  const tradeRows = useMemo(() => rowsFrom(tradesQuery.data), [tradesQuery.data]);
  const alerts = useMemo(() => stringsFrom(briefing?.alerts), [briefing]);

  const filteredHoldings = useMemo(
    () => holdings.filter((row) => !selectedPortfolio || rowPortfolio(row) === selectedPortfolio),
    [holdings, selectedPortfolio],
  );
  const filteredTrades = useMemo(
    () => tradeRows.filter((row) => !selectedPortfolio || rowPortfolio(row) === selectedPortfolio),
    [tradeRows, selectedPortfolio],
  );

  const chartRows = useMemo(() => {
    const windowRows = chartWindow === "30D" ? navRows.slice(-30) : chartWindow === "90D" ? navRows.slice(-90) : navRows;
    return windowRows.map((row) => {
      const point: Record<string, number | string> = {
        day: stringAt(row, ["day", "date", "time"], "").slice(0, 10),
      };
      for (const portfolio of PORTFOLIOS) {
        point[portfolio] = chartMode === "nav" ? navValue(row, portfolio) : alphaValue(row, portfolio);
      }
      return point;
    });
  }, [chartMode, chartWindow, navRows]);

  if (summaryQuery.isLoading) {
    return <StateCard title="Yield Harvester · DeFi Paper Trial"><span className="muted">Loading yield ledger…</span></StateCard>;
  }

  if (!configured) {
    return (
      <StateCard title="Yield Harvester not configured">
        <div className="yield-setup">
          <span className="pill pill--defi">DEFI · PAPER</span>
          <p className="muted">TRADER_YIELD_HARVESTER_URL is not set. The Yield tab stays isolated and read-only until the Synology API URL is configured.</p>
          <div className="yield-env-row">
            <code>TRADER_YIELD_HARVESTER_URL=http://yield-harvester-api:8088</code>
            <button
              className="btn-ghost"
              type="button"
              onClick={() => copyText("TRADER_YIELD_HARVESTER_URL=http://yield-harvester-api:8088")}
            >
              Copy
            </button>
          </div>
        </div>
      </StateCard>
    );
  }

  if (!reachable) {
    return (
      <section className="card yield-state-card yield-state-card--offline">
        <div className="card__head">
          <span className="card__title">Yield Harvester offline</span>
          <span className="pill pill--loss">UNREACHABLE</span>
        </div>
        <p className="muted">{summary?.error || summaryQuery.error?.message || "The read-only yield API did not respond."}</p>
        <div>
          <button className="btn-ghost" type="button" onClick={() => void summaryQuery.refetch()}>
            Retry
          </button>
        </div>
      </section>
    );
  }

  if (!briefing) {
    return (
      <div className="yield-page">
        <section className="card yield-state-card">
          <div className="card__head">
            <span className="card__title">Paper ledger not initialized yet — run paper-init in yield-harvester-worker</span>
            <span className="pill pill--warn">WAITING</span>
          </div>
          <div className="yield-mini-grid">
            <div>
              <span className="card__label">Health</span>
              <div className="mono">{stringAt(health, ["status"], "unknown")}</div>
            </div>
            <div>
              <span className="card__label">Scan rows</span>
              <div className="mono">{rowsFrom(scan?.rankings).length}</div>
            </div>
          </div>
        </section>
      </div>
    );
  }

  const hodl = scorecard.find((row) => row.id === "spot_hodl_5k");
  const leading = [...scorecard].sort((a, b) => b.valueUsd - a.valueUsd)[0];
  const bestAlpha = scorecard
    .filter((row) => row.id !== "spot_hodl_5k" && row.extraVsHodlUsd !== null)
    .sort((a, b) => (b.extraVsHodlUsd ?? 0) - (a.extraVsHodlUsd ?? 0))[0];
  const readiness = objectAt(briefing, ["readiness", "phase2d_readiness", "gate"]);
  const daysCompleted = numberAt(readiness, ["days_completed", "completed_days"], 0);
  const daysRequired = Math.max(1, numberAt(readiness, ["days_required", "required_days"], 14));
  const readinessPct = (daysCompleted / daysRequired) * 100;
  const readinessPassed = readiness?.passed === true || daysCompleted >= daysRequired;
  const coinGrowth = objectAt(objectAt(briefing, ["coin_growth"]), ["mode_a_5k", "mode_a"]);
  const ethGrowth = numberAt(coinGrowth, ["eth_pct", "eth", "ETH", "eth_growth_pct"]);
  const solGrowth = numberAt(coinGrowth, ["sol_pct", "sol", "SOL", "sol_growth_pct"]);
  const dayN = numberAt(briefing, ["day_n"], 0);
  const friction = objectAt(briefing, ["friction", "costs"]);
  const directFrictionPct = firstNumberAt(friction, ["mode_a_annualized_pct", "mode_a_pct", "annualized_pct"]);
  const modeAScaling = rowsFrom(briefing.scaling).find((row) => stringAt(row, ["id", "portfolio", "portfolio_id"]) === "mode_a_5k");
  const scalingModeAFriction = modeAScaling ? scalingFriction(modeAScaling, dayN) : undefined;
  const frictionPct = directFrictionPct ?? scalingModeAFriction?.value ?? 0;
  const frictionIsCumulative = directFrictionPct === undefined && scalingModeAFriction?.cumulative === true;
  const frictionAnnualizedPct = directFrictionPct ?? scalingModeAFriction?.annualized;
  const crash = objectAt(briefing, ["crash_brake", "crash_radar", "radar"]);
  const radar = objectAt(briefing, ["radar"]);
  const tvl = objectAt(radar, ["defi_tvl"]) ?? objectAt(briefing, ["defi_tvl", "tvl", "macro_tvl"]);
  const tvlVsPeak = tvlDrawdown(tvl);
  const tvlTrigger = Math.abs(numberAt(tvl, ["trigger_pct", "stress_trigger_pct", "brake_trigger_pct"], -0.15));
  const macroStressFlag = tvl?.macro_stress_active;
  const tvlStress = typeof macroStressFlag === "boolean" ? macroStressFlag : Math.abs(Math.min(0, tvlVsPeak)) >= tvlTrigger;
  const tvlPct = Math.min(100, (Math.abs(Math.min(0, tvlVsPeak)) / tvlTrigger) * 100);
  const scanBlocks = objectAt(briefing, ["scan_blocks", "safety_gate_blocks"]);
  const blocksObject = objectAt(scanBlocks, ["counts"]) ?? scanBlocks;
  const blockEntries = Object.entries(blocksObject ?? {});
  const activeBlocks = blockEntries.filter(([, value]) => value === true || (asNumber(value) ?? 0) > 0);
  const isFresh = briefing.fresh === true || briefing.data_fresh === true || health?.data_fresh === true || health?.stale === false;
  const lastRun = objectAt(health, ["last_scheduled_run"]);
  const lastSnapshot = stringAt(lastRun, ["finished_at_utc"]) || stringAt(health, ["last_snapshot_at", "updated_at", "generated_at"], "");
  const runSourcesOk = keyCount(lastRun?.source_counts);
  const runSourcesFailed = keyCount(lastRun?.failures) ?? 0;
  const sourcesOk = runSourcesOk ?? numberAt(health, ["sources_ok"], 0);
  const sourcesTotal = lastRun ? sourcesOk + runSourcesFailed : numberAt(health, ["sources_total"], sourcesOk);

  return (
    <div className="yield-page">
      <div className="card card--compact yield-header">
        <div className="yield-header__left">
          <span className="card__title">Yield Harvester · DeFi Paper Trial</span>
          <span className="pill pill--defi">DEFI · PAPER (5 PORTFOLIOS)</span>
          <span className={`pill ${isFresh ? "pill--gain" : "pill--warn"}`}>{isFresh ? "FRESH" : "STALE"} · {stringAt(briefing, ["date"], "—")}</span>
          <span className="dim mono yield-header__subtitle">Isolated DeFi ledger · Separate from Trader 80/20</span>
        </div>
        <div className="mono dim yield-header__meta">
          Last snapshot: {lastSnapshot ? `${formatTime(lastSnapshot)} UTC` : "—"} · {sourcesOk}/{sourcesTotal} sources ok
        </div>
      </div>

      {alerts.length > 0 ? (
        <div className="alert-bar" role="alert">
          <span className="pill pill--warn">ALERT ({alerts.length})</span>
          <span>{alerts[0]}</span>
        </div>
      ) : null}

      <div className="kpi-grid-4">
        <KpiCard
          label="Leading $5k Strategy"
          badge={<span className="pill pill--defi">{leading?.label ?? "—"}</span>}
          value={money(leading?.valueUsd ?? 0)}
          delta={pct(leading?.totalReturnPct ?? 0)}
          footer={
            <>
              <span>vs Spot HODL <strong className="mono">{money(hodl?.valueUsd ?? 0)}</strong></span>
              <span className={`mono ${tone((leading?.valueUsd ?? 0) - (hodl?.valueUsd ?? 0))}`}>{signedMoney((leading?.valueUsd ?? 0) - (hodl?.valueUsd ?? 0))}</span>
            </>
          }
        />
        <KpiCard
          label="Best Yield Alpha vs HODL"
          badge={<span className="pill pill--gain">NET OF FEES</span>}
          value={signedMoney(bestAlpha?.extraVsHodlUsd ?? 0)}
          delta={pct((bestAlpha?.extraVsHodlUsd ?? 0) / 5000, 2, false)}
          deltaTone="muted"
          footer={
            <>
              <span>Mode A friction <strong className={`mono ${frictionTone(frictionAnnualizedPct)}`}>{pct(frictionPct, 2, false)}{frictionIsCumulative ? " so far" : "/yr"}</strong></span>
              <span className="dim">Target &lt; 0.50%</span>
            </>
          }
        />
        <KpiCard
          label="Mode A Native Coin Growth"
          badge={<span className={`pill ${ethGrowth >= 0 && solGrowth >= 0 ? "pill--gain" : "pill--warn"}`}>{ethGrowth >= 0 && solGrowth >= 0 ? "POSITIVE" : "MIXED"}</span>}
          value={<span>ETH <span className={tone(ethGrowth)}>{pct(ethGrowth, 2)}</span></span>}
          delta={`SOL ${pct(solGrowth, 2)}`}
          footer={
            <>
              <span>Unit growth vs Day 0 HODL</span>
              <span className="mono dim">{numberAt(coinGrowth, ["venue_count", "venues"], 0)} venues</span>
            </>
          }
        />
        <KpiCard
          label="Phase 2D Readiness Gate"
          badge={<span className={`pill ${readinessPassed ? "pill--gain" : "pill--warn"}`}>{readinessPassed ? "PASS" : "PENDING"}</span>}
          value={<span>Day {daysCompleted} <span className="muted yield-inline-small">/ {daysRequired}</span></span>}
          delta={`${Math.round(readinessPct)}%`}
          deltaTone="muted"
          footer={
            <>
              <span>Freezes: <strong className="mono gain">{numberAt(readiness, ["stale_freezes", "freezes"])}</strong> · Dups: <strong className="mono gain">{numberAt(readiness, ["duplicate_checks", "duplicates"])}</strong></span>
              <span className="mono">{Math.max(0, daysRequired - daysCompleted)}d left</span>
            </>
          }
        >
          <LimitGauge label="Readiness" valueText={`${daysCompleted}/${daysRequired}`} pct={readinessPct} fillColor="var(--accent-yield)" />
        </KpiCard>
      </div>

      <div className="grid-12">
        <section className="card col-8">
          <div className="card__head">
            <div>
              <div className="card__title">All 5 Paper Portfolios in Concert</div>
              <div className="dim yield-card-subtitle">Side-by-side $5,000 paper NAV curves & net yield alpha vs. Spot HODL benchmark</div>
            </div>
            <div className="yield-chart-controls">
              <div className="seg" aria-label="Chart mode">
                <button type="button" className={chartMode === "nav" ? "active" : ""} onClick={() => setChartMode("nav")}>All 5 NAV</button>
                <button type="button" className={chartMode === "alpha" ? "active" : ""} onClick={() => setChartMode("alpha")}>Yield Alpha ($)</button>
              </div>
              <div className="seg" aria-label="Chart window">
                {(["30D", "90D", "ALL"] as const).map((windowName) => (
                  <button key={windowName} type="button" className={chartWindow === windowName ? "active" : ""} onClick={() => setChartWindow(windowName)}>{windowName}</button>
                ))}
              </div>
            </div>
          </div>
          <div className="yield-chart-panel">
            <ResponsiveContainer width="100%" height={260}>
              <ComposedChart data={chartRows} margin={{ top: 12, right: 14, bottom: 4, left: 4 }}>
                <CartesianGrid stroke="rgba(148,163,184,0.09)" strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="day" tick={{ fill: "var(--text-muted)", fontSize: 10 }} tickLine={false} axisLine={false} minTickGap={28} />
                <YAxis tick={{ fill: "var(--text-muted)", fontSize: 10 }} tickLine={false} axisLine={false} width={58} domain={["auto", "auto"]} tickFormatter={(value: number) => chartMode === "nav" ? `$${Math.round(value).toLocaleString("en-US")}` : signedMoney(value)} />
                <Tooltip content={<ChartTooltip />} />
                {chartMode === "alpha" ? <ReferenceLine y={0} stroke="var(--text-muted)" strokeDasharray="4 3" /> : null}
                {(chartMode === "nav" ? PORTFOLIOS : YIELD_STRATEGIES).map((portfolio) => (
                  <Line
                    key={portfolio}
                    type="monotone"
                    dataKey={portfolio}
                    name={PORTFOLIO_LABELS[portfolio]}
                    stroke={PORTFOLIO_COLORS[portfolio]}
                    strokeWidth={portfolio === "mode_a_5k" ? 2.4 : 1.8}
                    strokeDasharray={portfolio === "spot_hodl_5k" ? "4 3" : undefined}
                    dot={false}
                    connectNulls
                  />
                ))}
              </ComposedChart>
            </ResponsiveContainer>
            <div className="yield-legend">
              {(chartMode === "nav" ? PORTFOLIOS : YIELD_STRATEGIES).map((portfolio) => (
                <span key={portfolio}><span className="swatch" style={{ background: PORTFOLIO_COLORS[portfolio] }} />{PORTFOLIO_LABELS[portfolio]}</span>
              ))}
            </div>
          </div>
        </section>

        <section className="card col-4">
          <div className="card__head">
            <span className="card__title">Crash-Brake Radar & Safety Gates</span>
            <span className={`pill ${activeBlocks.length > 0 ? "pill--warn" : "pill--gain"}`}>{activeBlocks.length > 0 ? `${activeBlocks.length} WATCH` : "CLEAR"}</span>
          </div>
          <RadarRow asset="ETH" row={objectAt(crash, ["eth", "ETH"])} />
          <RadarRow asset="SOL" row={objectAt(crash, ["sol", "SOL"])} />
          <LimitGauge
            label="Combined DeFi TVL (60d Peak)"
            valueText={`${pct(tvlVsPeak)} / ${pct(-tvlTrigger, 0, false)} trigger`}
            pct={tvlPct}
            fillColor={tvlStress ? "var(--accent-loss)" : "var(--accent-warn)"}
            tickPct={100}
          />
          <div className="yield-blocks">
            <span className="card__label">Active Safety Gate Blocks</span>
            <div className="yield-block-list">
              {activeBlocks.length > 0 ? activeBlocks.map(([name, value]) => (
                <span className="pill pill--warn" key={name}>{name}{asNumber(value) ? ` · ${asNumber(value)}` : ""}</span>
              )) : <span className="pill pill--gain">NO ACTIVE BLOCKS</span>}
            </div>
          </div>
        </section>
      </div>

      <section className="card col-12">
        <div className="card__head">
          <div>
            <div className="card__title">$5,000 Paper Scorecard</div>
            <div className="dim yield-card-subtitle">Click a portfolio row to filter holdings and trades; click again for all portfolios in concert</div>
          </div>
          <button type="button" className={`pill ${selectedPortfolio ? "" : "pill--defi"}`} onClick={() => setSelectedPortfolio(null)}>All Portfolios</button>
        </div>
        <div className="table-wrap">
          <table className="blotter yield-scorecard-table" data-testid="yield-scorecard">
            <thead>
              <tr>
                <th>Portfolio</th>
                <th>Started</th>
                <th className="num">Now Worth</th>
                <th className="num">Today</th>
                <th className="num">Total PnL</th>
                <th className="num">Extra vs HODL</th>
                <th className="num">Max DD</th>
                <th className="num">Moves</th>
                <th className="num">Fees</th>
              </tr>
            </thead>
            <tbody>
              {scorecard.map((row) => (
                <tr key={row.id} className={selectedPortfolio === row.id ? "selected" : ""} onClick={() => setSelectedPortfolio(selectedPortfolio === row.id ? null : row.id)}>
                  <td><span className="pill pill--defi">{row.label}</span></td>
                  <td className="mono">{row.started}</td>
                  <td className="num">{money(row.valueUsd)}</td>
                  <td className={`num ${tone(row.todayUsd)}`}>{signedMoney(row.todayUsd)}</td>
                  <td className={`num ${tone(row.totalPnlUsd)}`}>{signedMoney(row.totalPnlUsd)}</td>
                  <td className={`num ${tone(row.extraVsHodlUsd ?? 0)}`}>{row.extraVsHodlUsd === null ? "—" : signedMoney(row.extraVsHodlUsd)}</td>
                  <td className="num">{pct(row.maxDrawdownPct)}</td>
                  <td className="num">{row.moves}</td>
                  <td className="num">{money(row.feesUsd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <div className="grid-12">
        <section className="card col-7">
          <div className="card__head">
            <span className="card__title">Venues & Scaling</span>
            <div className="seg" aria-label="Venue panels">
              <button type="button" className={venueTab === "holdings" ? "active" : ""} onClick={() => setVenueTab("holdings")}>Holdings</button>
              <button type="button" className={venueTab === "scan" ? "active" : ""} onClick={() => setVenueTab("scan")}>Top Ranked Scan</button>
              <button type="button" className={venueTab === "scaling" ? "active" : ""} onClick={() => setVenueTab("scaling")}>Scaling $1k/$5k/$10k</button>
            </div>
          </div>
          {venueTab === "holdings" ? (
            <div className="table-wrap">
              <table className="blotter" data-testid="yield-holdings-table">
                <thead><tr><th>Portfolio</th><th>Sleeve</th><th>Venue</th><th>Protocol / Chain</th><th>Asset</th><th className="num">Value</th><th className="num">Live APY</th><th className="num">Days Held</th></tr></thead>
                <tbody>
                  {filteredHoldings.map((row, index) => (
                    <tr key={`${rowPortfolio(row)}-${stringAt(row, ["asset"])}-${index}`}>
                      <td><span className="pill pill--defi">{portfolioLabel(rowPortfolio(row))}</span></td>
                      <td>{rowAsset(row, ["sleeve"])}</td>
                      <td>{rowAsset(row, ["venue"])}</td>
                      <td>{rowAsset(row, ["protocol"])} / {rowAsset(row, ["chain", "chain_id"])}</td>
                      <td className="mono">{rowAsset(row, ["asset", "asset_symbol", "pool", "symbol"])}</td>
                      <td className="num">{money(numberAt(row, ["value_usd", "value"]))}</td>
                      <td className="num gain">{pct(numberAt(row, ["live_apy", "latest_apy", "apy"]), 1, false)}</td>
                      <td className="num">{numberAt(row, ["days_held", "days"])}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : venueTab === "scan" ? (
            <div className="table-wrap">
              <table className="blotter" data-testid="yield-scan-table">
                <thead><tr><th>Sleeve</th><th>Venue</th><th>Pool</th><th className="num">Score APY</th><th className="num">Live APY</th><th className="num">TVL</th><th className="num">Gas</th><th>Oracle</th></tr></thead>
                <tbody>
                  {scanRows.map((row, index) => {
                    const protocol = stringAt(row, ["protocol"]);
                    const asset = stringAt(row, ["asset_symbol", "pool", "asset", "symbol"]);
                    const pool = protocol && asset ? `${protocol} / ${asset}` : asset || protocol || "—";
                    const oracle = stringAt(row, ["oracle_status", "oracle"], "live");
                    return (
                    <tr key={`${stringAt(row, ["sleeve"])}-${stringAt(row, ["venue", "name"])}-${pool}-${index}`}>
                      <td>{rowAsset(row, ["sleeve"])}</td>
                      <td>{rowAsset(row, ["venue", "name"])}</td>
                      <td className="mono">{pool}</td>
                      <td className="num gain">{pct(numberAt(row, ["score_apy"]), 1, false)}</td>
                      <td className="num">{pct(numberAt(row, ["live_apy", "latest_apy", "apy"]), 1, false)}</td>
                      <td className="num">{compactUsd(numberAt(row, ["tvl_usd", "tvl"]))}</td>
                      <td className="num">{money(numberAt(row, ["gas_usd", "gas"]))}</td>
                      <td><span className={`pill ${oracle === "live" ? "pill--gain" : "pill--warn"}`}>{oracle}</span></td>
                    </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="table-wrap">
              <table className="blotter" data-testid="yield-scaling-table">
                <thead><tr><th>Size</th><th className="num">Now Worth</th><th className="num">Annualized Friction</th><th>L1 Pendle</th><th>Note</th></tr></thead>
                <tbody>
                  {scalingRows.map((row, index) => {
                    const friction = scalingFriction(row, dayN);
                    const nowWorth = firstNumberAt(row, ["value_usd", "now_worth_usd"]);
                    return (
                    <tr key={stringAt(row, ["id", "capital_usd", "size", "portfolio_size"], String(index))}>
                      <td className="mono">{scalingSize(row)}</td>
                      <td className="num">{nowWorth === undefined ? "—" : money(nowWorth)}</td>
                      <td className={`num ${frictionTone(friction.annualized)}`}>{pct(friction.value, 2, false)}{friction.cumulative ? " so far" : "/yr"}</td>
                      <td><span className={`pill ${row.l1_pendle_active === true ? "pill--gain" : "pill--warn"}`}>{row.l1_pendle_active === true ? "ACTIVE" : "OFF"}</span></td>
                      <td className="muted">{rowAsset(row, ["note", "detail"])}</td>
                    </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="card col-5">
          <div className="card__head">
            <span className="card__title">Rotations & Briefings</span>
            <div className="seg" aria-label="Ledger panels">
              <button type="button" className={ledgerTab === "trades" ? "active" : ""} onClick={() => setLedgerTab("trades")}>Trade Blotter</button>
              <button type="button" className={ledgerTab === "briefing" ? "active" : ""} onClick={() => setLedgerTab("briefing")}>Briefing (MD)</button>
            </div>
          </div>
          {ledgerTab === "trades" ? (
            <div className="table-wrap">
              <table className="blotter" data-testid="yield-trades-table">
                <thead><tr><th>Time</th><th>Portfolio</th><th>Action</th><th>Venue / Asset</th><th className="num">Amount</th><th className="num">Cost</th><th>Reason</th></tr></thead>
                <tbody>
                  {filteredTrades.map((row, index) => {
                    const action = stringAt(row, ["action", "kind"], "ENTER").toUpperCase();
                    const amountUsd = firstNumberAt(row, ["amount_usd"]);
                    const venue = tradeVenue(row, action);
                    return (
                      <tr key={`${stringAt(row, ["time", "executed_at", "day", "step_date"])}-${index}`}>
                        <td className="mono">{tradeTime(row)}</td>
                        <td>{portfolioLabel(rowPortfolio(row))}</td>
                        <td><span className={`pill ${actionTone(action)}`}>{action}</span></td>
                        <td>{venue} / <span className="mono">{rowAsset(row, ["sleeve", "asset", "symbol", "pool"])}</span></td>
                        <td className="num">{amountUsd === undefined ? stringAt(row, ["amount", "quantity"], "—") : money(amountUsd)}</td>
                        <td className="num">{money(numberAt(row, ["cost_usd", "value_usd", "notional_usd"]))}</td>
                        <td className="muted">{rowAsset(row, ["reason"])}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="yield-briefing-panel">
              <label className="card__label" htmlFor="yield-briefing-date">Briefing date</label>
              <select id="yield-briefing-date" className="yield-date-select" value={selectedDate} onChange={(event) => setSelectedDate(event.target.value)}>
                {briefingDates.map((date) => <option key={date} value={date}>{date}</option>)}
              </select>
              <div className="briefing-md" data-testid="briefing-markdown">
                {briefingDocQuery.isLoading ? "Loading briefing…" : briefingMarkdown(briefingDocQuery.data)}
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
