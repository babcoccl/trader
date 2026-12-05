export function Sparkline({
  values,
  width = 64,
  height = 18,
  label = "sparkline",
}: {
  values: number[];
  width?: number;
  height?: number;
  label?: string;
}) {
  if (values.length === 0) {
    return <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-label={label} />;
  }
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const inset = 1;
  const usableWidth = width - inset * 2;
  const usableHeight = height - inset * 2;
  const points = values
    .map((value, index) => {
      const x = inset + (index / Math.max(1, values.length - 1)) * usableWidth;
      const y = inset + (1 - (value - min) / span) * usableHeight;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
  const rising = values[values.length - 1] >= values[0];
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-label={label}>
      <polyline
        fill="none"
        stroke={rising ? "var(--accent-gain)" : "var(--accent-loss)"}
        strokeWidth="1.6"
        points={points}
      />
    </svg>
  );
}
