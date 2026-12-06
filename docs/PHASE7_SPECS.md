# Phase 7: Unified `Paper` / `Live` Multi-Strategy Model & Dark Quant Terminal UI — Per-Session Specifications

Written so **Devin Lite** (backend `P7.0`) and **Devin Standard+** (frontend `P7.1`–`P7.3`) can execute **one atomic spec at a time** without making design choices, weakening safety limits, or falling back to bland text-and-whitespace UI.

> **Companion Visual Reference:** Open [`docs/mockup-phase7.html`](mockup-phase7.html) in a browser to inspect the exact **Dark Quant Terminal** visual target (tokens, 12-column grid density, `PAPER`/`LIVE` chrome, Davey MC incubation cone chart, SVG multi-leg option payoff strip, 9-rule heat matrix, and collapsible Fee-Tier Subsidy strip).

---

## 0. Conventions, Safety Invariants & Model Rules for Devin Sessions

Follow every rule in `AGENTS.md` and `docs/SPECS.md` section A, plus these Phase 7 rules:

1. **One spec, one branch, one PR:** Branch `devin/<spec-id>-<slug>` targeting `main` of `babcoccl/trader`. Stop after opening the PR; do not start the next spec.
2. **Hard live-safety & zero-regression invariants (NEVER violate):**
   - Never weaken the `35%` drawdown halt, the `6h / ±2%` approval expiry, or live approval requirements (`Plan → Approval → Order → Fill`).
   - Never touch `src/trader/risk/`, `src/trader/plans/`, `src/trader/execution/`, `src/trader/backtest/`, or `tests/backtest/test_baseline_regression.py` (`abs=1e-9` golden lock).
   - Never pollute spot `orders`/`fills`/`balances`/`equity_snapshots` with options paper trades. `vrp_regime_options` stays in its isolated options paper ledger (`shadow_marks`/`shadow_trades` storage tables underneath — **zero destructive DB migrations**), surfacing as `mode: "paper"` in the unified API.
   - Never use real API keys, never place real orders, never import `research/` from `src/`.
3. **Zero new third-party dependencies:**
   - Python: stdlib + existing `pyproject.toml` deps only (`mypy --strict` clean).
   - Web: existing `web/package.json` deps only (`react`, `@tanstack/react-query`, `recharts`, `vitest`, `@testing-library/react`). **NO Tailwind, NO MUI, NO Chakra, NO extra chart libraries.** Pure CSS custom properties + inline SVG + Recharts 2.15.
4. **Files & Read budget rule:** Create or modify **only** the files listed under **Files** in your assigned spec. Respect each spec's **Read budget**.
5. **Token-efficiency discipline:** Keep chat updates and PR prose terse. Never compress code, types, docstrings, CSS tokens, or test assertions. Iterate with targeted tests, then run the full CI gate **once** before opening the PR.
6. **Full CI gate commands (document both forms in PRs/docs):**
   - **Backend (Linux / macOS):** `ruff check . && ruff format --check . && mypy src/trader && pytest -q --tb=short`
   - **Backend (Windows PowerShell):** `ruff check .; ruff format --check .; mypy src/trader; pytest -q --tb=short`
   - **Frontend (Linux / macOS):** `cd web && npm run build && npm test`
   - **Frontend (Windows PowerShell):** `Push-Location web; npm run build; npm test; Pop-Location`

---

## 1. Reusable One-Swap Devin Session Prompts

### A. Backend Prompt — **Devin Lite** (`P7.0`)

```text
SPEC_ID = P7.0

Implement ONLY spec `SPEC_ID` from `docs/PHASE7_SPECS.md` on branch `devin/p7.0-unified-strategies-api` and open one PR to `main`.

Rules:
- Read ONLY `AGENTS.md`, `docs/PHASE7_SPECS.md` section 0, and section `P7.0` — do NOT read frontend specs or unrelated modules.
- Obey the spec's Read budget and touch ONLY the files listed under "Files".
- Never edit `src/trader/risk/`, `src/trader/plans/`, `src/trader/execution/`, `src/trader/backtest/`, or `tests/backtest/test_baseline_regression.py`.
- Zero new pip dependencies; `mypy --strict` clean.
- Run targeted tests while iterating, then run the full backend gate ONCE before opening the PR:
  - Linux/macOS: `ruff check . && ruff format --check . && mypy src/trader && pytest -q --tb=short`
  - PowerShell:  `ruff check .; ruff format --check .; mypy src/trader; pytest -q --tb=short`
- PR description: what was built, how each "Done when" line was checked, what is not done.
- If anything contradicts the codebase or is ambiguous, stop and ask instead of guessing.
```

### B. Frontend Prompt — **Devin Standard+** (`P7.1`, `P7.2`, or `P7.3` — swap `SPEC_ID` once)

```text
SPEC_ID = P7.1

Implement ONLY spec `SPEC_ID` from `docs/PHASE7_SPECS.md` on branch `devin/<spec-id>-<slug>` (exact slug in section 2) and open one PR to `main`.

Visual-craft & token rules (STRICT):
- Read ONLY `AGENTS.md`, `docs/PHASE7_SPECS.md` section 0, your assigned `SPEC_ID` section, and `docs/mockup-phase7.html` (visual source of truth).
- Obey the spec's Frozen Design Tokens, 12-column spatial wireframe, Field-to-Encoding matrix, and Forbidden Anti-Patterns checklist verbatim.
- Zero new npm packages (React 18 + Recharts 2.15 + pure CSS custom properties + inline SVG only).
- Never weaken Approvals or Controls safety flows (approve/shrink/deny, halt/resume/flatten).
- Iterate with targeted Vitest runs (`npx vitest run src/__tests__/<file>.test.tsx`), then run the full frontend gate ONCE before opening the PR:
  - Linux/macOS: `cd web && npm run build && npm test`
  - PowerShell:  `Push-Location web; npm run build; npm test; Pop-Location`
- PR description: what was built, how each "Done when" line was checked, screenshot(s) using `?fixture=demo` in dev server, and what is not done.
- If anything contradicts the codebase or is ambiguous, stop and ask instead of guessing.
```

---

## 2. Execution Sequence

```text
P7.0 (Backend — Devin Lite: Retire dip/funding/grid/vrp_condor from runner/digest + GET /api/strategies & 80/20 rollup)
  │
  ▼
P7.1 (Frontend — Devin Standard+: Dark Quant Terminal tokens.css, 1360px shell, PAPER/LIVE TopBar, 7-tab nav, visual primitives, ?fixture=demo)
  │
  ▼
P7.2 (Frontend — Devin Standard+: 12-col Command Center Overview — 5-KPI strip, 80/20 + Incubation Cone chart, Active Sleeves, Option Payoff, Collapsible Subsidy)
  │
  ▼
P7.3 (Frontend — Devin Standard+: Unified Strategies page replacing Shadow+Positions, 9-rule Heat Matrix + DVOL gauges, Journal sub-tabs, dark token sweep across remaining pages)
```

