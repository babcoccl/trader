import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError, api, type YieldSummaryOut } from "./api/client";
import { TopBar } from "./components/TopBar";
import { Approvals } from "./pages/Approvals";
import { Backtest } from "./pages/Backtest";
import { Controls } from "./pages/Controls";
import { Journal } from "./pages/Journal";
import { Overview } from "./pages/Overview";
import { Rules } from "./pages/Rules";
import { Strategies } from "./pages/Strategies";
import { Yield } from "./pages/Yield";

type Tab =
  | "Command"
  | "Strategies"
  | "Yield"
  | "Approvals"
  | "Regime & Rules"
  | "Journal"
  | "Backtest Lab"
  | "Controls";

const OPERATIONAL_TABS: Tab[] = ["Command", "Strategies", "Yield", "Approvals", "Regime & Rules", "Journal"];
const UTILITY_TABS: Tab[] = ["Backtest Lab", "Controls"];

function Login({ onSuccess }: { onSuccess: () => void }) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const login = useMutation({
    mutationFn: api.login,
    onSuccess,
    onError: (e) =>
      setError(
        e instanceof ApiError && e.status === 401
          ? "Wrong password."
          : "Login failed; is the API up?",
      ),
  });
  return (
    <div className="login">
      <h1>Trader</h1>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          login.mutate(password);
        }}
      >
        <label htmlFor="password">Dashboard password</label>
        <input
          id="password"
          type="password"
          autoFocus
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <button type="submit" disabled={login.isPending || password === ""}>
          Log in
        </button>
        {error ? <p className="error">{error}</p> : null}
      </form>
    </div>
  );
}

function NavTab({
  tab,
  active,
  count,
  showDot,
  onSelect,
}: {
  tab: Tab;
  active: boolean;
  count?: number;
  showDot?: boolean;
  onSelect: (tab: Tab) => void;
}) {
  return (
    <button
      className={`nav__tab ${active ? "nav__tab--active" : ""}`}
      aria-current={active ? "page" : undefined}
      onClick={() => onSelect(tab)}
    >
      {tab}
      {showDot ? <span className="nav__dot" title="Yield alert" /> : null}
      {count !== undefined && count > 0 ? <span className="nav__count">{count}</span> : null}
    </button>
  );
}

export function App() {
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<Tab>("Command");
  const session = useQuery({
    queryKey: ["status"],
    queryFn: api.status,
    retry: false,
  });
  const yieldSummary = useQuery({
    queryKey: ["yield-summary"],
    queryFn: () =>
      typeof api.yieldSummary === "function"
        ? api.yieldSummary()
        : Promise.resolve<YieldSummaryOut>({ configured: false, reachable: false }),
    refetchInterval: 60_000,
    retry: false,
    enabled: session.isSuccess && typeof api.yieldSummary === "function",
  });

  if (session.isLoading) return <p className="boot-message">Loading…</p>;
  if (session.isError) {
    const is401 = session.error instanceof ApiError && session.error.status === 401;
    if (!is401) return <p className="boot-message">Could not reach the API. Is it running?</p>;
    return <Login onSuccess={() => void queryClient.invalidateQueries()} />;
  }

  const pendingPlans = session.data?.pending_plans ?? 0;
  const navigateFromCommand = (nextTab: "Strategies" | "Yield") => setTab(nextTab);
  const yieldData = yieldSummary.data;
  const yieldBriefing = yieldData?.briefing;
  const yieldAlerts = Array.isArray(yieldBriefing?.alerts) ? yieldBriefing.alerts.length : 0;
  const yieldAlert = Boolean(
    yieldData?.configured &&
      yieldData.reachable &&
      (yieldAlerts > 0 || yieldData.health?.status === "degraded"),
  );

  return (
    <div className="app-shell">
      <TopBar />
      <div className="navwrap">
        <nav className="nav" aria-label="Primary navigation">
          <div className="nav__group">
            {OPERATIONAL_TABS.map((item) => (
              <NavTab
                key={item}
                tab={item}
                active={tab === item}
                count={item === "Approvals" ? pendingPlans : undefined}
                showDot={item === "Yield" && yieldAlert}
                onSelect={setTab}
              />
            ))}
          </div>
          <div className="nav__group">
            {UTILITY_TABS.map((item) => (
              <NavTab key={item} tab={item} active={tab === item} onSelect={setTab} />
            ))}
          </div>
        </nav>
      </div>
      <main className="workspace">
        {tab === "Command" ? (
          <Overview onNavigate={navigateFromCommand} />
        ) : tab === "Strategies" ? (
          <Strategies />
        ) : tab === "Yield" ? (
          <Yield />
        ) : tab === "Approvals" ? (
          <Approvals />
        ) : tab === "Regime & Rules" ? (
          <Rules />
        ) : tab === "Journal" ? (
          <Journal />
        ) : tab === "Backtest Lab" ? (
          <Backtest />
        ) : (
          <Controls />
        )}
      </main>
    </div>
  );
}
