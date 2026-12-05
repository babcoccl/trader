import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  Area,
  AreaChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ApiError, api } from "../api/client";
import { ChartTooltip } from "../components/primitives/ChartTooltip";
import type {
  BacktestParams,
  BacktestSweepResult,
  FactorBoardResult,
  FactorScoreRow,
} from "../api/client";
import { pct } from "../lib/time";

function usdCents(value: number): string {
  return value.toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function errorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    try {
      const detail = JSON.parse(err.message)?.detail;
      if (typeof detail === "string") return detail;
      if (Array.isArray(detail)) {
        return detail.map((d) => d.msg ?? JSON.stringify(d)).join("; ");
      }
    } catch {
      // not a JSON body; fall through
    }
  }
  return err instanceof Error ? err.message : "Backtest failed";
}

const DEFAULT_PARAMS_JSON = `{
  "strategy_sleeve": "trend_momentum",
  "asset_universe": ["BTC-USD", "ETH-USD"],
  "start_date": "2024-01-01",
  "end_date": "2024-12-31",
  "starting_capital": 10000,
  "assumed_fee_tier": "tier_1_maker",
  "vol_target": 0.40,
  "drawdown_limit": 0.35
}`;

// Fallback preset schema when /api/backtests/presets has not loaded yet.
const FALLBACK_CANDIDATES: Record<
  string,
  { label: string; defaults: Record<string, unknown>; default_fee_tier?: string }
> = {
  funding_downtrend: {
    label: "Funding downtrend carry (spot)",
    defaults: { max_rules: 2, funding_window_days: 7, max_weight: 0.25 },
  },
  regime_composite: {
    label: "Regime composite H/H+ (spot)",
    defaults: { rule_set: "50_200", mixed_mode: "dip", downtrend_mode: "funding" },
  },
  intraday_flush_mr: {
    label: "Intraday flush mean-reversion (spot)",
    defaults: { bar_tf: "4h", entry_atr_mult: 2.5, max_hold_hours: 24 },
    default_fee_tier: "adv2_spot",
  },
  trend_long_short_fut: {
    label: "Trend long/short (perp futures)",
    defaults: { short_max_rules: 2, short_vol_target: 0.25 },
    default_fee_tier: "adv2_fut",
  },
};

const BASE_SLEEVES = [
  "trend_momentum",
  "cross_sectional_momentum",
  "ping_pong_subsidy",
];

function useCopy(): [string | null, (key: string, text: string) => void] {
  const [copied, setCopied] = useState<string | null>(null);
  const copy = (key: string, text: string) => {
    const done = () => {
      setCopied(key);
      setTimeout(() => setCopied(null), 2000);
    };
    if (navigator.clipboard?.writeText) {
      void navigator.clipboard.writeText(text).then(done);
      return;
    }
    // HTTP (non-secure-context) fallback: no async clipboard API.
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
    done();
  };
  return [copied, copy];
}

function GateBadges({ gates }: { gates: Record<string, string> }) {
  return (
    <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
      {Object.entries(gates).map(([k, v]) => (
        <span
          key={k}
          className={`badge ${v === "PASS" ? "badge--green" : v === "FAIL" ? "badge--red" : "badge--amber"}`}
        >
          {k} {v}
        </span>
      ))}
    </div>
  );
}

