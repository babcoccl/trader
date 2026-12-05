import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError, api } from "./api/client";
import { TopBar } from "./components/TopBar";
import { Activity } from "./pages/Activity";
import { Approvals } from "./pages/Approvals";
import { Backtest } from "./pages/Backtest";
import { Controls } from "./pages/Controls";
import { Overview } from "./pages/Overview";
import { Positions } from "./pages/Positions";
import { Reports } from "./pages/Reports";
import { Rules } from "./pages/Rules";
import { Shadow } from "./pages/Shadow";

type Tab =
  | "Command"
  | "Strategies"
  | "Approvals"
  | "Regime & Rules"
  | "Journal"
  | "Backtest Lab"
  | "Controls";

const OPERATIONAL_TABS: Tab[] = ["Command", "Strategies", "Approvals", "Regime & Rules", "Journal"];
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
  onSelect,
}: {
  tab: Tab;
  active: boolean;
  count?: number;
  onSelect: (tab: Tab) => void;
}) {
  return (
    <button
      className={`nav__tab ${active ? "nav__tab--active" : ""}`}
      aria-current={active ? "page" : undefined}
      onClick={() => onSelect(tab)}
    >
      {tab}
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

  if (session.isLoading) return <p className="boot-message">Loading…</p>;
  if (session.isError) {
    const is401 = session.error instanceof ApiError && session.error.status === 401;
    if (!is401) return <p className="boot-message">Could not reach the API. Is it running?</p>;
    return <Login onSuccess={() => void queryClient.invalidateQueries()} />;
  }

  const pendingPlans = session.data?.pending_plans ?? 0;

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
          <Overview onNavigate={setTab} />
        ) : tab === "Strategies" ? (
          <>
            <Positions />
            <Shadow />
          </>
        ) : tab === "Approvals" ? (
          <Approvals />
        ) : tab === "Regime & Rules" ? (
          <Rules />
        ) : tab === "Journal" ? (
          <>
            <Activity />
            <Reports />
          </>
        ) : tab === "Backtest Lab" ? (
          <Backtest />
        ) : (
          <Controls />
        )}
      </main>
    </div>
  );
}
