export function LimitGauge({
  label,
  valueText,
  pct,
  fillColor,
  tickPct,
}: {
  label: string;
  valueText: string;
  pct: number;
  fillColor: string;
  tickPct?: number;
}) {
  const clamped = Math.max(0, Math.min(100, pct));
  const tick = tickPct === undefined ? undefined : Math.max(0, Math.min(100, tickPct));
  return (
    <div className="gauge">
      <div className="gauge__meta">
        <span>{label}</span>
        <span className="mono">{valueText}</span>
      </div>
      <div
        className="gauge__track"
        role="progressbar"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={clamped}
      >
        <div
          className="gauge__fill"
          style={{ width: `${clamped}%`, background: fillColor }}
        />
        {tick !== undefined ? (
          <span className="gauge__tick" data-testid="gauge-tick" style={{ left: `${tick}%` }} />
        ) : null}
      </div>
    </div>
  );
}
