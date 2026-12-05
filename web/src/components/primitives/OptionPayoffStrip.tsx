import type { StrategyPositionOut } from "../../api/client";

const X_MIN = 20;
const X_MAX = 620;
const AXIS_Y = 30;

function money(value: number | null): string {
  if (value === null || Number.isNaN(value)) return "—";
  return `$${value.toLocaleString("en-US", { maximumFractionDigits: 2 })}`;
}

function strikeText(value: number): string {
  return `$${value.toLocaleString("en-US", { maximumFractionDigits: 1 })}`;
}

function Zone({
  x1,
  x2,
  fill,
  radius = false,
}: {
  x1: number;
  x2: number;
  fill: string;
  radius?: boolean;
}) {
  if (x2 <= x1) return null;
  return <rect x={x1} y={24} width={x2 - x1} height={12} rx={radius ? 3 : 0} fill={fill} />;
}

function Marker({ x, color, label, major = false }: { x: number; color: string; label: string; major?: boolean }) {
  return (
    <g>
      <line x1={x} y1={16} x2={x} y2={44} stroke={color} strokeWidth={major ? 2.5 : 2} />
      <text
        x={x}
        y={12}
        fill={color}
        fontFamily="var(--font-mono)"
        fontSize={9}
        textAnchor="middle"
      >
        {label}
      </text>
    </g>
  );
}

