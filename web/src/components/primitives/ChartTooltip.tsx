import type { TooltipProps } from "recharts";

function formatValue(value: unknown): string {
  if (typeof value === "number") {
    return value.toLocaleString("en-US", { maximumFractionDigits: 2 });
  }
  return String(value ?? "—");
}

export function ChartTooltip({ active, payload, label }: TooltipProps<number, string>) {
  if (!active || !payload || payload.length === 0) return null;
  return (
    <div className="chart-tooltip">
      <div className="chart-tooltip__label mono">{String(label ?? "")}</div>
      {payload.map((entry) => (
        <div className="chart-tooltip__row" key={String(entry.dataKey ?? entry.name)}>
          <span className="chart-tooltip__name">
            <span
              className="chart-tooltip__swatch"
              style={{ background: entry.color ?? "var(--accent-primary)" }}
            />
            {entry.name}
          </span>
          <span className="chart-tooltip__value num">{formatValue(entry.value)}</span>
        </div>
      ))}
    </div>
  );
}
