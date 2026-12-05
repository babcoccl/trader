import { useState } from "react";
import type { SubsidyOut } from "../api/client";
import { fmtQty } from "../lib/format";
import { usd } from "../lib/time";

const SUBSIDY_CSS = `
.subsidy-strip {
  background: var(--bg-inset);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  overflow: hidden;
  margin-top: auto;
}
.subsidy-strip__head {
  width: 100%;
  min-height: 38px;
  background: transparent;
  border: none;
  color: var(--text-primary);
  padding: 8px 12px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  cursor: pointer;
  font-family: var(--font-sans);
  font-size: 12px;
  text-align: left;
}
.subsidy-strip__head:hover { background: rgba(148, 163, 184, 0.05); }
.subsidy-strip__summary {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  min-width: 0;
}
.subsidy-strip__body {
  padding: 10px 12px 12px;
  border-top: 1px solid var(--border-subtle);
  display: flex;
  flex-direction: column;
  gap: 9px;
}
.subsidy-strip__progress {
  height: 6px;
  border-radius: 999px;
  background: var(--bg-canvas);
  border: 1px solid var(--border-subtle);
  overflow: hidden;
}
.subsidy-strip__progress-fill {
  height: 100%;
  background: var(--accent-primary);
  border-radius: 999px;
}
.subsidy-strip__chips { display: flex; gap: 6px; flex-wrap: wrap; }
.subsidy-strip__metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
  border-top: 1px solid var(--border-subtle);
  padding-top: 8px;
}
.subsidy-strip__fills {
  border-top: 1px solid var(--border-subtle);
  padding-top: 8px;
  overflow-x: auto;
}
.subsidy-strip__fills table {
  width: 100%;
  border-collapse: collapse;
  font-size: 11px;
}
.subsidy-strip__fills th,
.subsidy-strip__fills td {
  padding: 4px 6px;
  border-bottom: 1px solid var(--border-subtle);
  text-align: right;
  white-space: nowrap;
}
.subsidy-strip__fills th:first-child,
.subsidy-strip__fills td:first-child { text-align: left; }
.subsidy-strip__fills th {
  color: var(--text-muted);
  font-size: 9px;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}
@media (max-width: 760px) {
  .subsidy-strip__metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
`;