function SweepTable({
  sweep,
  copy,
  copied,
}: {
  sweep: BacktestSweepResult;
  copy: (key: string, text: string) => void;
  copied: string | null;
}) {
  const num = (v: unknown) => (typeof v === "number" ? v : 0);
  return (
    <div className="card">
      <div className="card__title">Candidate sweep</div>
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th>Strategy</th>
              <th>Tier</th>
              <th>OOS CAGR</th>
              <th>Sharpe</th>
              <th>MaxDD</th>
              <th>NonUp PnL</th>
              <th>Gates</th>
            </tr>
          </thead>
          <tbody>
            {sweep.rows.map((r, i) => {
              const splits = (r.splits ?? {}) as Record<
                string,
                Record<string, number>
              >;
              const oos = splits.oos_2022_plus ?? {};
              const regimes = (r.oos_regimes ?? {}) as Record<
                string,
                Record<string, number>
              >;
              const nonUp =
                num(regimes.mixed?.net_pnl_pct) +
                num(regimes.downtrend?.net_pnl_pct);
              const gates = (r.gates ?? {}) as Record<string, string>;
              return (
                <tr key={i}>
                  <td>{String(r.strategy ?? "")}</td>
                  <td>{String(r.fee_tier ?? "")}</td>
                  <td>{pct(oos.cagr ?? 0)}</td>
                  <td>{(oos.sharpe ?? 0).toFixed(2)}</td>
                  <td>{pct(oos.max_dd ?? 0)}</td>
                  <td>{pct(nonUp)}</td>
                  <td>
                    <GateBadges gates={gates} />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <button
        style={{ marginTop: 8 }}
        onClick={() => copy("sweep", sweep.combined_markdown)}
      >
        {copied === "sweep" ? "Copied!" : "Copy Full Sweep for LLM"}
      </button>
    </div>
  );
}

function asRecord(value: unknown): Record<string, unknown> | null {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    return null;
  }
  return value as Record<string, unknown>;
}

function finiteNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function fmtUnknownNumber(value: unknown, digits = 2): string {
  const n = finiteNumber(value);
  return n === null ? "—" : n.toFixed(digits);
}

function fmtUnknownPct(value: unknown): string {
  const n = finiteNumber(value);
  return n === null ? "—" : pct(n);
}

function preferredOosSplit(
  summary: Record<string, unknown>,
): Record<string, unknown> | null {
  const splits = asRecord(summary.splits);
  if (!splits) return null;
  const entries = Object.entries(splits).flatMap(([name, value]) => {
    const split = asRecord(value);
    return split ? [[name, split] as [string, Record<string, unknown>]] : [];
  });
  const first = entries.length ? entries[0] : undefined;
  const preferred = entries.find(([name]) => name.toLowerCase().includes("oos")) ?? first;
  return preferred?.[1] ?? null;
}

function ForensicsMonteCarloCard({ summary }: { summary: Record<string, unknown> }) {
  const dsr = asRecord(summary.dsr);
  const mc = asRecord(summary.monte_carlo);
  const gates = asRecord(summary.gates);
  const g7 = typeof gates?.G7_DSR === "string" ? gates.G7_DSR : null;
  const warnings = Array.isArray(summary.overfit_warnings)
    ? summary.overfit_warnings.filter((w): w is string => typeof w === "string")
    : null;
  const split = preferredOosSplit(summary);
  if (!dsr && !mc && !g7 && warnings === null) return null;

  const rows: Array<[string, string]> = [];
  if (dsr) {
    const dsrValue = finiteNumber(dsr.dsr);
    const trials = finiteNumber(dsr.n_trials);
    rows.push([
      "DSR",
      dsrValue === null
        ? "—"
        : `${dsrValue.toFixed(3)}${trials === null ? "" : ` (N=${trials})`}`,
    ]);
  }
  if (split) {
    rows.push(["Sortino", fmtUnknownNumber(split.sortino, 2)]);
    rows.push(["CVaR-99", fmtUnknownPct(split.cvar_99)]);
    rows.push(["Top-5 Share", fmtUnknownPct(split.top5_pnl_share)]);
  }
  if (mc) {
    const sufficient = mc.mc_sufficient === true;
    rows.push(["MC DD95", sufficient ? fmtUnknownPct(mc.mc_dd95) : "—"]);
    rows.push(["Ruin40", sufficient ? fmtUnknownPct(mc.mc_ruin_prob) : "—"]);
    rows.push(["Quit DD", sufficient ? fmtUnknownPct(mc.quit_dd_limit) : "—"]);
  }

  const g7Class =
    g7 === "PASS" ? "badge--green" : g7 === "FAIL" ? "badge--red" : "badge--amber";
  return (
    <div className="card">
      <div className="card__title">
        <span>Forensics &amp; Monte Carlo</span>{" "}
        {g7 ? <span className={`badge ${g7Class}`}>G7_DSR {g7}</span> : null}
      </div>
      {rows.length ? (
        <div className="table-scroll">
          <table className="data-table">
            <tbody>
              {rows.map(([label, value]) => (
                <tr key={label}>
                  <th scope="row">{label}</th>
                  <td>{value}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {mc && mc.mc_sufficient !== true ? (
        <div className="muted" style={{ marginTop: 8 }}>
          Monte Carlo insufficient
        </div>
      ) : null}
      {warnings !== null ? (
        <div style={{ marginTop: 8 }}>
          <span className="muted">Overfit warnings: </span>
          {warnings.length ? (
            warnings.map((warning) => (
              <span key={warning} className="badge badge--red" style={{ marginRight: 4 }}>
                {warning}
              </span>
            ))
          ) : (
            <span className="badge badge--green">none</span>
          )}
        </div>
      ) : null}
    </div>
  );
}

function CompactScorecard({ summary }: { summary: Record<string, unknown> }) {
  const splits = (summary.splits ?? {}) as Record<string, Record<string, number>>;
  const regimes = (summary.oos_regimes ?? {}) as Record<
    string,
    Record<string, number>
  >;
  const gates = (summary.gates ?? {}) as Record<string, string>;
  const names = Object.keys(splits);
  if (!names.length) return null;
  return (
    <div className="card">
      <div className="card__title">Compact scorecard</div>
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th>Split</th>
              <th>CAGR</th>
              <th>Sharpe</th>
              <th>MaxDD</th>
              <th>Tr/mo</th>
              <th>Win%</th>
            </tr>
          </thead>
          <tbody>
            {names.map((n) => (
              <tr key={n}>
                <td>{n}</td>
                <td>{pct(splits[n].cagr ?? 0)}</td>
                <td>{(splits[n].sharpe ?? 0).toFixed(2)}</td>
                <td>{pct(splits[n].max_dd ?? 0)}</td>
                <td>{(splits[n].trades_per_mo ?? 0).toFixed(1)}</td>
                <td>{pct(splits[n].win_rate ?? 0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {Object.keys(regimes).length ? (
        <div className="table-scroll" style={{ marginTop: 8 }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>OOS regime</th>
                <th>days%</th>
                <th>contrib</th>
                <th>trades</th>
                <th>net pnl</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(regimes).map(([n, r]) => (
                <tr key={n}>
                  <td>{n}</td>
                  <td>{pct(r.days_pct ?? 0)}</td>
                  <td>{pct(r.contrib_cagr ?? 0)}</td>
                  <td>{r.trades ?? 0}</td>
                  <td>{pct(r.net_pnl_pct ?? 0)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      <div style={{ marginTop: 8 }}>
        <GateBadges gates={gates} />
      </div>
    </div>
  );
}

const VERDICT_CLASS: Record<string, string> = {
  PASS: "badge--green",
  WATCH: "badge--amber",
};

const VERDICT_RANK: Record<string, number> = {
  PASS: 0,
  WATCH: 1,
  FAIL: 2,
};

function fmtNum(v: number | string | null | undefined, digits = 3): string {
  return typeof v === "number" && Number.isFinite(v) ? v.toFixed(digits) : "—";
}

function FactorBoard({ active }: { active: boolean }) {
  // Lazy: fetch on first tab entry; re-enabled entry retries when still unset.
  const presets = useQuery({
    queryKey: ["factor-presets"],
    queryFn: api.getFactorPresets,
    retry: false,
    enabled: active,
  });
  const scan = useMutation({ mutationFn: api.runFactorScan });
  const [assets, setAssets] = useState<string[]>(["BTC", "ETH"]);
  const [horizons, setHorizons] = useState<number[]>([1, 3, 5, 10]);
  const [regime, setRegime] = useState("all");
  const [overrides, setOverrides] = useState<
    Record<string, Record<string, string>>
  >({});
  const [copied, copy] = useCopy();
  const [scanError, setScanError] = useState<string | null>(null);

  const availability = presets.data?.data_availability;
  const factors = presets.data?.factors ?? {};
  const res: FactorBoardResult | undefined = scan.data;

  const toggle = <T,>(list: T[], v: T, set: (l: T[]) => void) =>
    set(list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);

  const runScan = () => {
    const po: Record<string, Record<string, number>> = {};
    for (const [f, ps] of Object.entries(overrides)) {
      for (const [k, v] of Object.entries(ps)) {
        if (v === "") continue;
        const n = Number(v);
        if (!Number.isInteger(n)) {
          scan.reset();
          setScanError(`${f}.${k} must be an integer`);
          return;
        }
        (po[f] ??= {})[k] = n;
      }
    }
    setScanError(null);
    scan.mutate(
      {
        assets,
        horizons,
        regime_filter: regime,
        param_overrides: po,
      },
      {
        onError: (e) => {
          scan.reset();
          setScanError(errorMessage(e));
        },
      },
    );
  };

  const ranked = [...(res?.rows ?? [])].sort(
    (a, b) =>
      (VERDICT_RANK[a.verdict] ?? 9) - (VERDICT_RANK[b.verdict] ?? 9) ||
      Math.abs(Number(b.oos_t_eff) || 0) - Math.abs(Number(a.oos_t_eff) || 0),
  );

  return (
    <div className="card">
      <div className="card__title">Factor board</div>
      {presets.isError ? (
        <p className="error">
          Failed to load factor presets: {errorMessage(presets.error)}{" "}
          <button onClick={() => presets.refetch()}>Retry</button>
        </p>
      ) : null}
      {availability ? (
        <div style={{ display: "flex", gap: 6, marginBottom: 8 }}>
          {(["daily", "funding", "external_factors"] as const).map((name) => {
            const a = availability[name];
            const ok = a?.status === "ok";
            return (
              <span
                key={name}
                className={`badge ${ok ? "badge--green" : "badge--amber"}`}
                title={a ? `${a.start ?? ""}..${a.end ?? ""}` : "missing"}
              >
                {name}: {a?.status ?? "missing"}
              </span>
            );
          })}
        </div>
      ) : null}
      <div style={{ display: "flex", gap: 16, flexWrap: "wrap" }}>
        <fieldset>
          <legend>Assets</legend>
          {(presets.data?.assets ?? ["BTC", "ETH"]).map((a) => (
            <label key={a} style={{ marginRight: 8 }}>
              <input
                type="checkbox"
                checked={assets.includes(a)}
                onChange={() => toggle(assets, a, setAssets)}
              />{" "}
              {a}
            </label>
          ))}
        </fieldset>
        <fieldset>
          <legend>Horizons</legend>
          {(presets.data?.default_horizons ?? [1, 3, 5, 10]).map((h) => (
            <label key={h} style={{ marginRight: 8 }}>
              <input
                type="checkbox"
                checked={horizons.includes(h)}
                onChange={() => toggle(horizons, h, setHorizons)}
              />{" "}
              {h}d
            </label>
          ))}
        </fieldset>
        <label>
          Regime{" "}
          <select value={regime} onChange={(e) => setRegime(e.target.value)}>
            {(presets.data?.regimes ?? ["all", "downtrend", "mixed", "uptrend"]).map(
              (r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ),
            )}
          </select>
        </label>
      </div>
      <details style={{ marginTop: 8 }}>
        <summary>Factor parameters</summary>
        <div className="stat-grid" style={{ marginTop: 8 }}>
          {Object.entries(factors).map(([fname, spec]) => (
            <fieldset key={fname}>
              <legend>{fname}</legend>
              {Object.entries(spec.params).map(([k, v]) => (
                <label key={k} style={{ fontSize: 12, display: "block" }}>
                  {k}
                  <input
                    aria-label={`${fname}.${k}`}
                    title={
                      spec.bounds[k]
                        ? `[${spec.bounds[k][0]}, ${spec.bounds[k][1]}]`
                        : undefined
                    }
                    value={overrides[fname]?.[k] ?? String(v)}
                    onChange={(e) =>
                      setOverrides({
                        ...overrides,
                        [fname]: {
                          ...overrides[fname],
                          [k]: e.target.value,
                        },
                      })
                    }
                  />
                </label>
              ))}
            </fieldset>
          ))}
        </div>
      </details>
      <button style={{ marginTop: 8 }} onClick={runScan} disabled={scan.isPending}>
        {scan.isPending ? "Scanning…" : "Run Factor Scan"}
      </button>
      {scanError ? <p className="error">{scanError}</p> : null}
      {res ? (
        <>
          <div className="table-scroll" style={{ marginTop: 8 }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Factor</th>
                  <th>Asset</th>
                  <th>Horizon</th>
                  <th>IS IC</th>
                  <th>OOS IC</th>
                  <th>OOS t_eff</th>
                  <th>OOS q (FDR)</th>
                  <th>OOS Q5-Q1 (bps)</th>
                  <th>Verdict</th>
                </tr>
              </thead>
              <tbody>
                {ranked.map((r: FactorScoreRow, i) => (
                  <tr key={i}>
                    <td>{r.factor}</td>
                    <td>{r.asset}</td>
                    <td>{r.h}d</td>
                    <td>{fmtNum(r.is_ic)}</td>
                    <td>{fmtNum(r.oos_ic)}</td>
                    <td>{fmtNum(r.oos_t_eff, 2)}</td>
                    <td>{fmtNum(r.oos_q)}</td>
                    <td>{fmtNum(r.oos_q5_q1_bps, 1)}</td>
                    <td>
                      <span className={`badge ${VERDICT_CLASS[r.verdict] ?? ""}`}>
                        {r.verdict}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <button
            style={{ marginTop: 8 }}
            onClick={() => copy("factorboard", res.compact_report)}
          >
            {copied === "factorboard" ? "Copied!" : "Copy Factor Board for LLM"}
          </button>
          <details style={{ marginTop: 8 }}>
            <summary>Raw Factor Report</summary>
            <pre>{res.compact_report}</pre>
          </details>
        </>
      ) : null}
    </div>
  );
}

function StatCard({ title, value, sub }: { title: string; value: string; sub?: string }) {
  return (
    <div className="card stat-card">
      <div className="stat-card__title">{title}</div>
      <div className="stat-card__value">{value}</div>
      {sub ? <div className="stat-card__sub">{sub}</div> : null}
    </div>
  );
}

export function Backtest() {
  const [mode, setMode] = useState<"strategy" | "factors">("strategy");
  const [params, setParams] = useState(DEFAULT_PARAMS_JSON);
  const [parseError, setParseError] = useState<string | null>(null);
  const [sleeve, setSleeve] = useState("trend_momentum");
  const [feeTier, setFeeTier] = useState("");
  const [execMode, setExecMode] = useState<"maker" | "taker" | "mixed">("maker");
  const [combine, setCombine] = useState(false);
  const [overrides, setOverrides] = useState<Record<string, string>>({});
  const [copied, copy] = useCopy();
  const mutation = useMutation({ mutationFn: api.runBacktest });
  const sweep = useMutation({ mutationFn: api.runBacktestSweep });
  const presets = useQuery({
    queryKey: ["backtest-presets"],
    queryFn: api.backtestPresets,
    retry: false,
  });

  const candidates = presets.data?.candidate_presets ?? FALLBACK_CANDIDATES;
  const feeTiers = presets.data?.fee_tiers;
  const availability = presets.data?.data_availability;
  const isCandidate = sleeve in candidates;
  const candidate = isCandidate ? candidates[sleeve] : null;

  const runBacktest = () => {
    try {
      const parsed = JSON.parse(params) as BacktestParams;
      if (isCandidate) {
        parsed.execution_mode = execMode;
        parsed.combine_trend = combine;
        if (feeTier) parsed.fee_tier = feeTier;
        const pv: Record<string, unknown> = {};
        for (const [k, v] of Object.entries(overrides)) {
          if (v === "") continue;
          const n = Number(v);
          pv[k] = Number.isNaN(n) ? v : n;
        }
        if (Object.keys(pv).length) parsed.params = pv;
      }
      parsed.strategy_sleeve = sleeve;
      setParseError(null);
      mutation.mutate(parsed);
    } catch (e) {
      setParseError(e instanceof Error ? e.message : "Invalid JSON");
    }
  };

  const result = mutation.data;
  const s = result?.summary_metrics;
  const chartData = (result?.timeseries_data ?? []).map((p) => ({
    timestamp: p.timestamp,
    equity: Number(p.equity),
    benchmark_equity: Number(p.benchmark_equity),
    asset_price: Number(p.asset_price),
    drawdown_pct: p.drawdown * 100,
  }));

  const errorText = parseError ?? (mutation.isError ? errorMessage(mutation.error) : null);

  return (
    <div className="page">
      <div className="tabs">
        <button
          className={`tab ${mode === "strategy" ? "tab--active" : ""}`}
          onClick={() => setMode("strategy")}
        >
          Strategy Backtest
        </button>
        <button
          className={`tab ${mode === "factors" ? "tab--active" : ""}`}
          onClick={() => setMode("factors")}
        >
          Factor Board
        </button>
      </div>
      {/* Both views stay mounted so tab switches keep scan/filter state. */}
      <div style={mode === "factors" ? undefined : { display: "none" }}>
        <FactorBoard active={mode === "factors"} />
      </div>
      <div
        className="backtest-layout"
        style={mode === "strategy" ? undefined : { display: "none" }}
      >
        <div className="card backtest-layout__params">
          <div className="card__title">Parameters</div>
          {availability ? (
            <div style={{ display: "flex", gap: 6, marginBottom: 8 }}>
              {(["daily", "funding", "intraday"] as const).map((name) => {
                const a = availability[name];
                const ok = a?.status === "ok";
                return (
                  <span
                    key={name}
                    className={`badge ${ok ? "badge--green" : "badge--amber"}`}
                    title={a ? `${a.start ?? ""}..${a.end ?? ""}` : "missing"}
                  >
                    {name}: {a?.status ?? "missing"}
                  </span>
                );
              })}
            </div>
          ) : null}
          <label>
            Strategy{" "}
            <select value={sleeve} onChange={(e) => setSleeve(e.target.value)}>
              {BASE_SLEEVES.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
              {Object.entries(candidates).map(([k, c]) => (
                <option key={k} value={k}>
                  {c.label ?? k}
                </option>
              ))}
            </select>
          </label>
          {isCandidate ? (
            <>
              <label>
                Fee tier{" "}
                <select
                  value={feeTier || candidate?.default_fee_tier || "adv2_spot"}
                  onChange={(e) => setFeeTier(e.target.value)}
                >
                  {Object.entries(
                    feeTiers ?? {
                      adv2_spot: { maker_bps: 15, taker_bps: 30 },
                      adv2_fut: { maker_bps: 5.5, taker_bps: 7 },
                    },
                  ).map(([k, t]) => (
                    <option key={k} value={k}>
                      {k} ({t.maker_bps}/{t.taker_bps} bps)
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Execution{" "}
                <select
                  value={execMode}
                  onChange={(e) =>
                    setExecMode(e.target.value as "maker" | "taker" | "mixed")
                  }
                >
                  <option value="maker">maker</option>
                  <option value="taker">taker</option>
                  <option value="mixed">mixed</option>
                </select>
              </label>
              <label>
                <input
                  type="checkbox"
                  checked={combine}
                  onChange={(e) => setCombine(e.target.checked)}
                />{" "}
                Combine w/ Trend
              </label>
              <details>
                <summary>Preset params</summary>
                <div className="stat-grid" style={{ marginTop: 8 }}>
                  {Object.entries(candidate?.defaults ?? {}).map(([k, v]) => (
                    <label key={k} style={{ fontSize: 12 }}>
                      {k}
                      <input
                        value={overrides[k] ?? String(v ?? "")}
                        onChange={(e) =>
                          setOverrides({ ...overrides, [k]: e.target.value })
                        }
                      />
                    </label>
                  ))}
                </div>
              </details>
            </>
          ) : null}
          <textarea
            className="backtest-params"
            aria-label="Backtest parameters"
            rows={18}
            value={params}
            onChange={(e) => setParams(e.target.value)}
          />
          <button onClick={runBacktest} disabled={mutation.isPending}>
            {mutation.isPending ? "Running…" : "Run Backtest"}
          </button>
          <button
            onClick={() => sweep.mutate({})}
            disabled={sweep.isPending}
            style={{ marginLeft: 8 }}
          >
            {sweep.isPending ? "Sweeping…" : "Run Candidate Sweep"}
          </button>
          {errorText ? <p className="error">{errorText}</p> : null}
          {sweep.isError ? (
            <p className="error">{errorMessage(sweep.error)}</p>
          ) : null}
        </div>

        <div className="backtest-layout__results">
          {!result ? (
            <div>
              <p className="muted">
                Configure parameters and click Run Backtest to simulate.
              </p>
              {sweep.data ? <SweepTable sweep={sweep.data} copy={copy} copied={copied} /> : null}
            </div>
          ) : (
            <>
              {result.compact_summary ? (
                <CompactScorecard summary={result.compact_summary} />
              ) : null}
              {result.compact_report ? (
                <button onClick={() => copy("report", result.compact_report!)}>
                  {copied === "report" ? "Copied!" : "Copy LLM Report"}
                </button>
              ) : null}
              {sweep.data ? (
                <SweepTable sweep={sweep.data} copy={copy} copied={copied} />
              ) : null}
              <div className="stat-grid">
                <StatCard
                  title="Net CAGR"
                  value={pct(s!.cagr)}
                  sub={`benchmark ${pct(s!.benchmark_cagr)}`}
                />
                <StatCard title="Max Drawdown" value={pct(s!.max_drawdown)} />
                <StatCard
                  title="Total Trades"
                  value={String(s!.total_trades)}
                  sub={`win rate ${pct(s!.win_rate)}`}
                />
                <StatCard
                  title="Total Fees Paid"
                  value={usdCents(Number(s!.total_fees_paid))}
                />
              </div>

              {result.compact_summary ? (
                <ForensicsMonteCarloCard summary={result.compact_summary} />
              ) : null}

              <div className="card">
                <div className="card__title">Equity vs benchmark</div>
                <ResponsiveContainer width="100%" height={280}>
                  <LineChart data={chartData}>
                    <CartesianGrid stroke="var(--border-subtle)" strokeDasharray="3 3" />
                    <XAxis dataKey="timestamp" fontSize={11} stroke="var(--text-secondary)" />
                    <YAxis fontSize={11} domain={["auto", "auto"]} stroke="var(--text-secondary)" />
                    <Tooltip content={<ChartTooltip />} />
                    <Line
                      type="monotone"
                      dataKey="equity"
                      name="Strategy equity"
                      stroke="var(--accent-primary)"
                      dot={false}
                    />
                    <Line
                      type="monotone"
                      dataKey="benchmark_equity"
                      name="Benchmark equity"
                      stroke="var(--accent-warn)"
                      strokeDasharray="5 5"
                      dot={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>

              <div className="card">
                <div className="card__title">Drawdown</div>
                <ResponsiveContainer width="100%" height={180}>
                  <AreaChart data={chartData}>
                    <CartesianGrid stroke="var(--border-subtle)" strokeDasharray="3 3" />
                    <XAxis dataKey="timestamp" fontSize={11} stroke="var(--text-secondary)" />
                    <YAxis fontSize={11} unit="%" stroke="var(--text-secondary)" />
                    <Tooltip content={<ChartTooltip />} />
                    <Area
                      type="monotone"
                      dataKey="drawdown_pct"
                      name="Drawdown"
                      stroke="var(--accent-loss)"
                      fill="var(--accent-loss-bg)"
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>

              <div className="card">
                <div className="card__title">Trade log</div>
                <div className="table-scroll">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Date</th>
                        <th>Asset</th>
                        <th>Side</th>
                        <th>Size</th>
                        <th>Price</th>
                        <th>Cost</th>
                        <th>PnL</th>
                        <th>Fee</th>
                      </tr>
                    </thead>
                    <tbody>
                      {result.trade_log.map((t, i) => {
                        const cost = Number(t.size) * Number(t.price);
                        return (
                          <tr key={i}>
                            <td>{t.date}</td>
                            <td>{t.asset}</td>
                            <td>{t.side}</td>
                            <td>{Number(t.size)}</td>
                            <td>{usdCents(Number(t.price))}</td>
                            <td>{cost > 0 ? usdCents(cost) : "—"}</td>
                            <td>{usdCents(Number(t.pnl))}</td>
                            <td>{usdCents(Number(t.fee))}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                  {result.trade_log.length === 0 ? (
                    <p className="muted">No trades in this window.</p>
                  ) : null}
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