export function OptionPayoffStrip({ position }: { position: StrategyPositionOut }) {
  if (position.kind !== "option_cycle" || position.legs.length === 0) {
    return (
      <div className="option-strip option-strip--empty">
        <span className="muted">No open defined-risk option cycle legs.</span>
      </div>
    );
  }

  const puts = position.legs.filter((leg) => leg.side === "put").sort((a, b) => a.strike - b.strike);
  const calls = position.legs.filter((leg) => leg.side === "call").sort((a, b) => a.strike - b.strike);
  const longPut = puts.find((leg) => !leg.is_short) ?? puts[0];
  const shortPut = [...puts].reverse().find((leg) => leg.is_short) ?? puts[puts.length - 1];
  const shortCall = calls.find((leg) => leg.is_short) ?? calls[0];
  const longCall = [...calls].reverse().find((leg) => !leg.is_short) ?? calls[calls.length - 1];
  const isCondor = position.structure === "iron_condor" && shortCall && longCall;
  if (!longPut || !shortPut) {
    return (
      <div className="option-strip option-strip--empty">
        <span className="muted">No open defined-risk option cycle legs.</span>
      </div>
    );
  }

  const spot = Number(position.mark_price ?? position.entry_price ?? 0) || undefined;
  const strikes = position.legs.map((leg) => leg.strike);
  const rawMin = Math.min(...strikes, spot ?? Number.POSITIVE_INFINITY);
  const rawMax = Math.max(...strikes, spot ?? Number.NEGATIVE_INFINITY);
  const width = Math.max(1, rawMax - rawMin);
  const domainMin = rawMin - width * 0.5;
  const domainMax = rawMax + width * 0.5;
  const xFor = (strike: number) =>
    X_MIN + ((strike - domainMin) / (domainMax - domainMin)) * (X_MAX - X_MIN);

  const lp = xFor(longPut.strike);
  const sp = xFor(shortPut.strike);
  const sc = isCondor ? xFor(shortCall.strike) : undefined;
  const lc = isCondor ? xFor(longCall.strike) : undefined;
  const spotX = spot === undefined ? undefined : xFor(spot);
  const zones = isCondor && sc !== undefined && lc !== undefined
    ? [
        { x1: X_MIN, x2: lp, fill: "rgba(244,63,94,0.22)", radius: true },
        { x1: lp, x2: sp, fill: "rgba(245,158,11,0.24)" },
        { x1: sp, x2: sc, fill: "rgba(16,185,129,0.22)" },
        { x1: sc, x2: lc, fill: "rgba(245,158,11,0.24)" },
        { x1: lc, x2: X_MAX, fill: "rgba(244,63,94,0.22)", radius: true },
      ]
    : [
        { x1: X_MIN, x2: lp, fill: "rgba(244,63,94,0.22)", radius: true },
        { x1: lp, x2: sp, fill: "rgba(245,158,11,0.24)" },
        { x1: sp, x2: X_MAX, fill: "rgba(16,185,129,0.22)", radius: true },
      ];

  return (
    <div className="option-strip">
      <div className="option-strip__meta">
        <div className="option-strip__title">
          <span className="pill pill--opt">
            {position.symbol} · {position.dte_days ?? "—"}-DTE {(position.structure ?? "option cycle").replaceAll("_", " ").toUpperCase()}
          </span>
          {position.expiry ? (
            <span className="mono muted option-strip__expiry">
              Exp {position.expiry} ({position.dte_days ?? "—"}d left)
            </span>
          ) : null}
        </div>
        {position.unrealized_pnl_usd ? (
          <span className={`mono ${Number(position.unrealized_pnl_usd) >= 0 ? "gain" : "loss"}`}>
            MTM {Number(position.unrealized_pnl_usd) >= 0 ? "+" : ""}${Number(position.unrealized_pnl_usd).toFixed(2)}
          </span>
        ) : null}
      </div>

      <svg viewBox="0 0 640 62" width="100%" height="62" role="img" aria-label="Option strike range visualizer">
        <line x1={X_MIN} y1={AXIS_Y} x2={X_MAX} y2={AXIS_Y} stroke="rgba(148,163,184,0.22)" strokeWidth={2} />
        {zones.map((zone, index) => (
          <Zone key={index} {...zone} />
        ))}
        <Marker x={lp} color="#94a3b8" label={`10Δ LP ${strikeText(longPut.strike)}`} />
        <Marker x={sp} color="#a78bfa" label={`20Δ SP ${strikeText(shortPut.strike)}`} major />
        {isCondor && sc !== undefined && lc !== undefined ? (
          <>
            <Marker x={sc} color="#a78bfa" label={`20Δ SC ${strikeText(shortCall.strike)}`} major />
            <Marker x={lc} color="#94a3b8" label={`10Δ LC ${strikeText(longCall.strike)}`} />
          </>
        ) : null}
        {spotX !== undefined ? (
          <g>
            <circle cx={spotX} cy={AXIS_Y} r={6} fill="#38bdf8" stroke="#0b0f14" strokeWidth={2} />
            <text
              x={spotX}
              y={56}
              fill="#38bdf8"
              fontFamily="var(--font-mono)"
              fontSize={10}
              fontWeight={700}
              textAnchor="middle"
            >
              SPOT {strikeText(spot ?? 0)}
            </text>
          </g>
        ) : null}
        <text x={Math.max(48, lp - 48)} y={56} fill="#f43f5e" fontFamily="var(--font-mono)" fontSize={9} textAnchor="middle">
          MAX RISK {position.max_risk_pct ?? "—"}%
        </text>
        <text x={Math.min(588, (isCondor && sc !== undefined ? sc : X_MAX) - 36)} y={12} fill="#10b981" fontFamily="var(--font-mono)" fontSize={9} textAnchor="middle">
          PROFIT ZONE
        </text>
      </svg>

      <div className="option-strip__stats">
        <div>
          <div className="mini-stat__k">Net Credit</div>
          <div className="mini-stat__v">{money(position.credit_per_unit)} / u</div>
        </div>
        <div>
          <div className="mini-stat__k">MTM Debit</div>
          <div className="mini-stat__v">{money(position.mtm_debit_per_unit)} / u</div>
        </div>
        <div>
          <div className="mini-stat__k">Max Risk Cap</div>
          <div className="mini-stat__v">{position.max_risk_pct === null ? "—" : `${position.max_risk_pct.toFixed(1)}%`}</div>
        </div>
        <div>
          <div className="mini-stat__k">50% TP Progress</div>
          <div className="mini-stat__v gain">
            {position.tp_progress_pct === null ? "—" : `${position.tp_progress_pct.toFixed(0)}% reached`}
          </div>
        </div>
      </div>
    </div>
  );
}
