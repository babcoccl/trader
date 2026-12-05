import type { ReactNode } from "react";

export function KpiCard({
  label,
  value,
  delta,
  deltaTone,
  badge,
  children,
  footer,
}: {
  label: string;
  value: ReactNode;
  delta?: ReactNode;
  deltaTone?: "gain" | "loss" | "warn" | "muted";
  badge?: ReactNode;
  children?: ReactNode;
  footer?: ReactNode;
}) {
  const tone =
    deltaTone ??
    (typeof delta === "string" && delta.trim().startsWith("-") ? "loss" : "gain");
  return (
    <section className="card card--compact kpi-card">
      <div className="card__head">
        <span className="card__label">{label}</span>
        {badge ? <span className="kpi-card__badge">{badge}</span> : null}
      </div>
      <div className="kpi__row">
        <span className="kpi__val mono">{value}</span>
        {delta ? <span className={`kpi__delta ${tone}`}>{delta}</span> : null}
      </div>
      {children}
      {footer ? <div className="kpi__sub">{footer}</div> : null}
    </section>
  );
}
