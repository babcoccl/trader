import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../api/client";

export const STALE_HEARTBEAT_MS = 5 * 60 * 1000;

function heartbeatAge(ms: number): string {
  const seconds = Math.max(0, Math.floor(ms / 1000));
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m`;
  return `${Math.floor(minutes / 60)}h`;
}

function staleServiceNames(
  services: { name: string; status: string; last_heartbeat_at: string | null }[],
  now: Date,
) {
  return services
    .filter(
      (service) =>
        service.status !== "ok" ||
        service.last_heartbeat_at === null ||
        now.getTime() - Date.parse(service.last_heartbeat_at) > STALE_HEARTBEAT_MS,
    )
    .map((service) => service.name);
}

export function TopBar() {
  const queryClient = useQueryClient();
  const [alarms, setAlarms] = useState<Record<string, string>>({});
  const [now, setNow] = useState(() => new Date());
  const status = useQuery({
    queryKey: ["status"],
    queryFn: api.status,
    refetchInterval: 30_000,
  });
  const rules = useQuery({ queryKey: ["rules"], queryFn: api.rules, refetchInterval: 30_000 });
  const strategies = useQuery({
    queryKey: ["strategies"],
    queryFn: api.strategies,
    refetchInterval: 30_000,
  });

  useEffect(() => {
    const source = new EventSource("/api/stream");
    const refresh = () => {
      void queryClient.invalidateQueries();
    };
    const alarmHandler = (event: Event) => {
      let data: { key?: string; message?: string; kind?: string } = {};
      try {
        data = JSON.parse((event as MessageEvent).data) as typeof data;
      } catch {
        // Malformed payloads still need visible safety framing.
      }
      const key = data.key ?? "alarm";
      setAlarms((previous) => {
        const next = { ...previous };
        if (event.type === "alarm_cleared" || data.kind === "alarm_cleared") delete next[key];
        else next[key] = data.message ?? "alarm";
        return next;
      });
      refresh();
    };
    source.addEventListener("alarm", alarmHandler);
    source.addEventListener("alarm_cleared", alarmHandler);
    for (const eventName of ["status", "decision", "plan", "fill"]) {
      source.addEventListener(eventName, refresh);
    }
    return () => source.close();
  }, [queryClient]);

  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    if (status.data) document.documentElement.dataset.mode = status.data.mode;
  }, [status.data]);

  if (status.isLoading) {
    return (
      <>
        <div className="mode-stripe" />
        <header className="topbar">
          <div className="topbar__inner">
            <div className="brand">
              <div className="brand__logo">T</div>
              <span className="brand__name">Trader</span>
            </div>
            <div className="telemetry"><span className="chip">Connecting…</span></div>
          </div>
        </header>
      </>
    );
  }

  if (status.isError || !status.data) {
    return (
      <>
        <div className="mode-stripe" />
        <header className="topbar topbar--problem">
          <div className="topbar__inner">
            <div className="brand">
              <div className="brand__logo">T</div>
              <span className="brand__name">Trader</span>
            </div>
            <div className="telemetry"><span className="chip chip--problem"><strong>PROBLEM</strong> cannot reach API</span></div>
          </div>
        </header>
      </>
    );
  }

  const s = status.data;
  const stale = staleServiceNames(s.services, now);
  const heartbeatTimes = s.services
    .map((service) => service.last_heartbeat_at)
    .filter((value): value is string => value !== null)
    .map((value) => Date.parse(value));
  const newestHeartbeat = heartbeatTimes.length > 0 ? Math.max(...heartbeatTimes) : null;
  const heartbeat = newestHeartbeat === null ? "—" : heartbeatAge(now.getTime() - newestHeartbeat);
  const btc = rules.data?.assets.find((asset) => asset.symbol === "BTC-USD") ?? rules.data?.assets[0];
  const btcText = btc
    ? `${(btc.regime?.trend ?? "unknown").toUpperCase()} ${btc.rules_positive ?? "—"}/9`
    : "—";
  const optionStrategy = strategies.data?.strategies.find((strategy) => strategy.sleeve_type === "options");
  const dvol = optionStrategy?.gate.dvol;
  const dvolPct = optionStrategy?.gate.dvol_pct;
  const dvolText =
    dvol === undefined || dvol === null
      ? "—"
      : `${(dvol * 100).toFixed(1)} · P${dvolPct === undefined || dvolPct === null ? "—" : (dvolPct * 100).toFixed(0)}`;

  let badge = "RUNNING";
  let problem: string | null = null;
  if (s.halted) {
    badge = "HALTED";
    problem = s.halt_reason ?? "halted";
  }
  if (stale.length > 0) {
    badge = "PROBLEM";
    problem = `${stale.join(", ")} heartbeat stale or failing`;
  }
  const openAlarms = Object.values(alarms);
  if (openAlarms.length > 0) {
    badge = "PROBLEM";
    problem = openAlarms.join(" ");
  }

  const modeText = s.mode === "live" ? "LIVE · REAL CAPITAL" : "PAPER · SIMULATED";
  const stateClass = problem ? "chip--problem" : s.halted ? "chip--warn" : "chip--gain";

  return (
    <>
      <div className="mode-stripe" />
      <header className={`topbar ${problem ? "topbar--problem" : ""}`}>
        <div className="topbar__inner">
          <div className="brand">
            <div className="brand__logo">T</div>
            <span className="brand__name">Trader</span>
            <span className="mode-pill">
              <span className="mode-pill__dot" />
              <span>{modeText}</span>
            </span>
          </div>

          <div className="telemetry" aria-label="Live telemetry">
            <span className={`chip ${stale.length > 0 ? "chip--problem" : ""}`}>HB <strong>{heartbeat}</strong></span>
            <span className={`chip ${btcText.includes("UPTREND") ? "chip--gain" : ""}`}>BTC <strong>{btcText}</strong></span>
            <span className="chip">DVOL <strong>{dvolText}</strong></span>
            <span className="chip">DD <strong className={s.drawdown <= s.halt_at ? "gain" : "loss"}>{(-Math.abs(s.drawdown) * 100).toFixed(1)}%</strong> <span className="dim">/ -35%</span></span>
            <span className={`chip ${stateClass}`} title={problem ?? undefined}><strong>{badge}</strong>{problem ? <span>{problem}</span> : null}</span>
          </div>
        </div>
      </header>
    </>
  );
}
