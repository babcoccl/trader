import { useQuery } from "@tanstack/react-query";
import type { AssetRulesOut, RuleOut, StrategyOut } from "../api/client";
import { api } from "../api/client";
import { LimitGauge } from "../components/primitives/LimitGauge";
import { countdown, pct, timeAgo } from "../lib/time";

const RULE_ORDER = [
  ["sma50", "SMA 50"],
  ["sma100", "SMA 100"],
  ["sma200", "SMA 200"],
  ["momentum30", "MOM 30"],
  ["momentum90", "MOM 90"],
  ["momentum180", "MOM 180"],
  ["breakout20", "BRK 20"],
  ["breakout55", "BRK 55"],
  ["breakout100", "BRK 100"],
] as const;

function formatPrice(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  if (value >= 1000) return value.toLocaleString("en-US", { maximumFractionDigits: 0 });
  if (value >= 1) return value.toFixed(2);
  return value.toFixed(4);
}

function signedPct(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  const out = value * 100;
  return `${out >= 0 ? "+" : ""}${out.toFixed(1)}%`;
}

function weightPct(value: string | null): string {
  return value === null ? "—" : pct(Number(value));
}

function normalizedPercent(value: number | null | undefined): number | null {
  if (value === null || value === undefined) return null;
  return Math.abs(value) <= 1 ? value * 100 : value;
}

function regimeTone(trend: string | null | undefined): string {
  if (trend === "uptrend") return "pill--gain";
  if (trend === "downtrend") return "pill--loss";
  return "pill--warn";
}

function ruleFor(asset: AssetRulesOut, name: string): RuleOut | undefined {
  return asset.rules.find((rule) => rule.name === name);
}

