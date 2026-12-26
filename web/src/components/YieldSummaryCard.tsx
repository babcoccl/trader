import type { YieldJson, YieldSummaryOut } from "../api/client";

const PORTFOLIO_ORDER = [
  "mode_a_5k",
  "mode_b_trend_5k",
  "mode_b_trend_and_tvl_5k",
  "spot_hodl_5k",
  "usdc_only_5k",
] as const;

const PORTFOLIO_LABELS: Record<string, string> = {
  mode_a_5k: "Mode A",
  mode_b_trend_5k: "Mode B Trend",
  mode_b_trend_and_tvl_5k: "Mode B Trend+TVL",
  spot_hodl_5k: "Spot HODL",
  usdc_only_5k: "USDC Only",
};

const PORTFOLIO_COLORS: Record<string, string> = {
  mode_a_5k: "#2dd4bf",
  mode_b_trend_5k: "#a78bfa",
  mode_b_trend_and_tvl_5k: "#10b981",
  spot_hodl_5k: "#f59e0b",
  usdc_only_5k: "#94a3b8",
};

const YIELD_SUMMARY_CSS = `
.pf-strip {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 10px;
}
.pf-tile {
  background: var(--bg-elevated);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 5px;
  cursor: pointer;
  text-align: left;
  color: inherit;
  font: inherit;
  transition: border-color 0.12s ease, background 0.12s ease;
}
.pf-tile:hover {
  border-color: var(--border-strong);
  background: var(--bg-hover);
}
.pf-tile__name {
  font-size: 11px;
  font-weight: 600;
  color: var(--text-secondary);
  display: flex;
  align-items: center;
  gap: 5px;
}
.pf-tile__val {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-size: 16px;
  font-weight: 700;
}
.yield-summary-card__side,
.yield-summary-card__chips {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.yield-summary-card--offline {
  border-color: rgba(244, 63, 94, 0.45);
}
.yield-summary-card--offline .card__head {
  flex-wrap: nowrap;
}
.yield-summary-card__offline-label {
  display: flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
  white-space: nowrap;
}
.yield-summary-card__error {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  min-width: 0;
}
@media (max-width: 1120px) {
  .pf-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
`;