| Spec | Branch Slug | Target Model | ~Scope | Depends On | Status |
|---|---|---|---|---|---|
| `P7.0` | `devin/p7.0-unified-strategies-api` | **Devin Lite** | ~280 LOC Py + tests | `main` | Merged (#126) |
| `P7.1` | `devin/p7.1-ui-design-system-and-primitives` | **Devin Standard+** | ~420 LOC TSX/CSS + Vitest | `P7.0` | Merged (#127) |
| `P7.2` | `devin/p7.2-command-center-overview` | **Devin Standard+** | ~320 LOC TSX + Vitest | `P7.1` | Merged (#128) |
| `P7.3` | `devin/p7.3-strategies-regime-and-cleanup` | **Devin Standard+** | ~420 LOC TSX + Vitest | `P7.2` | Merged (#129) |
| `P7.4` | `devin/p7.4-paper-fill-monotonic-and-decimal-fmt` | **Devin Lite** | ~110 LOC Py + tests | `main` | Ready |

---

## 3. Specifications

---

### P7.0 Unified `Paper` / `Live` Strategy Registry, Runner Cleanup & `GET /api/strategies`

- **Goal:**
  1. Deactivate all invalidated/superseded strategies (`dip`, `funding`, `grid`, and `vrp_condor`) from daily/intraday scheduling and daily digests so **only** the two validated `80/20` portfolio champions run: **`regime_composite`** (80% target, spot `paper`/`live` ledger) and **`vrp_regime_options`** (20% target, isolated options `paper` ledger).
  2. Expose a clean, read-only unified endpoint `GET /api/strategies` returning both active strategies under a uniform `paper`/`live` contract plus a combined **80/20 monthly-rebalanced portfolio rollup**, daily equity/drawdown series, structured spot holdings & multi-leg `IBIT` option legs, `50%` take-profit progress, Davey `-8.6%` quit-point headroom, and 8-week (`56d`) incubation + `180d` Davey MC performance cone.
  3. Preserve `/api/shadow` temporarily as a thin backward-compatible route (automatically returning only `vrp_regime_options` via `runner.DAILY`) so the existing UI never 404s before `P7.3` retires `Shadow.tsx`.
- **Depends on:** `main`.
- **Execution model:** **Devin Lite**.
- **Branch:** `devin/p7.0-unified-strategies-api`.
- **Read budget:**
  - `src/trader/shadow/runner.py` (all, 74 lines)
  - `src/trader/shadow/vrp_regime_options.py` (lines 55–125 and 345–420)
  - `src/trader/ops/digest.py` (lines 45–82 and 395–445)
  - `src/trader/api/routes/shadow.py` (all, 123 lines)
  - `src/trader/api/routes/positions.py` (all, 107 lines)
  - `src/trader/api/routes/reports.py` (lines 40–140)
  - `src/trader/api/schemas.py` (lines 250–305)
  - `src/trader/api/app.py` (all, 92 lines)
- **Files:**
  - `src/trader/shadow/runner.py`
  - `src/trader/ops/digest.py`
  - `src/trader/api/schemas.py`
  - `src/trader/api/routes/strategies.py` *(new)*
  - `src/trader/api/app.py`
  - `tests/shadow/test_runner.py`
  - `tests/shadow/test_isolation.py`
  - `tests/ops/test_digest_vrp.py`
  - `tests/api/test_api.py`
  - `tests/api/test_strategies_api.py` *(new)*
  - *(Do **NOT** delete `src/trader/shadow/{dip,funding,grid,vrp_condor}.py`: `vrp_regime_options.py` imports shared BS/DVOL helpers from `vrp_condor.py` and offline unit tests still test them.)*

- **Interfaces & Exact Steps:**
  1. **`src/trader/shadow/runner.py`:**
     - Set:
       ```python
       from trader.shadow import vrp_regime_options

       DAILY: tuple[ModuleType, ...] = (vrp_regime_options,)
       INTRADAY: tuple[ModuleType, ...] = ()
       ```
     - Keep `run()` iterating `(*DAILY, *INTRADAY)` and recording `shadow_error` identically.
  2. **`src/trader/ops/digest.py`:**
     - In `build()` (~L398–L413), iterate only `("vrp_regime_options",)` instead of `("vrp_condor", "vrp_regime_options")`.
     - Rename the markdown heading from `## Options shadow ({sleeve_name})` to `## Options paper ({sleeve_name})`. Keep the stats key `"vrp_regime_options"` and the `| QUIT_DD ALERT` suffix unchanged.
  3. **`src/trader/api/schemas.py`:** Add exact Pydantic v2 models:
     ```python
     class OptionLegOut(BaseModel):
         side: Literal["put", "call"]
         is_short: bool
         strike: float


     class StrategyPositionOut(BaseModel):
         symbol: str
         kind: Literal["spot", "option_cycle"]
         quantity: Decimal | None = None
         entry_price: Decimal | None = None
         mark_price: Decimal | None = None
         value_usd: Decimal | None = None
         weight: float | None = None
         unrealized_pnl_usd: Decimal | None = None
         stop_price: Decimal | None = None
         structure: str | None = None  # "put_credit" | "iron_condor"
         execution_target: str | None = None  # "IBIT"
         expiry: date | None = None
         dte_days: int | None = None
         legs: list[OptionLegOut] = Field(default_factory=list)
         credit_per_unit: float | None = None
         mtm_debit_per_unit: float | None = None
         max_risk_pct: float | None = None
         tp_target_pct: float | None = None
         tp_progress_pct: float | None = None
         opened_at: datetime | None = None


     class StrategyClosedTradeOut(BaseModel):
         symbol: str
         opened_at: datetime
         closed_at: datetime
         entry_price: Decimal
         exit_price: Decimal | None
         pnl_usd: Decimal | None
         exit_reason: str | None
         structure: str | None = None
         dvol_entry: float | None = None


     class StrategySeriesPointOut(BaseModel):
         day: date
         equity_usd: Decimal
         drawdown_pct: float


     class StrategyIncubationOut(BaseModel):
         started_on: date | None
         days_elapsed: int
         target_days: int = 56
         progress_pct: float
         status: Literal["not_started", "incubating", "ready"]


     class StrategyGateStateOut(BaseModel):
         regime: str | None
         rules_positive: int | None
         dvol: float | None
         dvol_pct: float | None
         dvol_gate_passed: bool | None
         active_structure: str
         allowed_now: bool
         quit_dd_breached: bool = False
         note: str | None = None


     class StrategyOut(BaseModel):
         id: str
         title: str
         description: str
         sleeve_type: Literal["spot", "options"]
         mode: Literal["paper", "live"]
         target_weight: float
         current_weight: float | None
         drift_pct: float | None
         equity_usd: Decimal | None
         starting_equity_usd: Decimal
         return_pct: float | None
         drawdown_pct: float | None
         worst_drawdown_pct: float | None
         risk_limit_pct: float
         risk_headroom_pct: float | None
         closed_trades: int
         winning_trades: int
         fees_usd: Decimal
         last_updated: date | None
         incubation: StrategyIncubationOut
         gate: StrategyGateStateOut
         open_positions: list[StrategyPositionOut]
         recent_closed: list[StrategyClosedTradeOut]
         series: list[StrategySeriesPointOut]


     class IncubationConePointOut(BaseModel):
         day: int
         p10_pct: float
         p50_pct: float
         p90_pct: float


     class PortfolioSeriesPointOut(BaseModel):
         day: date
         combined_equity_usd: Decimal
         spot_equity_usd: Decimal | None
         options_equity_usd: Decimal | None
         drawdown_pct: float
         btc_benchmark_usd: Decimal | None
         btc_eth_benchmark_usd: Decimal | None
         cone_p10_usd: Decimal | None
         cone_p50_usd: Decimal | None
         cone_p90_usd: Decimal | None


     class PortfolioRollupOut(BaseModel):
         mode: Literal["paper", "live"]
         combined_equity_usd: Decimal | None
         starting_equity_usd: Decimal
         return_pct: float | None
         drawdown_pct: float | None
         halt_limit_pct: float
         target_weights: dict[str, float]
         actual_weights: dict[str, float]
         max_drift_pct: float
         rebalance_cadence: Literal["monthly"] = "monthly"
         days_until_rebalance: int
         next_rebalance_date: date
         active_correlation_ref: float = 0.19
         cone_dd95_ref: float = -0.206
         in_incubation_cone: bool | None
         incubation: StrategyIncubationOut
         series: list[PortfolioSeriesPointOut]
         cone: list[IncubationConePointOut]


     class StrategiesOut(BaseModel):
         portfolio: PortfolioRollupOut
         strategies: list[StrategyOut]
     ```
  4. **`src/trader/api/routes/strategies.py` (new, read-only, `AuthRequired`):**
     - Constants:
       - `SPOT_TARGET_WEIGHT = 0.80`, `OPTIONS_TARGET_WEIGHT = 0.20`
       - `SPOT_RISK_LIMIT = -0.35`, `OPTIONS_QUIT_LIMIT = -0.086`
       - `INCUBATION_DAYS = 56`, `DEFAULT_START_USD = Decimal("10000")`
       - Validated `P5.2` 80/20 portfolio cone params: `CONE_MU = 0.194`, `CONE_SIGMA = 0.194`, `Z_P10 = -1.281551565545`, `Z_P90 = 1.281551565545`.
     - Pure helper `_cone_return(day: int, z: float) -> float`:
       - For `day <= 0`: `0.0`.
       - Else: `t = day / 365.0`; `return math.exp((CONE_MU - 0.5 * CONE_SIGMA * CONE_SIGMA) * t + z * CONE_SIGMA * math.sqrt(t)) - 1.0`.
     - Pure helper `_next_month_start(today: date) -> date`:
       - `date(today.year + (1 if today.month == 12 else 0), (today.month % 12) + 1, 1)`.
     - **Strategy 1 — `regime_composite` (`sleeve_type="spot"`, `mode=get_settings().mode`):**
       - Query `EquitySnapshot` rows for `mode`, collapse to one closing snapshot per UTC `day` (latest `time, id` per day) to form `series[]` with running peak and `drawdown_pct = equity / peak - 1.0` (always `<= 0.0`).
       - `starting_equity_usd = series[0].equity_usd` if `series` else `DEFAULT_START_USD`.
       - `open_positions`: from `accounting.positions(session, mode)` marked at `latest_prices(session)` (reusing the same cost basis & active plan stop logic as `routes/positions.py`), with `kind="spot"`.
       - `gate`: from newest daily `Decision` for `BTC-USD` (`details["regime"]["trend"]`, `details["rules_positive"]`), `active_structure = "trend" if regime == "uptrend" else ("dip" if regime == "mixed" else "cash")`, `allowed_now = regime in ("uptrend", "mixed")`.
       - `fees_usd`: sum of `Fill.fee` for `Order.mode == mode`, `Order.shadow.is_(False)`, `Fill.fee_currency == "USD"`.
       - `closed_trades` / `winning_trades`: count of filled non-shadow sell orders (`Order.side == "sell"`, `Order.mode == mode`, `Order.shadow.is_(False)`), or `0` if none.
       - `risk_headroom_pct`: `abs(SPOT_RISK_LIMIT) - abs(drawdown_pct)` if `drawdown_pct is not None` else `None`.
     - **Strategy 2 — `vrp_regime_options` (`sleeve_type="options"`, `mode="paper"`):**
       - Query `ShadowMark` (`sleeve == "vrp_regime_options"`, ordered by `day`) and `ShadowTrade` (`sleeve == "vrp_regime_options"`).
       - `series[]`: one `StrategySeriesPointOut` per `ShadowMark`, tracking running peak (floored at `DEFAULT_START_USD`) and `drawdown_pct = equity / peak - 1.0`.
       - `open_positions`: for each open `ShadowTrade` (`closed_at is None`), unpack `details`:
         - `structure = details.get("structure")`, `execution_target = details.get("target", "IBIT")`
         - `expiry = date.fromisoformat(str(details["expiry"]))` when present; `dte_days = max(0, (expiry - today).days)`
         - `legs = [OptionLegOut(side=l["side"], is_short=bool(l["is_short"]), strike=float(l["strike"])) for l in details.get("legs", [])]`
         - `credit = details.get("credit_per_unit")`, `debit = details.get("close_debit_per_unit")`
         - `tp_progress_pct`: if `credit` and `credit > 0` and `debit is not None`: `max(0.0, min(1.0, (credit - debit) / (0.5 * credit)))` else `None`.
         - `unrealized_pnl_usd`: `Decimal(str(round(units * (credit - debit) - entry_fee, 2)))` when fields present else `None`.
         - `mark_price`: latest `BTC-USD` price from `latest_prices(session)` (fallback `t.entry_price`).
       - `recent_closed`: last 20 closed trades sorted by `(closed_at, id)` descending, including `structure = details.get("structure")` and `dvol_entry = details.get("dvol_entry")`.
       - `gate`: from newest `ShadowMark.details` (`regime`, `dvol`, `dvol_pct`, `quit_dd_breached`) with `dvol_gate_passed = (dvol >= 0.45 and dvol_pct >= 0.50)` when both present, `active_structure = "put_credit" if regime == "uptrend" else ("iron_condor" if regime == "mixed" else "cash")`, `allowed_now = bool(dvol_gate_passed) and regime in ("uptrend", "mixed") and not quit_dd_breached`.
       - `risk_limit_pct = -0.086`, `risk_headroom_pct = abs(OPTIONS_QUIT_LIMIT) - abs(drawdown_pct)` if `drawdown_pct is not None` else `None`.
     - **Combined `80/20` Portfolio Rollup (`PortfolioRollupOut`):**
       - Base capital `base = spot.starting_equity_usd` (defaults to `10000` when empty).
       - Take sorted union of dates across `spot.series` and `options.series`. Forward-fill each sleeve's latest known equity from its first day (defaulting to its `starting_equity_usd` before its first mark so normalized return starts at `0.0`).
       - For each `day` at index `i` (`elapsed_days = (day - first_day).days`):
         - `spot_scaled = Decimal("0.80") * base * (spot_eq / spot_start)`
         - `opt_scaled = Decimal("0.20") * base * (opt_eq / opt_start)`
         - `combined = spot_scaled + opt_scaled`
         - Track running peak of `combined` for `drawdown_pct = float(combined / peak - 1)`.
         - Attach `btc_benchmark_usd` and `btc_eth_benchmark_usd` scaled to `base` from daily candles (same helper logic as `routes/reports.py`, `None` when candles absent).
         - Attach `cone_p10_usd`, `cone_p50_usd`, `cone_p90_usd` = `base * Decimal(str(1 + _cone_return(elapsed_days, z)))`.
       - Current actual weights: `spot_w = float(last_spot_scaled / last_combined)`, `opt_w = float(last_opt_scaled / last_combined)` (defaulting to `0.80` / `0.20` when series empty); set `current_weight` and `drift_pct = current_weight - target_weight` on each `StrategyOut` and `max_drift_pct = max(abs(spot_w - 0.80), abs(opt_w - 0.20))`.
       - `in_incubation_cone`: `bool(last.cone_p10_usd <= last.combined_equity_usd <= last.cone_p90_usd)` when `series` non-empty else `None`.
       - `cone`: 7 checkpoints for `day in (0, 14, 28, 56, 90, 120, 180)`.
       - `incubation`: derived from `min` non-null `started_on` across the two strategies (target `56` days).
  5. **`src/trader/api/app.py`:** Import and register `strategies.router`.
  6. **Update existing tests cleanly:**
     - `tests/shadow/test_runner.py`: replace `test_grid_is_the_intraday_sleeve` with `test_runner_schedules_only_validated_options_sleeve` asserting `[m.NAME for m in runner.DAILY] == ["vrp_regime_options"]` and `runner.INTRADAY == ()`.
     - `tests/shadow/test_isolation.py`: update `test_shadow_run_writes_no_trading_rows` to seed `VolIndex` (`DVOL`, 30+ days) + `BTC-USD` daily/5m candles + `"uptrend"` decision on a US weekday so `vrp_regime_options` opens a paper option cycle and writes `ShadowMark`/`ShadowTrade` while trading table counts (`Plan`, `Order`, `Fill`, `Balance`, `EquitySnapshot`, `Decision`) remain strictly unchanged.
     - `tests/ops/test_digest_vrp.py`: update the 3 digest tests to pass `vrp_regime_options` marks and assert `## Options paper (vrp_regime_options)` and `row.stats["vrp_regime_options"]` (keep `test_vrp_condor_quote_provider_and_fallback` intact).
     - `tests/api/test_api.py`: update `_seed_shadow` / `test_shadow` / `test_shadow_empty_state` to seed `sleeve="vrp_regime_options"` and assert `[s["name"] for s in body["sleeves"]] == ["vrp_regime_options"]`.

- **Tests (`tests/api/test_strategies_api.py`, new):**
  1. `GET /api/strategies` returns `401` without auth cookie.
  2. Empty DB returns `200` with exactly 2 strategies (`["regime_composite", "vrp_regime_options"]`), `target_weights == {"regime_composite": 0.8, "vrp_regime_options": 0.2}`, `max_drift_pct == 0.0`, `incubation.status == "not_started"`, and 7 cone checkpoints.
  3. Populated DB with spot `EquitySnapshot` + `BTC-USD` balance + open `vrp_regime_options` 2-leg `put_credit` trade + 4-leg `iron_condor` closed trade:
     - Verifies `regime_composite` (`sleeve_type="spot"`, `risk_limit_pct=-0.35`, spot `open_positions` populated) and `vrp_regime_options` (`sleeve_type="options"`, `mode="paper"`, `risk_limit_pct=-0.086`, 2 structured `OptionLegOut` items, `tp_progress_pct` exact, `dte_days` exact, `recent_closed[0].structure == "iron_condor"`).
     - Verifies combined `80/20` scaling math (e.g. Spot `+10%`, Options `+5%` → Combined `+9.0%`, `spot_w = 0.88 / 1.09`, `opt_w = 0.21 / 1.09`, `drift_pct` exact).
     - Verifies Davey `-8.6%` breach sets `gate.quit_dd_breached is True` and `gate.allowed_now is False`.
     - Verifies retired sleeves (`dip`, `funding`, `grid`, `vrp_condor`) NEVER appear in `GET /api/strategies` even if historical `ShadowMark` rows exist for them in Postgres!
  4. Verify `pytest tests/backtest/test_baseline_regression.py` passes untouched (`abs=1e-9`).

- **Done when:**
  - Only `vrp_regime_options` is scheduled in `runner.DAILY` (`runner.INTRADAY == ()`).
  - `GET /api/strategies` returns the unified 2-strategy + 80/20 rollup payload and passes all new + updated tests.
  - Full backend CI gate (`ruff`, `mypy --strict`, `pytest`) is green including `test_baseline_regression.py`.
- **Out of scope:** Deleting archived modules in `src/trader/shadow/`, modifying frontend files, or removing `/api/shadow` (deferred to `P7.3`).

---

### P7.1 Dark Quant Terminal Design System, Safety Chrome & Reusable Visual Primitives

- **Goal:** Establish the frozen **Dark Quant Terminal** design system (`tokens.css`), `1360px` 12-column responsive layout shell, unmistakable `PAPER` / `LIVE` environment chrome + live SSE telemetry TopBar, grouped 7-tab navigation with live Approvals badge, typed `api.strategies()` client + dev-only `?fixture=demo` visual preview provider, and reusable data-visualization primitives (`KpiCard`, `LimitGauge`, `Sparkline`, `ChartTooltip`, `OptionPayoffStrip`).
- **Depends on:** `P7.0`.
- **Execution model:** **Devin Standard+**.
- **Branch:** `devin/p7.1-ui-design-system-and-primitives`.
- **Visual Reference:** `docs/mockup-phase7.html` (CSS `:root` tokens, `.mode-stripe`, `.topbar`, `.nav`, `.card`, `.gauge`, `.option-strip`).
- **Read budget:**
  - `docs/mockup-phase7.html` (lines 1–420)
  - `web/index.html`
  - `web/src/App.tsx` (all, 120 lines)
  - `web/src/components/StatusStrip.tsx` (all, 105 lines)
  - `web/src/api/client.ts` (lines 225–305 and 460–567)
  - `web/src/__tests__/StatusStrip.test.tsx`

- **5-Part Visual Contract (STRICT):**
  1. **Frozen Design Tokens (`web/src/styles/tokens.css`):** Copy the exact CSS custom properties from `docs/mockup-phase7.html` (`--bg-canvas: #0b0f14`, `--bg-surface: #121821`, `--bg-elevated: #18202c`, `--bg-inset: #0e131b`, `--border-subtle/default/strong`, `--text-primary/secondary/muted`, `--accent-spot: #38bdf8`, `--accent-options: #a78bfa`, `--accent-gain: #10b981`, `--accent-loss: #f43f5e`, `--accent-warn: #f59e0b`, `--mode-color/bg/border` for `html[data-mode="paper"]` vs `html[data-mode="live"]`, `--font-sans` Inter + `--font-mono` JetBrains Mono, `--container-max: 1360px`).
  2. **Chrome & Navigation Wireframe:**
     - `3px` full-width `.mode-stripe` at top of viewport (`cyan` for `paper`, `emerald` for `live`), synced via `document.documentElement.dataset.mode = status.mode`.
     - Sticky `48px` `.topbar` with: Brand (`TRADER`) + high-contrast mode pill (`PAPER · SIMULATED` or `LIVE · REAL CAPITAL`) + inline live SSE liveness chips (`HB <age>`, `BTC <REGIME> <N>/9`, `DVOL <val> · P<pct>`, `DD <dd> / -35%`, `RUNNING` / `HALTED` / `PROBLEM` badge; turns crimson with alarm detail on SSE `alarm` or stale heartbeat `> 5m`).
     - Grouped 7-tab `.nav` bar:
       - Left operational group: `Command` · `Strategies` · `Approvals` *(with amber `.nav__count` badge whenever `pending_plans > 0`)* · `Regime & Rules` · `Journal`
       - Right utility group: `Backtest Lab` · `Controls`
  3. **Primitive Components (`web/src/components/primitives/`):**
     - `KpiCard.tsx`: `label` (11px uppercase tracked muted), `value` (`21px` bold `.mono`), optional `delta` (colored `.gain`/`.loss`), optional `badge`, optional `children` (sparkline, allocation bar, or gauges), optional `footer`.
     - `LimitGauge.tsx`: `label`, `valueText`, `pct` (`0..100`), `fillColor`, optional `tickPct` (threshold marker line, e.g. `45` for DVOL or `100` for quit-point), accessible `role="progressbar"` + `aria-label` + `aria-valuenow`.
     - `Sparkline.tsx`: lightweight inline `<svg>` polyline (`width=64, height=18`) auto-scaled to input `number[]`, colored `--accent-gain` if rising else `--accent-loss`.
     - `ChartTooltip.tsx`: custom Recharts tooltip rendered on `--bg-elevated` with `--border-default`, monospace date header, and right-aligned tabular rows (`name`, colored swatch, formatted value).
     - `OptionPayoffStrip.tsx`: pure inline `<svg>` strike & profit-zone bar accepting `StrategyPositionOut` (`kind === "option_cycle"`):
       - Handles **both** 2-leg `put_credit` (red max-loss wing → amber spread → green profit zone) and 4-leg `iron_condor` (red → amber → green center profit zone → amber → red).
       - Plots vertical strike markers (`10Δ LP`, `20Δ SP`, and `20Δ SC`, `10Δ LC` when present) and a glowing cyan `SPOT` dot positioned proportionally along the strike axis.
       - Renders the 4-column monospace stat footer (`Net Credit`, `MTM Debit`, `Max Risk Cap`, `50% TP Progress`).
  4. **Forbidden Anti-Patterns:**
     - NO light-mode `#fff`/`#fafafa` hardcoded colors left in `styles.css`.
     - NO unaligned proportional numerals (every numeric cell/KPI MUST use `.mono` / `.num` with `font-variant-numeric: tabular-nums`).
     - NO default Recharts white `<Tooltip />` — all charts use `<ChartTooltip />`.
     - NO `max-width: 960px` — desktop shell MUST use `var(--container-max)` (`1360px`).
  5. **Dev-Only Visual Inspection Fixture (`web/src/lib/demoFixtures.ts`):**
     - When `import.meta.env.DEV` is true and `window.location.search` includes `fixture=demo`, `api.ts` returns a rich populated dataset (active `regime_composite` BTC+ETH holdings, open 7-DTE `put_credit` on `IBIT`, 30-day equity + incubation cone series, 1 pending approval, active Fee-Tier Subsidy, 8/9 uptrend rules) so the owner can run `npm run dev` and open `http://localhost:5173/?fixture=demo` to inspect every visual state immediately. Zero effect in production builds (`!import.meta.env.DEV`) or Vitest tests unless explicitly imported.

- **Files:**
  - `web/index.html`
  - `web/src/styles/tokens.css` *(new)*
  - `web/src/styles.css`
  - `web/src/api/client.ts`
  - `web/src/lib/demoFixtures.ts` *(new)*
  - `web/src/components/TopBar.tsx` *(new)*
  - `web/src/components/StatusStrip.tsx` (re-export / wrap `TopBar` liveness SSE logic so existing imports/tests remain clean)
  - `web/src/components/primitives/KpiCard.tsx` *(new)*
  - `web/src/components/primitives/LimitGauge.tsx` *(new)*
  - `web/src/components/primitives/Sparkline.tsx` *(new)*
  - `web/src/components/primitives/ChartTooltip.tsx` *(new)*
  - `web/src/components/primitives/OptionPayoffStrip.tsx` *(new)*
  - `web/src/App.tsx`
  - `web/src/__tests__/Primitives.test.tsx` *(new)*
  - `web/src/__tests__/StatusStrip.test.tsx`

- **Tests:**
  - `Primitives.test.tsx`: renders `KpiCard` with tabular mono value, `LimitGauge` with exact ARIA `progressbar` attributes & tick marker, `Sparkline` polyline, `OptionPayoffStrip` for BOTH `put_credit` (2 legs) and `iron_condor` (4 legs) plus graceful fallback when legs empty.
  - `StatusStrip.test.tsx` / `TopBar`: verifies `PAPER · SIMULATED` vs `LIVE · REAL CAPITAL` mode framing, `data-mode` attribute on `document.documentElement`, SSE `alarm` / `alarm_cleared` state transitions, stale heartbeat detection (`> 5m`), and Approvals numeric badge rendering when `pending_plans > 0`.

- **Done when:**
  - `npm run build && npm test` passes with zero TypeScript or Vitest errors.
  - Opening `http://localhost:5173/?fixture=demo` displays the Dark Quant Terminal shell, `PAPER` mode stripe, live telemetry TopBar, and 7 grouped tabs matching `docs/mockup-phase7.html` (screenshot in PR).
- **Out of scope:** Rebuilding `Overview.tsx` (`P7.2`) or retiring `Shadow.tsx` / building `Strategies.tsx` (`P7.3`). (In `P7.1`, the `Strategies` tab temporarily renders existing `Positions` + `Shadow` or a lightweight wrapper until `P7.3` replaces them cleanly.)

---

### P7.2 Dense 12-Column `Command` Center (`Overview`) & Collapsible Subsidy Strip

- **Goal:** Rebuild `web/src/pages/Overview.tsx` into the high-signal 12-column **Command Center** cockpit matching `#tab-command` in `docs/mockup-phase7.html`, putting the `80/20` portfolio equity curve + Davey MC incubation cone, active strategy roster, and open positions/option legs above the fold, and demoting Fee-Tier Subsidy to a compact collapsible toggle strip.
- **Depends on:** `P7.1`.
- **Execution model:** **Devin Standard+**.
- **Branch:** `devin/p7.2-command-center-overview`.
- **Visual Reference:** `docs/mockup-phase7.html` (`#tab-command`).
- **Read budget:**
  - `docs/mockup-phase7.html` (lines 420–670)
  - `web/src/pages/Overview.tsx` (all, 321 lines)
  - `web/src/api/client.ts` (new `StrategiesOut` types from `P7.1`)
  - `web/src/components/primitives/*.tsx`
  - `web/src/__tests__/Overview.test.tsx`

- **5-Part Visual Contract (STRICT):**
  1. **Spatial Wireframe (3 Rows inside `.workspace`):**
     - **Row 1 (`.kpi-grid`, 5 equal columns desktop → 2 cols `<1080px`):**
       1. `80/20 Portfolio Equity`: `$equity`, signed `% return`, `<Sparkline />` of last 30 points, `PAPER`/`LIVE` pill.
       2. `Allocation & Drift`: `spot% / opt%`, dual-segment horizontal `.bar` (`--accent-spot` / `--accent-options`), `Drift ±X.X%` + `Monthly rebal in Nd`.
       3. `Regime & Gates`: `<N> / 9 rules`, regime pill (`UPTREND` green / `MIXED` amber / `DOWNTREND` red), `DVOL <val>`, Spot status (`TREND ON`/`DIP`/`CASH`) + Options status (`PUT CREDIT`/`IRON CONDOR`/`CASH`).
       4. `Guardrails & Headroom`: two stacked `<LimitGauge />` bars — `Spot DD` (`drawdown / -35.0%`) and `Options Quit` (`drawdown / -8.6%`).
       5. `8-Week Incubation`: `Day X / 56`, progress bar, `IN CONE` / `WATCH` / `READY` pill.
     - **Row 2 (`.grid-12`: `col-8` left + `col-4` right):**
       - **Left (`col-8`):** Recharts `<ComposedChart height={280}>` with `<ChartTooltip />`, dark gridlines (`rgba(148,163,184,0.09)`), monospace axes, and two segmented switchers:
         - Mode: `Combined 80/20` | `By Sleeve` | `Underwater DD`
         - Window: `30D` | `90D` | `ALL`
         - In `Combined 80/20`: renders translucent Davey MC `P10–P90` `<Area />` band (`cone_p10_usd`..`cone_p90_usd`), dashed `cone_p50_usd` line, solid `#38bdf8` `combined_equity_usd` line with gradient fill, and optional dashed `BTC` / `BTC+ETH` benchmark lines.
         - In `By Sleeve`: renders `#38bdf8` `spot_equity_usd` and `#a78bfa` `options_equity_usd` indexed or USD lines.
         - In `Underwater DD`: renders `#f43f5e` drawdown `<Area />` with a dashed crimson `<ReferenceLine y={-8.6} />` labeled `Options Davey Quit -8.6%`.
       - **Right (`col-4`):** `Active Strategies (2)` roster with two clickable `.sleeve-card` tiles (`Core Spot · regime_composite` 80% and `VRP Options · vrp_regime_options` 20%) showing mode pill, 3-col mini-stats (`Equity`, `Return`, `Weight`), BTC/ETH/USD allocation bar (spot) or DVOL/Pct gate pills + 50% TP `<LimitGauge />` (options). Clicking either card calls `onNavigate("Strategies")`.
     - **Row 3 (`.grid-12`: `col-7` left + `col-5` right):**
       - **Left (`col-7`):** `Open Positions & Active Option Structure` — compact right-aligned `.blotter` table for open spot positions (`Asset`, `Sleeve`, `Size`, `Avg Entry`, `Mark`, `Stop`, `Unrl PnL`) + `<OptionPayoffStrip />` for any active `vrp_regime_options` cycle (or compact flat-status bar explaining why options is flat: regime / DVOL gate / quit-point).
       - **Right (`col-5`):** `Recent Cycle Decisions` (last 6 decisions as compact 3-column monospace `.feed`: relative time, cycle badge, plain-English reason) + **`<SubsidyStrip />`** docked at the bottom of the card.
  2. **Collapsible Fee-Tier Subsidy (`web/src/components/SubsidyStrip.tsx`):**
     - Collapsed by default on `Command` into a single 38px interactive header row: `[ACTIVE|THROTTLED|DISABLED]` pill + `Fee-Tier Subsidy` + `Tier · $vol / $target (pct%)` + `▾ Details` chevron.
     - Clicking expands the progress bar, `ADX (4h)`, `30d Net PnL`, `Expiring 5d`, and gate chips (`✓`/`✕`) — keeping all existing subsidy metrics accessible without pushing the equity chart below the fold.
     - Accepts `defaultExpanded?: boolean` (false on `Command`, true when reused on `Controls` in `P7.3`).
  3. **Forbidden Anti-Patterns:**
     - NO full-width Fee-Tier Subsidy card above the equity chart.
     - NO prose KPI sentences.
     - NO references to `"shadow"`, `dip`, `funding`, `grid`, or `vrp_condor`.

- **Files:**
  - `web/src/components/SubsidyStrip.tsx` *(new)*
  - `web/src/pages/Overview.tsx`
  - `web/src/App.tsx` (pass `onNavigate` to `Overview`)
  - `web/src/__tests__/Overview.test.tsx`

- **Tests (`Overview.test.tsx`):**
  1. Renders all 5 Hero KPI cards from mocked `api.strategies()` + `api.status()` (equity, 80/20 drift & rebalance countdown, regime & DVOL, spot `-35%` & options `-8.6%` ARIA progressbars, `Day X / 56` incubation bar).
  2. Switches chart mode (`Combined 80/20` → `By Sleeve` → `Underwater DD`) and timeframe (`30D`/`90D`/`ALL`) cleanly without runtime errors.
  3. Renders both Active Strategy cards (`regime_composite` and `vrp_regime_options`) and invokes `onNavigate("Strategies")` on click.
  4. Renders spot open positions blotter AND `<OptionPayoffStrip />` when an option cycle is open, and renders clean flat-gate reason when options is flat.
  5. Renders `<SubsidyStrip />` collapsed by default and expands to reveal progressbar, gate pills, ADX, and 30d net PnL on click.

- **Done when:**
  - `npm run build && npm test` green.
  - Screenshot of `Command` via `/?fixture=demo` in PR matches `#tab-command` in `docs/mockup-phase7.html` (equity curve + incubation cone + both active sleeves clearly above the fold).
- **Out of scope:** Rewriting `Rules`, `Approvals`, `Controls`, or deleting `Shadow.tsx` (covered in `P7.3`).

---

### P7.3 Unified `Strategies` Page, `Regime & Rules` Heat Matrix, `Journal` Merge & Full Dark-Token Cleanup

- **Goal:** Complete the Phase 7 UI unification:
  1. Build the unified **`Strategies`** page (replacing `Shadow.tsx` and absorbing `Positions.tsx`) with deep-dive views for `regime_composite` (80% Spot) and `vrp_regime_options` (20% Options), multi-leg `<OptionPayoffStrip />`, synchronized underwater drawdown chart with Davey `-8.6%` limit line, spot open orders & plan inspector, and right-aligned closed trade blotters.
  2. Upgrade **`Rules.tsx`** (`Regime & Rules`) with a 9-cell visual trend heat matrix per asset + DVOL volatility gate `<LimitGauge />` cards (`>= 45%` and `>= 50th pct` threshold ticks).
  3. Merge `Activity.tsx` + `Reports.tsx` into a sub-tabbed **`Journal.tsx`** (and remove the obsolete Phase 6 `"News view: Shadow mode"` row from `Reports.tsx`).
  4. Align `Approvals.tsx` (add 6h expiry `<LimitGauge />` + ±2% drift badge), `Controls.tsx` (embed expanded `<SubsidyStrip defaultExpanded />` + ping-pong fills table), and `Backtest.tsx` (dark Recharts gridlines/tooltips) to the shared Dark Quant Terminal token system.
  5. Delete `web/src/pages/Shadow.tsx`, `web/src/__tests__/Shadow.test.tsx`, and remove `api.shadow` / `Shadow*` types from `web/src/api/client.ts` so **"shadow"** is completely gone from the user-facing application.
- **Depends on:** `P7.2`.
- **Execution model:** **Devin Standard+**.
- **Branch:** `devin/p7.3-strategies-regime-and-cleanup`.
- **Visual Reference:** `docs/mockup-phase7.html` (`#tab-strategies`, `#tab-rules`).
- **Read budget:**
  - `docs/mockup-phase7.html` (lines 670–850)
  - `web/src/pages/Positions.tsx`, `web/src/pages/Rules.tsx`, `web/src/pages/Reports.tsx`, `web/src/pages/Approvals.tsx`, `web/src/pages/Controls.tsx`, `web/src/pages/Backtest.tsx`
  - `web/src/App.tsx`, `web/src/api/client.ts`

- **5-Part Visual Contract (STRICT):**
  1. **`Strategies.tsx` Layout (`#tab-strategies`):**
     - Top 2-column `.grid-12` (`col-6` Core Spot · `col-6` VRP Options):
       - **Left (`Core Spot · regime_composite · 80%`):** Mode pill (`PAPER`/`LIVE`), 3-col mini-stats (`Book Equity`, `Total Return`, `Max DD / -35%`), spot holdings `.blotter` table (with clickable `Plan #N` inspector drawer migrated from `Positions.tsx`), resting open orders table (`api.openOrders()`), and compact funding watch footer (`api.funding()`).
       - **Right (`VRP Options · vrp_regime_options · 20%`):** `PAPER` pill, 3-col mini-stats (`Book Equity`, `Total Return`, `DD / -8.6% Quit`), DVOL/Pct gate pills, `<OptionPayoffStrip />` (or flat-state gate card), 4-stat summary (`Win Rate`, `Fees Paid`, `Collateral APY 4.0%`, `Quit Headroom`), and right-aligned `.blotter` of closed option cycles (`Closed`, `Structure`, `DVOL`, `Exit Reason`, `Realized PnL`).
     - Bottom full-width (`col-12`) Recharts `LineChart` / `AreaChart` card showing sleeve Equity & Underwater Drawdown with a dashed crimson `<ReferenceLine y={-8.6} />` for the Davey options quit-point.
  2. **`Rules.tsx` (`Regime & Rules`, `#tab-rules`):**
     - `col-8`: Per-asset **9-Rule Visual Heat Matrix** (`.rule-matrix`: 9 cells for `SMA 50/100/200`, `MOM 30/90/180`, `BRK 20/55/100`; green tinted `.rule-cell--on` with signed `+%` distance, coral `.rule-cell--off` with `-%` distance), plus expandable detail table if user wants exact price levels.
     - `col-4`: **VRP Options Volatility Gate** card pulling DVOL & percentile from `api.strategies()` (`vrp_regime_options.gate`), showing two `<LimitGauge />` bars (`DVOL >= 45%` with amber tick at `45%`; `365d Percentile >= 50th` with amber tick at `50%`), regime routing summary (`UP→Put Credit · MIX→Condor · DN→Cash`), and Davey quit-point status.
  3. **`Journal.tsx`:** Clean segmented sub-tab bar switching between `Activity Stream` (`<Activity />`) and `Digests & Reports` (`<Reports />`). In `Reports.tsx`, delete the obsolete `"News view: Shadow mode"` row (`Phase 6` permanently killed in `P6.0`).
  4. **`Approvals.tsx`, `Controls.tsx`, `Backtest.tsx`:**
     - `Approvals.tsx`: Keep 100% of approve/size-fraction (`Full`/`Half`/`Quarter` — shrink-only)/deny logic untouched; add a visual 6h expiry `<LimitGauge />` and `±2%` void-drift pill; style all controls with Dark Quant Terminal tokens.
     - `Controls.tsx`: Keep 100% of Halt / Resume / Flatten (`confirm: "FLATTEN"`) and Settings editing untouched; add an expanded `<SubsidyStrip defaultExpanded />` + ping-pong recent fills table in a dedicated `Fee-Tier Subsidy` section.
     - `Backtest.tsx`: Replace hardcoded `#eee`/`#fff` Recharts gridlines/strokes/tooltips with Dark Quant Terminal CSS variables and `<ChartTooltip />`.
  5. **Forbidden Anti-Patterns:**
     - Zero occurrences of user-facing `"Shadow"` tab or `"Hypothetical shadow"` wording anywhere in `web/src/`.
     - Zero prose KPI paragraphs in `Strategies.tsx` or `Rules.tsx`.
     - Never alter approval size-fraction options (`1.0`, `0.5`, `0.25`) or flatten confirmation (`"FLATTEN"`).

- **Files:**
  - `web/src/pages/Strategies.tsx` *(new)*
  - `web/src/pages/Journal.tsx` *(new)*
  - `web/src/pages/Rules.tsx`
  - `web/src/pages/Reports.tsx`
  - `web/src/pages/Approvals.tsx`
  - `web/src/pages/Controls.tsx`
  - `web/src/pages/Backtest.tsx`
  - `web/src/App.tsx`
  - `web/src/api/client.ts`
  - `web/src/pages/Shadow.tsx` *(delete)*
  - `web/src/pages/Positions.tsx` *(delete — absorbed into `Strategies.tsx`)*
  - `web/src/__tests__/Shadow.test.tsx` *(delete)*
  - `web/src/__tests__/Positions.test.tsx` *(delete — tests migrated into `Strategies.test.tsx`)*
  - `web/src/__tests__/Strategies.test.tsx` *(new)*
  - `web/src/__tests__/Rules.test.tsx`
  - `web/src/__tests__/Reports.test.tsx`
  - `web/src/__tests__/Controls.test.tsx`
  - `web/src/__tests__/fixtures.ts`

- **Tests:**
  - `Strategies.test.tsx`: renders both `regime_composite` and `vrp_regime_options` cards, spot holdings + open orders + Plan inspector click-to-open/close, funding watch, `<OptionPayoffStrip />` for open `put_credit`/`iron_condor`, closed options blotter, empty states, and asserts zero `"shadow"` text in the rendered DOM.
  - `Rules.test.tsx`: asserts all 9 heat-matrix cells render with on/off classes and DVOL gate gauges render with `45%` / `50th` thresholds.
  - `Reports.test.tsx`: asserts obsolete `"News view"` / `"Shadow mode"` text is absent.
  - `Controls.test.tsx`: verifies Halt / Resume / Flatten safety flows still pass AND expanded Fee-Tier Subsidy section renders with fills table.
  - All remaining Vitest suites (`Activity`, `Approvals`, `Backtest`, `Overview`, `Primitives`, `StatusStrip`) pass green.

- **Done when:**
  - `Shadow.tsx` and `Positions.tsx` are removed; `App.tsx` has the exact 7 grouped tabs (`Command`, `Strategies`, `Approvals`, `Regime & Rules`, `Journal` | `Backtest Lab`, `Controls`).
  - `npm run build && npm test` is 100% green.
  - Screenshots of `Strategies` and `Regime & Rules` via `/?fixture=demo` are attached to the PR matching `docs/mockup-phase7.html`.
- **Out of scope:** Removing backend `/api/shadow` route (optional housekeeping PR later) or altering live trading/risk engine behavior.

---

### P7.4 Paper Fill Monotonic Timestamps, One-Shot Paper Repair CLI & Clean Decimal Error Formatting

- **Goal:**
  1. Fix the root cause of persistent paper-mode `PROBLEM: Ledger cannot be replayed from fills: cannot sell ... only ... held` watchdog alarms: in paper mode, `PingPongWorker._settle()` (and emergency-stop/flatten) books fills at wall-clock `now` via `PaperAdapter.fill_now()`, while `PaperAdapter.poll_fills()` stamps 5m-candle fills at `candle.open_time + 5m` (which can be earlier than an already-applied `fill_now` fill once the candle lands seconds later). When `accounting.replay()` sorts by `Fill.time`, the later sell sorts before the earlier buy that funded it and permanently wedges the watchdog alarm.
  2. Keep the watchdog ledger replay check **100% enabled and strict** in both `paper` and `live` modes (never silence or weaken ledger integrity checks!), while enforcing strictly monotonic fill timestamps in `PaperAdapter` and savepoint-guarded `apply_fill` in paper `PingPongWorker._settle()`.
  3. Add a strictly paper-only idempotent repair helper + CLI (`python -m trader.ledger repair-paper-timestamps [--apply]`) to fix any already-inverted historical `paper` `fills.time` rows in an existing Postgres database (dry-run by default; verifies `accounting.replay()` succeeds cleanly; refuses `live` mode).
  4. Strip 18-decimal trailing zeros (`0.004137310000000000` → `0.00413731`) in all ledger/watchdog/reconcile error and alarm strings via a shared `accounting.fmt_decimal()` helper (no scientific notation).
- **Depends on:** `main`.
- **Execution model:** **Devin Lite**.
- **Branch:** `devin/p7.4-paper-fill-monotonic-and-decimal-fmt`.
- **Read budget:**
  - `src/trader/ledger/accounting.py` (all, 285 lines)
  - `src/trader/execution/paper.py` (lines 100–200)
  - `src/trader/execution/ping_pong.py` (lines 243–299)
  - `src/trader/ops/watchdog.py` (lines 158–207)
  - `src/trader/execution/reconcile.py` (lines 80–135)
- **Files:**
  - `src/trader/ledger/accounting.py`
  - `src/trader/ledger/__main__.py` *(new)*
  - `src/trader/execution/paper.py`
  - `src/trader/execution/ping_pong.py`
  - `src/trader/ops/watchdog.py`
  - `src/trader/execution/reconcile.py`
  - `tests/ledger/test_paper_replay_monotonic.py` *(new)*
- **Interfaces & Exact Steps:**
  1. **`src/trader/ledger/accounting.py`:**
     - Add pure formatter:
       ```python
       def fmt_decimal(x: Decimal) -> str:
           """Format a Decimal without trailing fractional zeros or scientific notation."""
           norm = x.normalize()
           if norm == 0:
               return "0"
           return format(norm, "f")
       ```
     - Use `fmt_decimal(...)` in every `ValueError` message in `_apply()` (lines 84, 88, 94) and `cost_basis()` (lines 158, 163), e.g. `f"cannot sell {fmt_decimal(qty)} {base}: only {fmt_decimal(held)} held"`.
     - In `_replay()`, make the sort key explicitly tie-break equal timestamps by `Fill.id` (`(step[0], step[1], step[3][0].id if step[3] is not None else 0)`).
     - Add strictly paper-only repair helper:
       ```python
       def repair_paper_fill_timestamps(
           session: Session, *, apply: bool = False
       ) -> int:
           """Clamp out-of-order paper ``fills.time`` rows to be monotonic in ``Fill.id`` order.

           Never touches ``live`` or ``shadow`` fills. When ``apply=False`` (dry run),
           counts rows that would be adjusted without mutating them. When ``apply=True``,
           updates ``fill.time = prev_time`` inside a savepoint and verifies
           ``replay(session, "paper")`` succeeds before returning the adjusted count.
           """
       ```
       - Query all `(Fill, Order)` where `Order.mode == "paper"` and `Order.shadow.is_(False)` ordered by `Fill.id`.
       - Track `prev_time: datetime | None = None`; whenever `prev_time is not None and fill.time < prev_time`, count it (and when `apply=True`, set `fill.time = prev_time`).
       - When `apply=True` and `count > 0`, run `session.flush()` and `replay(session, "paper")` inside `with session.begin_nested():` so any genuinely broken ledger raises and rolls back cleanly.
  2. **`src/trader/ledger/__main__.py` (new):**
     - Minimal `argparse` CLI with subcommand `repair-paper-timestamps [--apply]`.
     - Checks `get_settings().mode`: if `mode != "paper"`, prints an error to `stderr` and exits with code `1` (never touches a live deployment).
     - Prints how many paper fill timestamps need repair (dry run) or were repaired and verified via `accounting.replay(session, "paper")` (`--apply`).
  3. **`src/trader/execution/paper.py`:**
     - Add helper `_last_fill_time(self) -> datetime | None` querying `func.max(Fill.time)` joined with `Order` where `Order.mode == self._mode` and `Order.shadow.is_(False)`.
     - In `poll_fills(self, since)`:
       - Before building `candidates`, fetch `floor_time = self._last_fill_time()`.
       - For each candidate (when `not order.shadow`), clamp `fill_time = max(candle.open_time + _PERIOD, floor_time)` if `floor_time is not None` else `candle.open_time + _PERIOD`.
       - After sorting candidates, enforce monotonicity across the emitted batch (`if floor_time is not None and time < floor_time: time = floor_time; floor_time = time`) so `poll_fills` never emits a fill earlier than an already-recorded fill or an earlier fill in the same batch.
     - In `fill_now(self, order, price, time, maker=False)`:
       - When `not order.shadow`, fetch `floor_time = self._last_fill_time()` and clamp `time = max(time, floor_time)` if `floor_time is not None` else `time`.
  4. **`src/trader/execution/ping_pong.py` (`_settle()`, ~L261–271):**
     - Wrap the paper `PaperAdapter` fill application (`session.add(fill)` + `accounting.apply_fill(session, fill)`) in `with session.begin_nested():` catching `ValueError` just like the live path (lines 275–297): mark `order.status = "rejected"` and log a `fill_rejected` warning/error event instead of leaving a half-applied state or crashing the tick.
  5. **`src/trader/ops/watchdog.py` (~L194) & `src/trader/execution/reconcile.py` (~L125):**
     - Format balance diff numbers with `accounting.fmt_decimal(...)` so mismatch alarms never show 18 trailing zeros.
- **Tests (`tests/ledger/test_paper_replay_monotonic.py` new):**
  1. `fmt_decimal`: tests `Decimal("0.004137310000000000") == "0.00413731"`, `Decimal("1000.000000000000000000") == "1000"`, `Decimal("0.000000010000000000") == "0.00000001"`, `Decimal("-0.000000000000000000") == "0"`.
  2. Error message formatting: `_apply` oversell error says `cannot sell 0.00413731 BTC: only 0.00413564 held` (no trailing zeros).
  3. Monotonic paper fills regression: book a `fill_now` BUY at `14:05:10`, then run `PaperAdapter.poll_fills()` on a `14:00–14:05` candle filling a SELL whose raw candle close is `14:05:00` → assert the SELL fill is clamped to `>= 14:05:10` and `accounting.replay(session, "paper")` succeeds with zero errors!
  4. `repair_paper_fill_timestamps`: seed an inverted paper BUY (`id=1, time=14:05:10`) + SELL (`id=2, time=14:05:00`) where `replay()` fails before repair → dry run (`apply=False`) returns `1` without mutating; `apply=True` returns `1`, clamps SELL to `14:05:10`, and `accounting.replay()` succeeds cleanly; live-mode fills are untouched.
  5. Paper `PingPongWorker._settle()`: an oversell attempt on a stale resting paper sell order rolls back cleanly inside the savepoint, marks the order `rejected`, and leaves `accounting.replay()` intact.
- **Done when:**
  - All new and existing pytest tests pass (`ruff check .`, `ruff format --check .`, `mypy src/trader`, `pytest -q --tb=short` all green).
  - `tests/backtest/test_baseline_regression.py` passes untouched.
  - Watchdog ledger replay stays 100% active in both `paper` and `live` modes (no alarms suppressed).
- **Out of scope:** Suppressing or weakening `watchdog` or `reconcile` alarms; altering live order placement, approval gates, or the `35%` halt.