function HeatMatrix({ asset }: { asset: AssetRulesOut }) {
  if (asset.decided_at === null) {
    return <div className="empty-state">No daily decision recorded yet.</div>;
  }
  const positive = asset.rules_positive ?? asset.rules.filter((rule) => rule.positive === true).length;
  return (
    <section className="asset-rule-block" aria-label={`${asset.symbol} trend rules`}>
      <div className="asset-rule-block__head">
        <div className="card__title">{asset.symbol} · 9-Rule Trend Matrix</div>
        <span className={`pill ${regimeTone(asset.regime?.trend)}`}>
          {(asset.regime?.trend ?? "MIXED").toUpperCase()} · {positive} / 9 ON
        </span>
      </div>
      <div className="rule-matrix">
        {RULE_ORDER.map(([name, label]) => {
          const rule = ruleFor(asset, name);
          const missing = rule?.positive !== true && rule?.positive !== false;
          const on = rule?.positive === true;
          return (
            <div
              key={name}
              className={`rule-cell ${missing ? "rule-cell--missing" : on ? "rule-cell--on" : "rule-cell--off"}`}
            >
              <span className="rule-cell__name">{label}</span>
              <span className={`rule-cell__dist ${missing ? "muted" : on ? "gain" : "loss"}`}>
                {missing ? "—" : signedPct(rule?.distance)}
              </span>
            </div>
          );
        })}
      </div>
      <div className="kpi__sub">
        <span>
          Last Close <strong className="mono">{formatPrice(asset.last_close)}</strong> · Ann Vol{" "}
          <strong className="mono">{pct(asset.annual_vol)}</strong>
        </span>
        <span>
          Target <strong className="mono">{weightPct(asset.target_weight)}</strong> · Holding{" "}
          <strong className="mono">{weightPct(asset.current_weight)}</strong>
        </span>
      </div>
      <details className="rule-detail">
        <summary>Exact rule levels</summary>
        <div className="table-wrap">
          <table className="blotter">
            <thead>
              <tr>
                <th>Rule</th>
                <th>Status</th>
                <th className="num">Level</th>
                <th className="num">Distance</th>
              </tr>
            </thead>
            <tbody>
              {asset.rules.map((rule) => (
                <tr key={rule.name}>
                  <td>{rule.label}</td>
                  <td>{rule.positive === null ? "No data" : rule.positive ? "On" : "Off"}</td>
                  <td className="num">{formatPrice(rule.level)}</td>
                  <td className={`num ${rule.positive === null ? "muted" : rule.positive ? "gain" : "loss"}`}>{signedPct(rule.distance)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  );
}

function VolatilityGate({ strategy }: { strategy: StrategyOut | undefined }) {
  const dvol = normalizedPercent(strategy?.gate.dvol);
  const percentile = normalizedPercent(strategy?.gate.dvol_pct);
  const passed = strategy?.gate.dvol_gate_passed === true;
  const quitBreached = strategy?.gate.quit_dd_breached === true;
  const quitKnown = strategy?.drawdown_pct !== null && strategy?.drawdown_pct !== undefined;
  return (
    <section className="card col-4" aria-label="VRP options volatility gate">
      <div className="card__head">
        <div className="card__title">VRP Options Volatility Gate</div>
        <span className={`pill ${passed ? "pill--gain" : "pill--warn"}`}>{passed ? "ARMED" : "CLOSED"}</span>
      </div>
      <LimitGauge
        label="DVOL >= 45%"
        valueText={dvol === null ? "—" : `${dvol.toFixed(1)}% ${dvol >= 45 ? "✓" : "✕"}`}
        pct={dvol ?? 0}
        fillColor="var(--accent-options)"
        tickPct={45}
      />
      <LimitGauge
        label="365d Percentile >= 50th"
        valueText={percentile === null ? "—" : `${Math.round(percentile)}th ${percentile >= 50 ? "✓" : "✕"}`}
        pct={percentile ?? 0}
        fillColor="var(--accent-options)"
        tickPct={50}
      />
      <div className="vol-gate__routing">
        <span>Regime Routing</span>
        <span className="mono">UP→Put Credit · MIX→Condor · DN→Cash</span>
      </div>
      <div className="kpi__sub">
        <span>Davey quit-point</span>
        <span className={`pill ${quitKnown ? (quitBreached ? "pill--loss" : "pill--gain") : "pill--paper"}`}>
          {quitKnown ? (quitBreached ? "BREACHED" : "SAFE") : "NO DATA"}
        </span>
      </div>
      {strategy?.gate.note ? <div className="dim mono vol-gate__note">{strategy.gate.note}</div> : null}
    </section>
  );
}

function IntradayCard({ data }: { data: import("../api/client").RulesOut }) {
  return (
    <section className="card col-7">
      <div className="card__head">
        <div className="card__title">Five-Minute Check</div>
        {data.intraday ? <span className="pill pill--paper">{timeAgo(data.intraday.ran_at, new Date())}</span> : null}
      </div>
      {data.intraday === null ? (
        <div className="empty-state">No five-minute check recorded yet.</div>
      ) : (
        <>
          <div className="mono muted">{data.intraday.reason}</div>
          <div className="table-wrap">
            <table className="blotter">
              <thead>
                <tr>
                  <th>Symbol</th>
                  <th className="num">Last</th>
                  <th className="num">Nearest Stop</th>
                  <th className="num">Drop Bid</th>
                  <th className="num">Drop Distance</th>
                </tr>
              </thead>
              <tbody>
                {data.intraday.assets.map((asset) => (
                  <tr key={asset.symbol}>
                    <td><strong>{asset.symbol}</strong></td>
                    <td className="num">{formatPrice(asset.last_price)}</td>
                    <td className="num">{asset.nearest_stop_distance === null ? "none" : pct(asset.nearest_stop_distance)}</td>
                    <td className="num">{asset.drop_bid === null ? "—" : formatPrice(asset.drop_bid)}</td>
                    <td className="num">{asset.drop_bid_distance === null ? "—" : pct(asset.drop_bid_distance)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}

export function Rules() {
  const rules = useQuery({
    queryKey: ["rules"],
    queryFn: api.rules,
    refetchInterval: 60_000,
  });
  const strategies = useQuery({ queryKey: ["strategies"], queryFn: api.strategies });

  if (rules.isLoading || strategies.isLoading) return <p>Loading…</p>;
  if (rules.isError || !rules.data) return <p>Could not load the rules view.</p>;
  if (strategies.isError || !strategies.data) return <p>Could not load strategy gates.</p>;

  const data = rules.data;
  const optionsStrategy = strategies.data.strategies.find((strategy) => strategy.id === "vrp_regime_options");
  const latestBlocked = data.latest_daily && ["blocked", "error"].includes(data.latest_daily.action);

  return (
    <div className="page rules-page">
      <div className="grid-12">
        <section className="card col-8">
          <div className="card__head">
            <div>
              <div className="card__title">Regime &amp; 9-Rule Visual Heat Matrix</div>
              <div className="dim rules-page__sub">Next daily decision {countdown(data.next_daily_decision_at, new Date())}</div>
            </div>
            {latestBlocked ? <span className="pill pill--loss">{data.latest_daily?.action.toUpperCase()}</span> : null}
          </div>
          {latestBlocked ? (
            <div className="error">Latest daily run {data.latest_daily?.action}: {data.latest_daily?.reason}</div>
          ) : null}
          {data.assets.map((asset) => (
            <HeatMatrix key={asset.symbol} asset={asset} />
          ))}
        </section>
        <VolatilityGate strategy={optionsStrategy} />
        <IntradayCard data={data} />
        <section className="card col-5">
          <div className="card__head">
            <div className="card__title">Fixed Settings</div>
          </div>
          <table className="kv-table">
            <tbody>
              {data.parameters.map((parameter) => (
                <tr key={parameter.name}>
                  <td className="muted">{parameter.name}</td>
                  <td>{parameter.value}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </div>
    </div>
  );
}