function cents(value: string | number): string {
  return Number(value).toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function statusTone(status: SubsidyOut["status"]): string {
  if (status === "active") return "pill--gain";
  if (status === "throttled") return "pill--warn";
  return "pill--loss";
}

export function SubsidyStrip({
  subsidy,
  defaultExpanded = false,
}: {
  subsidy: SubsidyOut | undefined;
  defaultExpanded?: boolean;
}) {
  const [expanded, setExpanded] = useState(defaultExpanded);
  const pct = Math.max(0, Math.min(100, (subsidy?.progress_pct ?? 0) * 100));

  return (
    <div className={`subsidy-strip ${expanded ? "open" : ""}`}>
      <style>{SUBSIDY_CSS}</style>
      <button
        className="subsidy-strip__head"
        type="button"
        aria-expanded={expanded}
        onClick={() => setExpanded((value) => !value)}
      >
        <span className="subsidy-strip__summary">
          <span className={`pill ${statusTone(subsidy?.status ?? "disabled")}`}>
            {(subsidy?.status ?? "disabled").toUpperCase()}
          </span>
          <strong>Fee-Tier Subsidy</strong>
          <span className="mono muted">
            {subsidy
              ? `${subsidy.tier} · ${usd(subsidy.trailing_30d_volume_usd)} / ${usd(
                  subsidy.target_volume_usd,
                )} (${pct.toFixed(0)}%)`
              : "Loading…"}
          </span>
        </span>
        <span className="mono dim">{expanded ? "▴ Less" : "▾ Details"}</span>
      </button>
      {expanded ? (
        <div className="subsidy-strip__body">
          {!subsidy ? (
            <span className="muted">Could not load subsidy status.</span>
          ) : (
            <>
              <div
                className="subsidy-strip__progress"
                role="progressbar"
                aria-label="Fee-tier progress"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={pct}
              >
                <div className="subsidy-strip__progress-fill" style={{ width: `${pct}%` }} />
              </div>
              <div className="kpi__sub">
                <span className="mono">
                  ADX(4h): {subsidy.adx === null ? "—" : subsidy.adx.toFixed(1)} &lt;{" "}
                  {subsidy.adx_max.toFixed(0)} {subsidy.adx !== null && subsidy.adx < subsidy.adx_max ? "✓" : "✕"}
                </span>
                <span className="mono">
                  30d Net:{" "}
                  <strong className={Number(subsidy.booster_net_pnl_30d_usd) >= 0 ? "gain" : "loss"}>
                    {cents(subsidy.booster_net_pnl_30d_usd)}
                  </strong>
                </span>
                <span className="mono">Expiring 5d: {usd(subsidy.expiring_5d_volume_usd)}</span>
              </div>
              <div className="subsidy-strip__chips">
                {subsidy.gates.map((gate) => (
                  <span
                    key={gate.name}
                    className={`pill ${gate.passed ? "pill--gain" : "pill--loss"}`}
                    title={gate.detail}
                  >
                    {gate.passed ? "✓" : "✕"} {gate.name}: {gate.detail}
                  </span>
                ))}
              </div>
              <div className="muted">{subsidy.reason}</div>
              <div className="subsidy-strip__metrics">
                <div>
                  <div className="mini-stat__k">Remaining</div>
                  <div className="mini-stat__v">{usd(subsidy.remaining_to_target_usd)}</div>
                </div>
                <div>
                  <div className="mini-stat__k">Trades</div>
                  <div className="mini-stat__v">{subsidy.booster_trades_30d}</div>
                </div>
                <div>
                  <div className="mini-stat__k">Volume</div>
                  <div className="mini-stat__v">{usd(subsidy.booster_volume_30d_usd)}</div>
                </div>
                <div>
                  <div className="mini-stat__k">Fees</div>
                  <div className="mini-stat__v">{cents(subsidy.booster_fees_30d_usd)}</div>
                </div>
                <div>
                  <div className="mini-stat__k">Open Orders</div>
                  <div className="mini-stat__v">{usd(subsidy.open_orders_usd)}</div>
                </div>
                <div>
                  <div className="mini-stat__k">Daily Cap</div>
                  <div className="mini-stat__v">
                    {usd(subsidy.today_booster_volume_usd)} / {usd(subsidy.daily_cap_usd)}
                  </div>
                </div>
                <div>
                  <div className="mini-stat__k">Projected 30d</div>
                  <div className="mini-stat__v">{usd(subsidy.projected_30d_volume_usd)}</div>
                </div>
                <div>
                  <div className="mini-stat__k">Rates</div>
                  <div className="mini-stat__v">
                    {subsidy.maker_bps}/{subsidy.taker_bps} bps
                  </div>
                </div>
              </div>
              <div className="subsidy-strip__fills">
                <div className="mini-stat__k">Recent Ping-Pong Fills</div>
                {subsidy.recent_fills.length === 0 ? (
                  <div className="muted">No ping-pong fills yet.</div>
                ) : (
                  <table>
                    <thead>
                      <tr>
                        <th>Time</th>
                        <th>Side</th>
                        <th>Price</th>
                        <th>Qty</th>
                        <th>Cost</th>
                        <th>Fee</th>
                        <th>PnL</th>
                      </tr>
                    </thead>
                    <tbody>
                      {subsidy.recent_fills.slice(0, 5).map((fill, index) => (
                        <tr key={`${fill.time}-${index}`}>
                          <td>{fill.time.slice(5, 16).replace("T", " ")}Z</td>
                          <td>{fill.side}</td>
                          <td>{cents(fill.price)}</td>
                          <td>{fmtQty(fill.quantity)}</td>
                          <td>{cents(fill.notional_usd)}</td>
                          <td>{cents(fill.fee_usd)}</td>
                          <td className={Number(fill.pnl_usd) >= 0 ? "gain" : "loss"}>
                            {cents(fill.pnl_usd)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            </>
          )}
        </div>
      ) : null}
    </div>
  );
}