interface PortfolioTile {
  id: string;
  label: string;
  valueUsd: number;
  totalReturnPct: number;
  extraVsHodlUsd: number | null;
  maxDrawdownPct: number;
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

function objectAt(row: YieldJson | undefined, keys: string[]): YieldJson | undefined {
  if (!row) return undefined;
  for (const key of keys) {
    const value = row[key];
    if (isObject(value)) return value;
  }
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

function rowsFrom(value: unknown): YieldJson[] {
  if (Array.isArray(value)) return value.filter(isObject);
  if (!isObject(value)) return [];
  for (const key of ["scorecard", "portfolios", "rows", "items", "data", "results"]) {
    const nested = rowsFrom(value[key]);
    if (nested.length > 0) return nested;
  }
  return Object.values(value).flatMap((entry) => (Array.isArray(entry) ? entry.filter(isObject) : []));
}

function normalizePortfolioTiles(summary: YieldSummaryOut): PortfolioTile[] {
  const briefing = objectAt(summary, ["briefing"]);
  const rows = rowsFrom(summary.scorecard ?? briefing?.scorecard ?? briefing?.portfolios ?? summary.portfolios);
  return rows
    .map((row) => {
      const id = stringAt(row, ["portfolio", "portfolio_id", "id", "key", "name"], "unknown");
      const valueUsd = numberAt(row, ["value_usd", "now_worth_usd", "current_value_usd", "equity_usd"]);
      const totalPnlUsd = numberAt(row, ["total_pnl_usd", "pnl_usd", "total_return_usd"], valueUsd - 5000);
      return {
        id,
        label: PORTFOLIO_LABELS[id] ?? stringAt(row, ["label", "display_name"], id.replaceAll("_", " ")),
        valueUsd,
        totalReturnPct: numberAt(row, ["total_return_pct", "return_pct"], totalPnlUsd / 5000),
        extraVsHodlUsd: asNumber(row.extra_vs_hodl_usd) ?? asNumber(row.alpha_vs_hodl_usd) ?? null,
        maxDrawdownPct: numberAt(row, ["max_drawdown_pct", "max_dd_pct", "max_drawdown"]),
      };
    })
    .sort((a, b) => {
      const aIndex = PORTFOLIO_ORDER.indexOf(a.id as (typeof PORTFOLIO_ORDER)[number]);
      const bIndex = PORTFOLIO_ORDER.indexOf(b.id as (typeof PORTFOLIO_ORDER)[number]);
      return (aIndex === -1 ? 99 : aIndex) - (bIndex === -1 ? 99 : bIndex);
    });
}

function money(value: number, digits = 2): string {
  return `$${Math.abs(value).toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}`;
}

function signedMoney(value: number): string {
  const sign = value < 0 ? "-" : "+";
  return `${sign}${money(value)}`;
}

function pctValue(value: number): number {
  return Math.abs(value) <= 1 ? value * 100 : value;
}

function signedPct(value: number, digits = 2): string {
  const pct = pctValue(value);
  return `${pct > 0 ? "+" : ""}${pct.toFixed(digits)}%`;
}

function drawdownPct(value: number): string {
  const pct = pctValue(value);
  return pct === 0 ? "0.0%" : `-${Math.abs(pct).toFixed(1)}%`;
}

function alertCount(briefing: YieldJson | undefined): number {
  return Array.isArray(briefing?.alerts) ? briefing.alerts.length : 0;
}

function readiness(briefing: YieldJson | undefined): { done: number; required: number } | null {
  const row = objectAt(briefing, ["readiness", "trial", "phase_2d"]);
  if (!row) return null;
  return {
    done: numberAt(row, ["days_completed", "day", "days_done"]),
    required: numberAt(row, ["days_required", "target_days", "required_days"], 14),
  };
}

function freshness(summary: YieldSummaryOut, briefing: YieldJson | undefined): boolean {
  if (!briefing) return false;
  const health = objectAt(summary, ["health"]);
  return briefing.fresh === true || briefing.data_fresh === true || health?.data_fresh === true || health?.stale === false;
}

function tvlDrawdown(row: YieldJson | undefined): number {
  const rawDrawdown = asNumber(row?.drawdown_pct);
  if (rawDrawdown !== undefined) return rawDrawdown > 0 ? -rawDrawdown : rawDrawdown;
  const explicit = numberAt(row, ["vs_peak_pct", "current_vs_peak_pct", "vs_peak"], Number.NaN);
  if (Number.isFinite(explicit)) return explicit;
  const current = numberAt(row, ["combined_tvl_usd", "current_usd"], Number.NaN);
  const peak = numberAt(row, ["peak_60d_usd", "peak_usd"], Number.NaN);
  return Number.isFinite(current) && Number.isFinite(peak) && peak !== 0 ? current / peak - 1 : 0;
}

function CrashBrakeChip({ asset, row }: { asset: "ETH" | "SOL"; row: YieldJson | undefined }) {
  if (!row) {
    return (
      <span className="chip" data-testid={`${asset.toLowerCase()}-radar-chip`}>
        {asset} <strong>—</strong>
      </span>
    );
  }
  const spot = numberAt(row, ["spot_price", "spot", "price", "spot_usd"]);
  const sma = numberAt(row, ["sma50", "sma_50", "sma"]);
  const distance = numberAt(row, ["pct_from_sma", "distance_pct", "vs_sma_pct"], sma ? spot / sma - 1 : 0);
  const daysBelow = numberAt(row, ["days_below_sma", "days_below"]);
  const status = stringAt(row, ["status"], daysBelow > 0 ? "brake" : Math.abs(pctValue(distance)) <= 2 ? "near" : "clear").toLowerCase();
  const hasLiveFlags = row.trend_brake_active !== undefined || row.near_trigger !== undefined;
  const brake = row.trend_brake_active === true || (!hasLiveFlags && (status.includes("brake") || daysBelow > 0));
  const near = !brake && (row.near_trigger === true || (!hasLiveFlags && status.includes("near")));
  const warn = near || brake;
  const chipClass = brake ? "chip--problem" : warn ? "chip--warn" : "chip--gain";
  return (
    <span className={`chip ${chipClass}`} data-testid={`${asset.toLowerCase()}-radar-chip`}>
      {asset} <strong>{signedPct(distance, 1)}{warn ? " ⚠" : ""}</strong>
    </span>
  );
}

function TvlChip({ row }: { row: YieldJson | undefined }) {
  if (!row) {
    return (
      <span className="chip" data-testid="tvl-radar-chip">
        TVL <strong>—</strong>
      </span>
    );
  }
  const vsPeak = tvlDrawdown(row);
  const trigger = Math.abs(numberAt(row, ["trigger_pct", "stress_trigger_pct", "brake_trigger_pct"], -0.15));
  const stress = typeof row.macro_stress_active === "boolean" ? row.macro_stress_active : Math.abs(Math.min(0, vsPeak)) >= trigger;
  return (
    <span className={`chip ${stress ? "chip--problem" : "chip--gain"}`} data-testid="tvl-radar-chip">
      TVL <strong>{stress ? signedPct(vsPeak, 1) : "OK"}</strong>
    </span>
  );
}

export function YieldSummaryCard({
  summary,
  onNavigate,
}: {
  summary: YieldSummaryOut | undefined;
  onNavigate?: (tab: "Yield") => void;
}) {
  if (summary?.configured !== true) return null;

  if (summary.reachable !== true) {
    return (
      <section className="card card--compact yield-summary-card--offline" aria-label="Yield Harvester offline">
        <style>{YIELD_SUMMARY_CSS}</style>
        <div className="card__head">
          <span className="yield-summary-card__offline-label">
            <span className="card__title">Yield Harvester</span>
            <span className="pill pill--defi">DEFI · PAPER</span>
            <span className="pill pill--loss">OFFLINE</span>
          </span>
          <span className="muted yield-summary-card__error">{summary.error || "Upstream yield service unreachable."}</span>
          <button className="btn-ghost" type="button" onClick={() => onNavigate?.("Yield")}>
            Open Yield →
          </button>
        </div>
      </section>
    );
  }

  const briefing = objectAt(summary, ["briefing"]);
  const tiles = normalizePortfolioTiles(summary);
  const crashBrake = objectAt(briefing, ["crash_brake", "radar"]);
  const radar = objectAt(briefing, ["radar"]);
  const tvl = objectAt(radar, ["defi_tvl"]) ?? objectAt(briefing, ["defi_tvl", "tvl"]);
  const trial = readiness(briefing);
  const alerts = alertCount(briefing);
  const fresh = freshness(summary, briefing);

  return (
    <section className="card yield-summary-card" aria-label="Yield Harvester summary">
      <style>{YIELD_SUMMARY_CSS}</style>
      <div className="card__head">
        <div className="yield-summary-card__side">
          <span className="card__title">Yield Harvester · DeFi Paper Trial</span>
          <span className="pill pill--defi">DEFI · PAPER</span>
          <span className={`pill ${fresh ? "pill--gain" : "pill--warn"}`}>{fresh ? "FRESH" : "STALE"}</span>
          <span className="pill">DAY {trial?.done ?? "—"} / {trial?.required ?? 14}</span>
          {alerts > 0 ? <span className="pill pill--warn">{alerts} ALERT{alerts === 1 ? "" : "S"}</span> : null}
        </div>
        <div className="yield-summary-card__chips">
          <CrashBrakeChip asset="ETH" row={objectAt(crashBrake, ["eth", "ETH"])} />
          <CrashBrakeChip asset="SOL" row={objectAt(crashBrake, ["sol", "SOL"])} />
          <TvlChip row={tvl} />
          <button className="btn-ghost" type="button" onClick={() => onNavigate?.("Yield")}>
            Open Yield →
          </button>
        </div>
      </div>
      <div className="pf-strip">
        {tiles.map((tile) => {
          const baseline = tile.id === "spot_hodl_5k";
          const alpha = tile.extraVsHodlUsd ?? 0;
          return (
            <button className="pf-tile" type="button" key={tile.id} onClick={() => onNavigate?.("Yield")}>
              <span className="pf-tile__name">
                <span className="swatch" style={{ background: PORTFOLIO_COLORS[tile.id] ?? "var(--text-muted)" }} />
                {tile.label}
              </span>
              <span className="kpi__row">
                <span className="pf-tile__val">{money(tile.valueUsd, 0)}</span>
                <span className={`mono ${tile.totalReturnPct >= 0 ? "gain" : "loss"}`}>{signedPct(tile.totalReturnPct)}</span>
              </span>
              <span className="kpi__sub">
                {baseline ? (
                  <span className="dim mono">Baseline ($0.00)</span>
                ) : (
                  <span className={`${alpha >= 0 ? "gain" : "loss"} mono`}>{signedMoney(alpha)} vs HODL</span>
                )}
                <span className="dim mono">DD {drawdownPct(tile.maxDrawdownPct)}</span>
              </span>
            </button>
          );
        })}
      </div>
    </section>
  );
}
