# Phase 7 Handoff Prompt — Unified `Paper`/`Live` Strategy Architecture & High-Craft Trading UI

Copy-paste everything below the horizontal rule into a **new Antigravity session** to start Phase 7 with a fresh context window.

---

```text
You are my senior systems engineer, quant partner, and financial-UI design partner for the `babcoccl/trader` repository.

We have completed all strategy research across Phases 1–6 and now want to pivot to **Phase 7: Unifying the application into a clean `Paper` / `Live` multi-strategy model (retiring "Shadow" mode and dead legacy sleeves) and co-designing a genuinely high-craft, data-rich trading dashboard UI** before drafting specs for Devin.ai.

---

### 1. First, Orient Yourself (Read Only These Files First)
- `AGENTS.md` (strict branch/PR/safety rules: never weaken the 35% halt or live approval gates; document both PowerShell and Unix commands)
- `docs/BACKTEST_HISTORY.md` (permanent ledger of Phases 1–6 — all validated champions and permanently killed hypotheses)
- `docs/DECISIONS.md` (owner constraints: Maine/US-legal venues, $1k–$10k starting capital, 8-week live incubation gate, Ubuntu deployment target, Windows desktop)
- `src/trader/strategy/sleeves.py`, `src/trader/shadow/runner.py`, `src/trader/api/routes/shadow.py`
- `web/package.json`, `web/src/App.tsx`, `web/src/styles.css`, `web/src/pages/Overview.tsx`, `web/src/pages/Shadow.tsx`

---

### 2. Where the Project Stands Today (End of Phases 1–6)
All backtest & factor research is **complete** (and protected by `tests/backtest/test_baseline_regression.py` locking all 3 champions to `abs=1e-9`):

- **Validated Portfolio (the ONLY two durable structural premia that survived full DSR / WFA / Monte Carlo / placebo / real-quote verification):**
  1. **Core Spot Sleeve (`regime_composite`, 80% target weight):** `BTC-USD`/`ETH-USD` spot — 50/100/200 trend in `uptrend`, dip in `mixed`, cash in `downtrend` (`21.2%` OOS CAGR, `1.09` Sharpe, `1.76` Sortino, `-22.2%` MaxDD, `WFE = 0.76`, `0.0%` MC ruin). Runs through the spot `Plan → Approval → Order → Fill → Balance` pipeline (`paper` or `live` mode).
  2. **Defined-Risk Options Sleeve (`vrp_regime_options`, 20% target weight):** `IBIT`/BTC 7-DTE 20Δ/10Δ `put_credit` in `uptrend`, `iron_condor` in `mixed`, cash in `downtrend` (`dvol >= 0.45`, `pct >= 0.50`, 5% risk, 50% TP, 4% T-bills, Davey `-8.6%` quit-point drawdown guard — `1.05` OOS Sharpe, `1.48` Sortino, `6.1%` ex-yield / `~10.1%` total CAGR, `WFE = 0.95`, `80/20` monthly-rebalanced portfolio `19.4%` CAGR / `1.00` Sharpe / `1.56` Sortino / `+0.19` active corr, `180d dd95 = -20.6%`).
  3. *(Optional benchmark currently running alongside)* **`vrp_condor`:** mixed-only iron condor baseline (`0.84` OOS Sharpe).
- **Permanently Killed / Invalidated Research (DO NOT RE-OPEN):**
  - Legacy sleeves still wired in `runner.py`: **`dip`**, **`funding`**, **`grid`** (superseded/invalidated; `dip` is already built into `regime_composite` mixed mode; `funding` and `grid` failed standalone risk/fee viability).
  - Phase 4–6 research kills: OHLC indicator grids, intraday perps, `ETH/BTC` pairs, bipower jumps (`P4.1`), futures basis/cash-and-carry (`P4.3`), 9 on-chain/macro/CUSUM factors (`P4.5`), FOMC/CPI/NFP macro veto (`P5.0`), CME COT & turn-of-month (`P5.1`), and Phase 6 crypto news/LLM overlay (`P6.0`: 229,158 CoinDesk headlines scored with 2019 FinBERT — `45.4%` control R², `0/16` directional, `0.44–0.55` crash AUROC → `FAIL_SKIP_PHASE6`).
- **Operational Rule from `P5.2`:** Monthly target-weight rebalancing (`80/20`) captures the full Kýček rebalancing bonus (`-28.5% → -26.2%` MaxDD, `0.68 → 0.74` Calmar vs unrebalanced drift).

---

### 3. Owner-Confirmed Decisions for Phase 7

1. **Retire "Shadow Mode" and Invalidated Strategies:**
   - Remove `"shadow"` as a user-facing concept — the application should have only **`paper`** or **`live`** mode.
   - Deactivate/remove invalidated strategies (`dip`, `funding`, `grid`) from running daily so only validated strategies run in paper (or live) mode and display live results at any point in time. *(Confirm with me in turn 1 whether `vrp_condor` should also be retired or kept as a secondary benchmark alongside `vrp_regime_options`.)*
2. **Unified Multi-Strategy Model With Strategy-Appropriate Isolated Ledgers Underneath:**
   - Keep isolated, strategy-type-specific ledger schemas under the hood (spot `orders`/`fills`/`balances` for `regime_composite`; isolated options paper ledger for multi-leg defined-risk `IBIT` options; cleanly extensible to future strategy schemas) so spot live balance reconciliation is NEVER polluted when `regime_composite` switches to `live` while options remains in `paper`.
   - Expose a clean unified API (e.g. `GET /api/strategies` + combined `80/20` portfolio rollup, daily equity time series, open positions/option legs, closed trade logs, Davey quit-point distance, and 8-week incubation progress) so the UI treats every active strategy as a first-class `paper` or `live` strategy.
3. **Co-Design a High-Craft UI FIRST (Before Writing Specs or Code!):**
   - Current frontend stack (`web/package.json`): React 18, TypeScript, Vite 6, TanStack Query 5, **Recharts 2.15** (already installed!), Vitest + Testing Library, custom CSS (`web/src/styles.css`). Currently 9 plain tabs (`Overview`, `Approvals`, `Rules`, `Shadow`, `Positions`, `Activity`, `Reports`, `Backtest`, `Controls`).
   - **Owner's explicit pain point:** Letting an AI design a UI from a vague prompt like "build a UI on top of this app" produces bland **labels and text with whitespace**.
   - **What I want from you in this session:** Act as a **thought partner and financial-UI architect FIRST**. Help me design an intentional, visually sharp, high-signal single-operator trading dashboard (information architecture, visual system/tokens, chart & card density, regime/risk indicators, multi-leg options leg visualization, combined 80/20 equity & incubation cone charts, clear `PAPER` vs `LIVE` safety signifiers) and teach/co-develop the **exact UI specification methodology** (concrete wireframes/visual contracts, layout grids, design tokens, interactive states, component hierarchy) so when we hand specs to **Devin Standard+** (for frontend) and **Devin Lite** (for backend), the result looks and feels like a real quant desk tool — NOT generic text + whitespace.

---

### 4. Execution Workflow Rules
- **Do NOT edit code or write final Devin specs yet in turn 1.**
- First, orient yourself on the files in Section 1, then kick off a focused, structured **Phase 7 Architecture & UI Design Workshop**:
  1. Confirm the tiny remaining scope details (e.g., retire `vrp_condor` too or keep as benchmark; desired tab layout; visual aesthetic direction — e.g. crisp dark quant terminal vs clean light pro).
  2. Propose a concrete **UI Design System & Information Architecture** (page-by-page layout, key charts/visualizations leveraging Recharts, exact anti-"labels-and-whitespace" patterns).
  3. Outline how we will split Phase 7 into clean atomic Devin specs:
     - **`P7.0` (Backend — Devin Lite):** Retire `dip`/`funding`/`grid`, unify strategy registry (`paper`/`live`), build unified `/api/strategies` + 80/20 portfolio rollup & time-series endpoint (preserving all live safety invariants & golden baseline regression tests).
     - **`P7.1+` (Frontend — Devin Standard+):** High-craft visual design system + unified Command Center (`Overview` + `Strategies`/`Positions` + streamlined navigation) written with strict visual contracts and Vitest tests.
```
