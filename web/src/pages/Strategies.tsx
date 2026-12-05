import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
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
  FundingOut,
  OpenOrderOut,
  PlanOut,
  PositionOut,
  StrategyOut,
  StrategyPositionOut,
} from "../api/client";
import { api } from "../api/client";
import { ChartTooltip } from "../components/primitives/ChartTooltip";
import { OptionPayoffStrip } from "../components/primitives/OptionPayoffStrip";
import { fmtQty } from "../lib/format";
import { timeAgo, usd } from "../lib/time";

function pct(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined) return "—";
  return `${(value * 100).toFixed(digits)}%`;
}

function signedPct(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined) return "—";
  const out = value * 100;
  return `${out >= 0 ? "+" : ""}${out.toFixed(digits)}%`;
}

function signedUsd(value: string | number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  const amount = Number(value);
  if (Number.isNaN(amount)) return "—";
  return `${amount >= 0 ? "+" : "-"}$${Math.abs(amount).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function price(value: string | null | undefined): string {
  if (value === null || value === undefined) return "—";
  const amount = Number(value);
  if (Number.isNaN(amount)) return "—";
  return `$${amount.toLocaleString("en-US", { maximumFractionDigits: amount >= 1000 ? 0 : 2 })}`;
}

function exactUsd(value: string | number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  const amount = Number(value);
  if (Number.isNaN(amount)) return "—";
  return `$${amount.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function dayOnly(iso: string | null | undefined): string {
  return iso ? iso.slice(0, 10) : "—";
}

function modeBadge(mode: "paper" | "live") {
  return (
    <span className={`pill ${mode === "paper" ? "pill--paper" : "pill--live"}`}>
      {mode.toUpperCase()}
    </span>
  );
}

function normalizedPercent(value: number | null | undefined): number | null {
  if (value === null || value === undefined) return null;
  return Math.abs(value) <= 1 ? value * 100 : value;
}

function dvolText(value: number | null | undefined): string {
  const normalized = normalizedPercent(value);
  return normalized === null ? "DVOL —" : `DVOL ${normalized.toFixed(1)}`;
}

function percentileText(value: number | null | undefined): string {
  const normalized = normalizedPercent(value);
  return normalized === null ? "P—" : `P${Math.round(normalized)}`;
}

function MiniStat({ label, value, tone }: { label: string; value: string; tone?: "gain" | "loss" }) {
  return (
    <div>
      <div className="mini-stat__k">{label}</div>
      <div className={`mini-stat__v ${tone ?? ""}`}>{value}</div>
    </div>
  );
}

function PlanInspector({ id, onClose }: { id: number; onClose: () => void }) {
  const plan = useQuery({ queryKey: ["plan", id], queryFn: () => api.plan(id) });
  return (
    <aside className="inspector-drawer" data-testid="plan-panel" aria-label={`Plan ${id} inspector`}>
      <div className="inspector-drawer__head">
        <div>
          <div className="card__label">Plan Inspector</div>
          <div className="card__title">
            Plan #{id}{plan.data ? ` — ${plan.data.side} ${plan.data.symbol}` : ""}
          </div>
        </div>
        <button className="link-button" type="button" onClick={onClose}>
          Close
        </button>
      </div>
      {plan.isLoading ? <p className="muted">Loading plan…</p> : null}
      {plan.isError || !plan.data ? <p className="error">Could not load plan {id}.</p> : null}
      {plan.data ? <PlanInspectorBody plan={plan.data} /> : null}
    </aside>
  );
}

function PlanInspectorBody({ plan }: { plan: PlanOut }) {
  const rows: [string, string][] = [
    ["Status", plan.status],
    ["Side", `${plan.side} ${plan.symbol}`],
    ["Reference", price(plan.reference_price)],
    ["Target weight", pct(Number(plan.target_weight))],
    ["Stop", price(plan.stop_price)],
    ["Worst case", exactUsd(plan.worst_case_loss)],
    ["Estimated fees", exactUsd(plan.est_fees)],
    ["Expires", `${plan.expires_at.slice(0, 16).replace("T", " ")}Z`],
  ];
  return (
    <>
      <p className="inspector-drawer__rationale">{plan.rationale}</p>
      <table className="kv-table">
        <tbody>
          {rows.map(([key, value]) => (
            <tr key={key}>
              <td className="muted">{key}</td>
              <td>{value}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {plan.entry_orders.length > 0 ? (
        <div className="table-wrap">
          <table className="blotter">
            <thead>
              <tr>
                <th>Side</th>
                <th>Type</th>
                <th className="num">Price</th>
                <th className="num">Qty</th>
              </tr>
            </thead>
            <tbody>
              {plan.entry_orders.map((order, index) => (
                <tr key={`${order.side}-${order.type}-${index}`}>
                  <td>{order.side}</td>
                  <td>{order.type}</td>
                  <td className="num">{order.price ? price(order.price) : "market"}</td>
                  <td className="num">{fmtQty(order.quantity)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </>
  );
}

function FundingWatch({ funding }: { funding: FundingOut | undefined }) {
  if (!funding) return <span className="muted">Funding watch unavailable.</span>;
  return (
    <div className="funding-watch" aria-label="Funding watch">
      <span className="mini-stat__k">Funding Watch</span>
      {funding.rates.length === 0 ? (
        <span className="muted">no funding rates recorded yet</span>
      ) : (
        funding.rates.map((rate) => (
          <span key={`${rate.symbol}-${rate.venue}`} className="mono">
            {rate.symbol} {pct(Number(rate.annual_rate))}/yr · {rate.venue} · {timeAgo(rate.time, new Date())}
          </span>
        ))
      )}
      <span className="mono dim">T-bill {pct(funding.t_bill_rate)}</span>
    </div>
  );
}

function OpenOrdersTable({
  orders,
  onPlan,
}: {
  orders: OpenOrderOut[];
  onPlan: (id: number) => void;
}) {
  const committed = orders.reduce(
    (sum, order) => sum + (order.price === null ? 0 : Number(order.quantity) * Number(order.price)),
    0,
  );
  return (
    <section className="strategy-subsection" aria-label="Resting open orders">
      <div className="strategy-subsection__head">
        <span className="mini-stat__k">Resting Open Orders</span>
        <span className="mono muted">{orders.length === 0 ? "none" : `${usd(committed)} committed`}</span>
      </div>
      {orders.length === 0 ? (
        <div className="empty-state">No open orders.</div>
      ) : (
        <div className="table-wrap">
          <table className="blotter">
            <thead>
              <tr>
                <th>Symbol</th>
                <th>Side</th>
                <th>Type</th>
                <th className="num">Price</th>
                <th className="num">Qty</th>
                <th className="num">Plan</th>
              </tr>
            </thead>
            <tbody>
              {orders.map((order) => (
                <tr key={order.id}>
                  <td><strong>{order.symbol}</strong></td>
                  <td>{order.side}</td>
                  <td>{order.type}</td>
                  <td className="num">{order.price ? price(order.price) : "market"}</td>
                  <td className="num">{fmtQty(order.quantity)}</td>
                  <td className="num">
                    {order.plan_id === null ? "—" : (
                      <button className="link-button" type="button" onClick={() => onPlan(order.plan_id as number)}>
                        Plan #{order.plan_id}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function SpotHoldingsTable({
  strategy,
  positions,
  onPlan,
}: {
  strategy: StrategyOut;
  positions: PositionOut[];
  onPlan: (id: number) => void;
}) {
  const sleeveEquity = Number(strategy.equity_usd ?? 0);
  const invested = positions.reduce((sum, position) => sum + Number(position.value_usd), 0);
  const cashWeight = sleeveEquity > 0 ? Math.max(0, 1 - invested / sleeveEquity) : 0;
  return (
    <section className="strategy-subsection" aria-label="Spot holdings">
      <div className="strategy-subsection__head">
        <span className="mini-stat__k">Spot Holdings</span>
        <span className="mono muted">{positions.length} assets</span>
      </div>
      {positions.length === 0 ? (
        <div className="empty-state">All cash. No spot holdings.</div>
      ) : (
        <div className="table-wrap">
          <table className="blotter">
            <thead>
              <tr>
                <th>Symbol</th>
                <th className="num">Qty</th>
                <th className="num">Weight</th>
                <th className="num">Entry</th>
                <th className="num">Mark</th>
                <th className="num">Unrl PnL</th>
                <th className="num">Plan</th>
              </tr>
            </thead>
            <tbody>
              {positions.map((position) => {
                const weight = sleeveEquity > 0 ? Number(position.value_usd) / sleeveEquity : position.share;
                const pnl = position.unrealised_gain_usd === null ? null : Number(position.unrealised_gain_usd);
                return (
                  <tr key={position.symbol}>
                    <td><strong>{position.symbol}</strong></td>
                    <td className="num">{fmtQty(position.quantity)}</td>
                    <td className="num">{pct(weight)}</td>
                    <td className="num">{price(position.avg_cost)}</td>
                    <td className="num">{price(position.price)}</td>
                    <td className={`num ${pnl !== null && pnl >= 0 ? "gain" : pnl !== null ? "loss" : ""}`}>
                      {signedUsd(pnl)}
                    </td>
                    <td className="num">
                      {position.plan_id === null ? "—" : (
                        <button className="link-button" type="button" onClick={() => onPlan(position.plan_id as number)}>
                          Plan #{position.plan_id}
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
              <tr>
                <td className="muted">USD Cash</td>
                <td className="num muted">—</td>
                <td className="num muted">{pct(cashWeight)}</td>
                <td className="num muted">—</td>
                <td className="num muted">—</td>
                <td className="num muted">$0.00</td>
                <td className="num muted">—</td>
              </tr>
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function SpotCard({
  strategy,
  positions,
  orders,
  funding,
  onPlan,
}: {
  strategy: StrategyOut;
  positions: PositionOut[];
  orders: OpenOrderOut[];
  funding: FundingOut | undefined;
  onPlan: (id: number) => void;
}) {
  return (
    <section className="card col-6 strategy-card" aria-label="Core Spot strategy detail">
      <div className="card__head">
        <div className="card__title">
          <span className="swatch" style={{ background: "var(--accent-spot)" }} />
          Core Spot · regime_composite (80% Target)
        </div>
        {modeBadge(strategy.mode)}
      </div>
      <div className="sleeve-card__metrics">
        <MiniStat label="Book Equity" value={usd(strategy.equity_usd)} />
        <MiniStat label="Total Return" value={signedPct(strategy.return_pct)} tone={(strategy.return_pct ?? 0) >= 0 ? "gain" : "loss"} />
        <MiniStat label="Max DD / -35%" value={`${pct(strategy.worst_drawdown_pct)} / ${pct(strategy.risk_limit_pct, 0)}`} />
      </div>
      <SpotHoldingsTable strategy={strategy} positions={positions} onPlan={onPlan} />
      <OpenOrdersTable orders={orders} onPlan={onPlan} />
      <FundingWatch funding={funding} />
    </section>
  );
}

function flatGateText(strategy: StrategyOut): string {
  if (strategy.gate.quit_dd_breached) return "Options flat: Davey quit-point drawdown breached.";
  if (strategy.gate.note) return `Options flat: ${strategy.gate.note}`;
  return "Options flat: volatility gate or regime gate is closed.";
}

function normalizedOptionPosition(position: StrategyPositionOut): StrategyPositionOut {
  return {
    ...position,
    max_risk_pct: position.max_risk_pct === null ? null : normalizedPercent(position.max_risk_pct),
    tp_progress_pct: position.tp_progress_pct === null ? null : normalizedPercent(position.tp_progress_pct),
  };
}

function OptionsCard({ strategy }: { strategy: StrategyOut }) {
  const openCycle = strategy.open_positions.find((position) => position.kind === "option_cycle");
  const winRate = strategy.closed_trades === 0 ? null : strategy.winning_trades / strategy.closed_trades;
  const quitHeadroom = strategy.risk_headroom_pct;
  return (
    <section className="card col-6 strategy-card" aria-label="VRP Options strategy detail">
      <div className="card__head">
        <div className="card__title">
          <span className="swatch" style={{ background: "var(--accent-options)" }} />
          VRP Options · vrp_regime_options (20% Target)
        </div>
        <div className="strategy-card__badges">
          <span className={`pill ${strategy.gate.dvol_gate_passed ? "pill--gain" : "pill--warn"}`}>{dvolText(strategy.gate.dvol)}</span>
          <span className={`pill ${strategy.gate.dvol_gate_passed ? "pill--gain" : "pill--warn"}`}>{percentileText(strategy.gate.dvol_pct)}</span>
          {modeBadge(strategy.mode)}
        </div>
      </div>
      <div className="sleeve-card__metrics">
        <MiniStat label="Book Equity" value={usd(strategy.equity_usd)} />
        <MiniStat label="Total Return" value={signedPct(strategy.return_pct)} tone={(strategy.return_pct ?? 0) >= 0 ? "gain" : "loss"} />
        <MiniStat label="DD / -8.6% Quit" value={`${pct(strategy.drawdown_pct)} / ${pct(strategy.risk_limit_pct)}`} />
      </div>
      {openCycle ? (
        <OptionPayoffStrip position={normalizedOptionPosition(openCycle)} />
      ) : (
        <div className="flat-option" data-testid="flat-options-state">
          <span className="pill pill--warn">OPTIONS FLAT</span>
          <span>{flatGateText(strategy)}</span>
        </div>
      )}
      <div className="sleeve-card__metrics sleeve-card__metrics--four">
        <MiniStat label="Win Rate" value={winRate === null ? "—" : `${pct(winRate, 1)} (${strategy.winning_trades}/${strategy.closed_trades})`} tone="gain" />
        <MiniStat label="Fees Paid" value={exactUsd(strategy.fees_usd)} />
        <MiniStat label="Collateral APY" value="4.0%" />
        <MiniStat label="Quit Headroom" value={quitHeadroom === null ? "—" : `${(quitHeadroom * 100).toFixed(1)} pp`} tone="gain" />
      </div>
      <section className="strategy-subsection" aria-label="Closed option cycles">
        <div className="strategy-subsection__head">
          <span className="mini-stat__k">Closed Option Cycles</span>
          <span className="mono muted">{strategy.recent_closed.length} recent</span>
        </div>
        {strategy.recent_closed.length === 0 ? (
          <div className="empty-state">No closed option cycles yet.</div>
        ) : (
          <div className="table-wrap">
            <table className="blotter blotter--right">
              <thead>
                <tr>
                  <th>Closed</th>
                  <th>Structure</th>
                  <th className="num">DVOL</th>
                  <th className="num">Exit Reason</th>
                  <th className="num">Realized PnL</th>
                </tr>
              </thead>
              <tbody>
                {strategy.recent_closed.map((trade) => {
                  const pnl = trade.pnl_usd === null ? null : Number(trade.pnl_usd);
                  return (
                    <tr key={`${trade.closed_at}-${trade.structure ?? "cycle"}`}>
                      <td className="mono muted">{dayOnly(trade.closed_at)}</td>
                      <td><span className="pill pill--opt">{trade.structure ?? "—"}</span></td>
                      <td className="num">{trade.dvol_entry === null ? "—" : `${normalizedPercent(trade.dvol_entry)?.toFixed(0)}%`}</td>
                      <td className="num">{trade.exit_reason ?? "—"}</td>
                      <td className={`num ${pnl !== null && pnl >= 0 ? "gain" : pnl !== null ? "loss" : ""}`}>{signedUsd(pnl)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </section>
  );
}

type SleeveChartRow = {
  day: string;
  spotEquity: number | null;
  optionsEquity: number | null;
  optionsDrawdown: number | null;
};

function moneyTick(value: number): string {
  return `$${(value / 1000).toFixed(1)}k`;
}

function SleeveChart({ spot, options }: { spot: StrategyOut; options: StrategyOut }) {
  const rows = useMemo<SleeveChartRow[]>(() => {
    const spotByDay = new Map(spot.series.map((point) => [point.day, point]));
    const optionsByDay = new Map(options.series.map((point) => [point.day, point]));
    const days = Array.from(new Set([...spotByDay.keys(), ...optionsByDay.keys()])).sort();
    return days.map((day) => {
      const spotPoint = spotByDay.get(day);
      const optionsPoint = optionsByDay.get(day);
      return {
        day,
        spotEquity: spotPoint ? Number(spotPoint.equity_usd) : null,
        optionsEquity: optionsPoint ? Number(optionsPoint.equity_usd) : null,
        optionsDrawdown: optionsPoint ? optionsPoint.drawdown_pct * 100 : null,
      };
    });
  }, [spot, options]);

  return (
    <section className="card col-12" aria-label="Sleeve equity and underwater drawdown">
      <div className="card__head">
        <div>
          <div className="card__title">Sleeve Equity &amp; Underwater Drawdown</div>
          <div className="dim strategy-chart__sub">Core spot and VRP options equity with Davey options quit-point headroom</div>
        </div>
        <span className="pill pill--loss">QUIT -8.6%</span>
      </div>
      {rows.length === 0 ? (
        <div className="empty-state">No sleeve equity history yet.</div>
      ) : (
        <div className="chart-frame">
          <ResponsiveContainer width="100%" height={280}>
            <ComposedChart data={rows} margin={{ top: 8, right: 10, bottom: 0, left: 4 }}>
              <CartesianGrid stroke="rgba(148,163,184,0.09)" strokeDasharray="3 3" />
              <XAxis dataKey="day" tick={{ fontSize: 11 }} minTickGap={28} />
              <YAxis yAxisId="equity" tick={{ fontSize: 11 }} width={66} tickFormatter={moneyTick} domain={["auto", "auto"]} />
              <YAxis yAxisId="dd" orientation="right" tick={{ fontSize: 11 }} width={44} domain={[-10, 0]} tickFormatter={(value: number) => `${value.toFixed(0)}%`} />
              <Tooltip content={<ChartTooltip />} />
              <ReferenceLine
                yAxisId="dd"
                y={-8.6}
                stroke="#f43f5e"
                strokeDasharray="5 4"
                label={{ value: "Davey Quit -8.6%", position: "insideBottomRight", fill: "#f43f5e", fontSize: 10 }}
              />
              <Area yAxisId="dd" type="monotone" dataKey="optionsDrawdown" name="Options Underwater DD" stroke="#f43f5e" strokeWidth={1.8} fill="rgba(244,63,94,0.14)" dot={false} isAnimationActive={false} />
              <Line yAxisId="equity" type="monotone" dataKey="spotEquity" name="Core Spot Equity" stroke="#38bdf8" strokeWidth={2.2} dot={false} isAnimationActive={false} />
              <Line yAxisId="equity" type="monotone" dataKey="optionsEquity" name="VRP Options Equity" stroke="#a78bfa" strokeWidth={2.2} dot={false} isAnimationActive={false} />
            </ComposedChart>
          </ResponsiveContainer>
          <div className="chart-legend">
            <span><span className="swatch" style={{ background: "#38bdf8" }} />Core Spot Equity</span>
            <span><span className="swatch" style={{ background: "#a78bfa" }} />VRP Options Equity</span>
            <span><span className="swatch" style={{ background: "#f43f5e" }} />Options underwater DD / quit</span>
          </div>
        </div>
      )}
    </section>
  );
}

export function Strategies() {
  const strategies = useQuery({ queryKey: ["strategies"], queryFn: api.strategies });
  const positions = useQuery({ queryKey: ["positions"], queryFn: api.positions });
  const openOrders = useQuery({ queryKey: ["openOrders"], queryFn: api.openOrders });
  const funding = useQuery({ queryKey: ["funding"], queryFn: api.funding });
  const [planId, setPlanId] = useState<number | null>(null);

  if (strategies.isLoading || positions.isLoading || openOrders.isLoading || funding.isLoading) {
    return <p>Loading…</p>;
  }
  if (strategies.isError || !strategies.data) return <p>Could not load strategies.</p>;
  if (positions.isError || !positions.data) return <p>Could not load positions.</p>;
  if (openOrders.isError || !openOrders.data) return <p>Could not load open orders.</p>;

  const spot = strategies.data.strategies.find((strategy) => strategy.id === "regime_composite") ??
    strategies.data.strategies.find((strategy) => strategy.sleeve_type === "spot");
  const options = strategies.data.strategies.find((strategy) => strategy.id === "vrp_regime_options") ??
    strategies.data.strategies.find((strategy) => strategy.sleeve_type === "options");
  if (!spot || !options) return <p>Unified strategy registry is incomplete.</p>;

  return (
    <div className="page strategies-page">
      <div className="grid-12">
        <SpotCard
          strategy={spot}
          positions={positions.data}
          orders={openOrders.data}
          funding={funding.data}
          onPlan={setPlanId}
        />
        <OptionsCard strategy={options} />
        <SleeveChart spot={spot} options={options} />
      </div>
      {planId !== null ? <PlanInspector id={planId} onClose={() => setPlanId(null)} /> : null}
    </div>
  );
}
