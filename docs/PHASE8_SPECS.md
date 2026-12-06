# Phase 8: Yield Harvester Read-Only Integration & DeFi Paper Trial UI — Per-Session Specifications

Written so that **Devin.ai** can execute **one small, atomic spec at a time** without touching `trader`'s live/paper trading engine, risk limits, or backtest baselines. Read `AGENTS.md`, `docs/SPECS.md` section A, and Section 0 below once, then **only** your assigned spec.

> **Companion Visual Contract:** Open [`docs/mockup-phase8.html`](mockup-phase8.html) in a browser before implementing `P8.1` or `P8.2`. It is the canonical pixel, color, layout, and density reference for Phase 8.

> **Scope of Phase 8 (`P8.0`–`P8.2`):**
> 1. Wire the sibling **`yield-harvester`** DeFi liquidity yield harvesting backend (`http://yield-harvester-api:8088`, 100% read-only HTTP API) into `trader` through an auth-protected, strictly read-only `/api/yield/*` proxy — **zero changes needed in `yield-harvester`**.
> 2. Present Yield Harvester as an **independent external DeFi strategy** (never mixed into `trader`'s `80/20` Spot+Options NAV, `35%` drawdown halt, or spot ledger).
> 3. Because Yield Harvester's paper trial tracks **all 5 `$5,000` paper portfolios in concert** (`mode_a_5k`, `mode_b_trend_5k`, `mode_b_trend_and_tvl_5k`, `spot_hodl_5k`, `usdc_only_5k`, plus `$1k`/`$10k` Mode A scaling tiers), display all 5 portfolios side-by-side in concert on BOTH the dedicated **`Yield`** tab (`P8.1`) and the compact **`Command`** center summary strip (`P8.2`).

---

## 0. Conventions, Safety Invariants & Model Rules for Devin Sessions

Follow every rule in `AGENTS.md` and `docs/SPECS.md` section A, plus these Phase 8 rules:

1. **One spec, one branch, one PR:** Branch `devin/<spec-id>-<slug>` targeting `main` of `babcoccl/trader`. Stop after opening the PR; do not start the next spec.
2. **Hard isolation & safety invariants (NEVER violate):**
   - **100% Read-Only:** `/api/yield/*` exposes `GET` routes only. Never add write endpoints, wallet signing, or order placement for DeFi venues.
   - **Never** mix Yield Harvester balances, PnL, or drawdowns into `GET /api/strategies`, `GET /api/status`, `accounting`, `risk`, `watchdog`, or the `35%` halt.
   - **Graceful Degradation:** When `TRADER_YIELD_HARVESTER_URL` is unset, or when the upstream container is down/slow (strict timeout, default `3.0s`), `/api/yield/summary` MUST return `200 OK` with `configured=False` or `reachable=False` — never a 500 error, never stalling `trader`'s core routes.
   - **Never** touch `src/trader/risk/`, `src/trader/plans/`, `src/trader/execution/`, `src/trader/engine/`, `src/trader/ledger/`, `src/trader/backtest/`, or `tests/backtest/test_baseline_regression.py`.
3. **Zero new third-party dependencies:**
   - Python: stdlib (`urllib.request`, `urllib.error`, `urllib.parse`, `json`, `re`) + existing FastAPI/Pydantic v2 (`mypy --strict` clean). **Do NOT add `httpx` or `requests`.**
   - Web: React 18 + TanStack Query 5 + Recharts 2.15 + existing `tokens.css` & UI primitives only. **Do NOT install new npm packages.**
4. **Files & Read budget rule:** Create or modify **only** the files listed under **Files** in your assigned spec. Respect each spec's **Read budget**.
5. **Full CI gate commands (document both forms in PR descriptions):**
   - **Backend (`P8.0`):**
     - Linux / macOS: `ruff check . && ruff format --check . && mypy src/trader && pytest -q --tb=short`
     - Windows PowerShell: `ruff check .; ruff format --check .; mypy src/trader; pytest -q --tb=short`
   - **Frontend (`P8.1`–`P8.2`):**
     - Linux / macOS: `cd web && npm test && npm run build`
     - Windows PowerShell: `Set-Location web; npm test; npm run build`

---

## 1. Reusable One-Swap Devin Session Prompts

### A. Backend Prompt — **Devin Lite** (`P8.0`)

```text
SPEC_ID = P8.0

Implement ONLY spec `SPEC_ID` from `docs/PHASE8_SPECS.md` on branch `devin/<spec-id>-<slug>` (exact slug in `docs/PHASE8_SPECS.md` section 2) and open one PR to `main`.

Rules:
- Use terse `caveman` style for chat narration and PR summary ONLY. Never compress Python code, type hints, docstrings, or tests.
- Read ONLY `AGENTS.md`, `docs/PHASE8_SPECS.md` section 0, and section `P8.0` — obey the Read budget.
- Touch ONLY the files listed under "Files" in your spec. Zero new pip dependencies (use stdlib `urllib.request`); `mypy --strict` clean.
- Never weaken auth, live safety gates, or `tests/backtest/test_baseline_regression.py`.
- Iterate with targeted pytest, then run the full backend gate ONCE before PR:
  - Linux/macOS: `ruff check . && ruff format --check . && mypy src/trader && pytest -q --tb=short`
  - PowerShell:  `ruff check .; ruff format --check .; mypy src/trader; pytest -q --tb=short`
- PR summary: what was built, how each "Done when" line was checked, what is not done.
```

### B. Frontend Prompt — **Devin Standard+** (`P8.1`, `P8.2`)

```text
SPEC_ID = P8.1

Implement ONLY spec `SPEC_ID` from `docs/PHASE8_SPECS.md` on branch `devin/<spec-id>-<slug>` (exact slug in `docs/PHASE8_SPECS.md` section 2) and open one PR to `main`.

Visual-craft & execution rules:
- Use terse `caveman` style for chat narration and PR summary ONLY. Never compress TypeScript, TSX, CSS, or tests.
- Read ONLY `AGENTS.md`, `docs/PHASE8_SPECS.md` section 0, your assigned `SPEC_ID` section, and `docs/mockup-phase8.html` (canonical visual reference).
- Obey the spec's Visual Contract strictly: Dark Quant Terminal `tokens.css`, tabular monospace numbers (`tabular-nums`), right-aligned `.blotter` tables, custom `<ChartTooltip />`, zero prose KPI paragraphs, zero new npm packages.
- Touch ONLY the files listed under "Files" in your spec.
- Iterate with targeted Vitest runs, then run the full web gate ONCE before PR:
  - Linux/macOS: `cd web && npm test && npm run build`
  - PowerShell:  `Set-Location web; npm test; npm run build`
- Include a screenshot of the `?fixture=demo` dark-terminal view in the PR description alongside how each "Done when" line was checked.
```

---

## 2. Execution Sequence

```text
P8.0 (Backend — Devin Lite: TRADER_YIELD_HARVESTER_URL config + read-only /api/yield/* proxy + optional Docker trader-net snippet)
  │
  ▼
P8.1 (Frontend — Devin Standard+: Yield tab showing all 5 paper portfolios in concert — 4 KPIs, All-5 NAV/Alpha chart, Crash-Brake Radar, Scorecard, Holdings/Scan/Scaling, Trades/Briefings)
  │
  ▼
P8.2 (Frontend — Devin Standard+: Compact 12-col 5-portfolio YieldSummaryCard at bottom of Command Center Overview)
```

| Spec | Branch Slug | Target Model | ~Scope | Depends On | Status |
|---|---|---|---|---|---|
| `P8.0` | `devin/p8.0-yield-harvester-proxy-api` | **Devin Lite** | ~200 LOC Py + tests | `main` | Ready |
| `P8.1` | `devin/p8.1-yield-harvester-tab-ui` | **Devin Standard+** | ~480 LOC TSX/CSS + Vitest | `P8.0` | Queued |
| `P8.2` | `devin/p8.2-command-center-yield-card` | **Devin Standard+** | ~150 LOC TSX + Vitest | `P8.1` | Queued |

---

## 3. Specifications

---

### P8.0 Read-Only `/api/yield/*` Proxy & Synology Docker Wiring

- **Goal:** Add an optional, strictly read-only, auth-protected proxy in `trader`'s FastAPI server that consumes `yield-harvester`'s read-only HTTP API (`GET /api/health`, `/api/briefing/latest`, `/api/briefing/history`, `/api/briefing/{YYYY-MM-DD}.md`, `/api/scan/latest`, `/api/ledger/nav`, `/api/ledger/trades`) with graceful unconfigured/offline handling and zero impact on `trader`'s trading engine.
- **Depends on:** `main`.
- **Execution model:** **Devin Lite**.
- **Branch:** `devin/p8.0-yield-harvester-proxy-api`.
- **Read budget:**
  - `src/trader/core/config.py` (all, 93 lines)
  - `src/trader/api/app.py` (all, 94 lines)
  - `src/trader/api/schemas.py` (lines 1–35, lines 495–520)
  - `.env.example` (all, 38 lines)
  - `docker-compose.yml` (lines 28–60 and lines 140–153)
  - `tests/api/test_api.py` (lines 270–310 for auth-required route list)
- **Files:**
  - `src/trader/core/config.py`
  - `src/trader/api/schemas.py`
  - `src/trader/api/routes/yield_harvester.py` *(new)*
  - `src/trader/api/app.py`
  - `.env.example`
  - `docker-compose.yml`
  - `tests/api/test_api.py`
  - `tests/api/test_yield_harvester_api.py` *(new)*
- **Interfaces & Exact Steps:**
  1. **Configuration (`src/trader/core/config.py`, `.env.example`, `docker-compose.yml`):**
     - In `Settings`:
       ```python
       # Optional read-only Yield Harvester API base URL (Phase 8), e.g.
       # "http://yield-harvester-api:8088". Empty string disables integration.
       yield_harvester_url: str = ""
       yield_harvester_timeout_seconds: float = Field(default=3.0, gt=0.0, le=30.0)
       ```
     - In `.env.example`: document `# TRADER_YIELD_HARVESTER_URL=http://yield-harvester-api:8088` and `# TRADER_YIELD_HARVESTER_TIMEOUT_SECONDS=3.0`.
     - In `docker-compose.yml`:
       - Under `api.environment`, pass through:
         - `TRADER_YIELD_HARVESTER_URL: ${TRADER_YIELD_HARVESTER_URL:-}`
         - `TRADER_YIELD_HARVESTER_TIMEOUT_SECONDS: ${TRADER_YIELD_HARVESTER_TIMEOUT_SECONDS:-3.0}`
       - Add a cleanly commented optional `networks:` snippet at the bottom of `docker-compose.yml` (matching `yield-harvester/docker-compose.yml`'s `trader-net` snippet) showing how to attach `api` to a shared external Synology Docker network (`docker network create trader-net`) so `TRADER_YIELD_HARVESTER_URL=http://yield-harvester-api:8088` resolves internally without exposing port `8088`.
  2. **Pydantic response schemas (`src/trader/api/schemas.py`):**
     ```python
     class YieldSummaryOut(BaseModel):
         configured: bool
         reachable: bool
         error: str | None = None
         health: dict[str, Any] | None = None
         briefing: dict[str, Any] | None = None
         scan: dict[str, Any] | None = None


     class YieldNavOut(BaseModel):
         configured: bool
         reachable: bool
         error: str | None = None
         count: int = 0
         rows: list[dict[str, Any]] = Field(default_factory=list)


     class YieldTradesOut(BaseModel):
         configured: bool
         reachable: bool
         error: str | None = None
         count: int = 0
         rows: list[dict[str, Any]] = Field(default_factory=list)


     class YieldBriefingHistoryOut(BaseModel):
         configured: bool
         reachable: bool
         error: str | None = None
         dates: list[str] = Field(default_factory=list)


     class YieldBriefingDocOut(BaseModel):
         date: str
         markdown: str
     ```
  3. **Proxy module (`src/trader/api/routes/yield_harvester.py`, new) + register in `src/trader/api/app.py`:**
     - `router = APIRouter(dependencies=[AuthRequired])`.
     - Strict date validator: `DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")` and strict portfolio-id validator `PORTFOLIO_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")` (reject invalid values with `400`).
     - Pure fetch helpers (injectable/monkeypatchable for offline tests):
       - `_fetch_json(base_url: str, path: str, timeout: float) -> tuple[int, Any]`
       - `_fetch_text(base_url: str, path: str, timeout: float) -> tuple[int, str]`
       - Uses `urllib.request.urlopen(req, timeout=timeout)` with `User-Agent: trader-api/1.0`. Handles `urllib.error.HTTPError` cleanly (returns `(exc.code, None)` without crashing on `404` when a report file does not exist yet!) and raises `OSError`/`TimeoutError`/`ValueError` on unreachable/malformed upstreams so callers catch and return `reachable=False, error=str(exc)`.
     - **Exact Routes (GET only):**
       1. `GET /api/yield/summary` → `YieldSummaryOut`:
          - If `not base_url`: return `YieldSummaryOut(configured=False, reachable=False)`.
          - Fetch `/api/health`; if unreachable/error → return `YieldSummaryOut(configured=True, reachable=False, error=str(exc))`.
          - Fetch `/api/briefing/latest` (treat upstream `404` as `None`, not unreachable — handles brand-new uninitialized ledger cleanly!) and `/api/scan/latest` (`404` → `None`).
          - Return `YieldSummaryOut(configured=True, reachable=True, health=..., briefing=..., scan=...)`.
       2. `GET /api/yield/nav` (`portfolio_id: str | None = None`, `days: int | None = Query(default=None, ge=1, le=730)`) → `YieldNavOut`:
          - If unconfigured → `configured=False, reachable=False`.
          - **Important upstream quirk:** Do NOT pass `days` directly as upstream `limit` when `portfolio_id` is omitted, because upstream `daily_nav.jsonl` has 7 rows per day (`rows[-limit:]` would truncate days!). Instead, request `/api/ledger/nav?order=asc` (plus `&portfolio_id=...` only when given), and if `days` is provided, filter `rows` locally to the most recent `days` distinct `date` values (preserving ascending date order!).
       3. `GET /api/yield/trades` (`portfolio_id: str | None = None`, `limit: int = Query(default=100, ge=1, le=500)`, `order: Literal["asc", "desc"] = "desc"`) → `YieldTradesOut`:
          - Proxies `/api/ledger/trades` with validated query params; graceful unconfigured/unreachable fallback.
       4. `GET /api/yield/briefings` → `YieldBriefingHistoryOut`:
          - Proxies `/api/briefing/history`; graceful unconfigured/unreachable fallback.
       5. `GET /api/yield/briefings/{day}` → `YieldBriefingDocOut`:
          - Validates `DATE_RE.match(day)` (`400` on invalid date / path traversal).
          - Returns `503` if unconfigured or unreachable, `404` if upstream returns `404`, else `YieldBriefingDocOut(date=day, markdown=text)`.
  4. **Auth test (`tests/api/test_api.py`):** Add `"/api/yield/summary"` to the auth-required route list.
- **Tests (`tests/api/test_yield_harvester_api.py`, new — 100% offline):**
  1. Unauthenticated requests to `/api/yield/summary`, `/api/yield/nav`, `/api/yield/trades`, `/api/yield/briefings` return `401`.
  2. Unconfigured (`TRADER_YIELD_HARVESTER_URL=""`) returns `200` with `configured=False, reachable=False` on summary/nav/trades/briefings (and `503` on `/api/yield/briefings/2026-12-06`).
  3. Unreachable upstream (`OSError` / timeout) returns `200` with `configured=True, reachable=False` and non-empty `error` string.
  4. Mocked upstream responses:
     - `/api/yield/summary` aggregates `health`, `briefing`, and `scan`, and handles `404` on `/api/briefing/latest` cleanly (`briefing=None, reachable=True`).
     - `/api/yield/nav?days=2` across 5 portfolios × 4 days returns all 5 portfolios for the latest 2 distinct dates (`10` rows, NOT truncated to 2 rows!).
     - `/api/yield/trades?portfolio_id=mode_a_5k&limit=20` forwards filters cleanly; invalid `portfolio_id` (`../bad`) returns `400`.
     - `/api/yield/briefings/2026-12-06` returns markdown; `/api/yield/briefings/..%2Fsecret` or `2026-13` returns `400`/`404`.
- **Done when:**
  - All new and existing backend tests pass (`ruff check .`, `ruff format --check .`, `mypy src/trader`, `pytest -q --tb=short` all green).
  - `tests/backtest/test_baseline_regression.py` passes untouched.
- **Out of scope:** Frontend UI (`P8.1`–`P8.2`); any edits inside the `yield-harvester` repository.

---

### P8.1 Dedicated `Yield` Tab — All 5 DeFi Paper Portfolios in Concert

- **Goal:** Add the **`Yield`** operational tab to `trader`'s Dark Quant Terminal UI (`web/src/pages/Yield.tsx`), showing all 5 `$5,000` Yield Harvester paper portfolios in concert (comparative NAV & Yield Alpha charts, Crash-Brake Radar & Safety Gate Blocks, interactive 5-portfolio Scorecard, tabbed Active DeFi Holdings / Top Ranked Scan / Capital Scaling, and tabbed Trade Blotter / Dated Markdown Briefings).
- **Depends on:** `P8.0`.
- **Execution model:** **Devin Standard+**.
- **Branch:** `devin/p8.1-yield-harvester-tab-ui`.
- **Visual Reference:** `docs/mockup-phase8.html` (`#tab-yield`).
- **Read budget:**
  - `docs/mockup-phase8.html` (lines 1–350)
  - `web/src/App.tsx` (all, 147 lines)
  - `web/src/api/client.ts` (lines 1–60 and last 100 lines)
  - `web/src/lib/demoFixtures.ts` (first 80 lines + tail)
  - `web/src/components/primitives/{KpiCard,LimitGauge,ChartTooltip}.tsx`
  - `web/src/styles/tokens.css`
- **Files:**
  - `web/src/styles/tokens.css` *(add `--accent-yield: #2dd4bf;` and `.pill--defi` if not present)*
  - `web/src/api/client.ts`
  - `web/src/lib/demoFixtures.ts`
  - `web/src/pages/Yield.tsx` *(new)*
  - `web/src/App.tsx`
  - `web/src/__tests__/Yield.test.tsx` *(new)*
- **5-Part Visual Contract (STRICT):**
  1. **Navigation & Alert Dot (`App.tsx`):**
     - Add `"Yield"` to `OPERATIONAL_TABS` right after `"Strategies"`: `["Command", "Strategies", "Yield", "Approvals", "Regime & Rules", "Journal"]`.
     - Query `api.yieldSummary()` with `refetchInterval: 60_000`; when `configured && reachable` and (`briefing?.alerts.length > 0` or `health?.status === "degraded"`), show an amber `.nav__dot` badge on the `Yield` tab.
  2. **Graceful Unconfigured / Offline / Uninitialized States:**
     - `configured === false`: sleek dark card explaining `TRADER_YIELD_HARVESTER_URL` is not set, with copyable Synology `.env` example (`TRADER_YIELD_HARVESTER_URL=http://yield-harvester-api:8088`).
     - `configured === true && reachable === false`: crimson-accented offline banner showing `error` and retry button.
     - `reachable === true && !briefing`: clean `"Paper ledger not initialized yet — run paper-init in yield-harvester-worker"` card (still displaying `health` and `scan` if present).
  3. **Exact 4-Row 12-Column Layout when Populated (`docs/mockup-phase8.html` `#tab-yield`):**
     - **Header strip + conditional Alert bar:** `Yield Harvester · DeFi Paper Trial` + `DEFI · PAPER (5 PORTFOLIOS)` pill + `FRESH` / `STALE` pill + `"Isolated DeFi ledger · Separate from Trader 80/20"` subtitle; warning alert bar rendered whenever `briefing.alerts.length > 0`.
     - **Row 1 (`.kpi-grid-4`, 4 equal cards):**
       1. `Leading $5k Strategy`: highest `value_usd` among the 5 core scorecard rows, signed total return %, comparison vs `spot_hodl_5k`.
       2. `Best Yield Alpha vs HODL`: highest `extra_vs_hodl_usd` across the 4 yield strategies + Mode A annualized friction (`< 0.50%/yr` check).
       3. `Mode A Native Coin Growth`: `ETH` and `SOL` signed `%` unit growth from `briefing.coin_growth.mode_a_5k`.
       4. `Phase 2D Readiness Gate`: `Day {days_completed} / {days_required}`, `<LimitGauge />` or progress bar, `PASS`/`PENDING` pill, stale freezes & duplicate check counts.
     - **Row 2 (`.grid-12`: `col-8` Chart + `col-4` Crash-Brake Radar & Safety Gates):**
       - **`col-8` Recharts `<ComposedChart height={260}>` with `<ChartTooltip />`:**
         - Segmented mode toggle: **`All 5 NAV`** (default — plots all 5 `$5k` portfolios simultaneously: `mode_a_5k` `#2dd4bf`, `mode_b_trend_5k` `#a78bfa`, `mode_b_trend_and_tvl_5k` `#10b981`, `usdc_only_5k` `#94a3b8`, and `spot_hodl_5k` dashed `#f59e0b`) | **`Yield Alpha ($)`** (plots `yield_alpha_usd` for all 4 active yield strategies against a `$0` dashed `<ReferenceLine y={0} />`).
         - Window toggle: `30D` | `90D` | `ALL`.
       - **`col-4` Crash-Brake Radar & Safety Gates:**
         - `ETH vs 50d SMA` and `SOL vs 50d SMA` rows showing spot, SMA50, signed `% from SMA`, `days_below_sma`, and `CLEAR` / `NEAR ±2%` / `BRAKE ACTIVE` pill.
         - `Combined DeFi TVL (60d Peak)` `<LimitGauge />` against `-25%` macro stress trigger.
         - `Active Safety Gate Blocks` compact pills from `briefing.scan_blocks` (`oracle_not_live`, `tvl_below_floor`, `pt_expiry_too_close`, `bad_debt_quarantine`).
     - **Row 3 (`col-12` Interactive `$5,000` Paper Scorecard):**
       - Right-aligned `.blotter` showing all 5 portfolios (`Portfolio`, `Started`, `Now Worth`, `Today`, `Total PnL`, `Extra vs HODL`, `Max DD`, `Moves`, `Fees`).
       - Clicking a row toggles selection to filter the Holdings & Trade Blotter below (clicking again or clicking an `"All Portfolios"` pill resets to showing all portfolios in concert!).
     - **Row 4 (`.grid-12`: `col-7` Venues & Scaling + `col-5` Rotations & Briefings):**
       - **`col-7` sub-tabs:** `Holdings` (defaults to all portfolios with portfolio badge, sleeve, venue, protocol/chain, value, live APY, days held; respects scorecard filter) | `Top Ranked Scan` (top venues per sleeve from `scan.rankings` / `briefing.scan_top` with score APY, live APY, TVL, gas, oracle) | `Scaling $1k/$5k/$10k` (`briefing.scaling` table showing annualized friction & L1 Pendle active flag).
       - **`col-5` sub-tabs:** `Trade Blotter` (`api.yieldTrades()`, right-aligned cost/amount, action pills `ENTER`/`ROTATE`/`RISK_OFF`/`RISK_ON`/`EMERGENCY_EXIT`, respects scorecard filter) | `Briefing (MD)` (date `<select>` populated from `api.yieldBriefings()` + rendered monospace briefing panel from `api.yieldBriefing(selectedDate)`).
  4. **Dev Preview Fixtures (`demoFixtures.ts`):** Add realistic populated `demoYieldSummary`, `demoYieldNav` (14 days × 5 portfolios), `demoYieldTrades`, `demoYieldBriefings`, and `demoYieldBriefingDoc` wired into `?fixture=demo`.
  5. **Forbidden Anti-Patterns:** Zero light-mode hardcoded hex values; zero proportional numeric columns; zero mixing of Yield Harvester figures into `trader`'s `80/20` portfolio totals; zero `"shadow"` wording.
- **Tests (`web/src/__tests__/Yield.test.tsx`, new):**
  1. Renders Unconfigured setup state cleanly when `configured: false`.
  2. Renders Offline error banner when `configured: true, reachable: false`.
  3. Renders populated all-5-portfolios view: all 5 scorecard rows, 4 hero KPI cards, alert banner, ETH/SOL radar rows + DeFi TVL gauge + safety block pills.
  4. Toggles chart mode (`All 5 NAV` ↔ `Yield Alpha ($)`), switches `Holdings` / `Top Ranked Scan` / `Scaling $1k/$5k/$10k`, switches `Trade Blotter` / `Briefing (MD)` and loads a dated briefing, and filters Holdings/Trades when clicking a Scorecard row.
- **Done when:**
  - `npm test` and `npm run build` pass cleanly.
  - `Yield` tab matches `docs/mockup-phase8.html` (`?fixture=demo` screenshot in PR).
- **Out of scope:** Command Center summary card (`P8.2`); backend changes.

---

### P8.2 Command Center 5-Portfolio Yield Harvester Summary Strip

- **Goal:** Add a compact, scannable 12-column horizontal **Yield Harvester** summary strip (`YieldSummaryCard.tsx`) at the bottom of the **`Command`** tab (`Overview.tsx`) showing all 5 `$5,000` paper portfolios in concert alongside freshness, Phase 2D trial progress, ETH/SOL/TVL radar chips, and one-click navigation into the `Yield` tab.
- **Depends on:** `P8.1`.
- **Execution model:** **Devin Standard+**.
- **Branch:** `devin/p8.2-command-center-yield-card`.
- **Visual Reference:** `docs/mockup-phase8.html` (`#tab-command`).
- **Read budget:**
  - `docs/mockup-phase8.html` (lines 350–440)
  - `web/src/pages/Overview.tsx` (lines 450–515 and lines 840–930)
  - `web/src/App.tsx` (lines 100–147)
  - `web/src/__tests__/Overview.test.tsx`
- **Files:**
  - `web/src/components/YieldSummaryCard.tsx` *(new)*
  - `web/src/pages/Overview.tsx`
  - `web/src/App.tsx` *(widen `Overview` `onNavigate` prop type to `"Strategies" | "Yield"`)*
  - `web/src/__tests__/Overview.test.tsx`
- **5-Part Visual Contract (STRICT):**
  1. **Visibility & Graceful States:**
     - When `yieldSummary.data?.configured === false` (or query not configured): render `null` so non-Yield-Harvester setups have zero extra chrome on `Command`.
     - When `configured === true && reachable === false`: render a compact single-line dark card (`Yield Harvester · DEFI · PAPER · OFFLINE` + error summary + `Open Yield →` button).
  2. **Populated Layout (`docs/mockup-phase8.html` `#tab-command`):**
     - Header row: `Yield Harvester · DeFi Paper Trial` + `DEFI · PAPER` pill + `FRESH`/`STALE` pill + `DAY X / 14` pill + conditional amber `N ALERT(S)` pill on the left; compact `ETH`, `SOL`, `TVL` radar chips + `Open Yield →` button on the right.
     - Body: `.pf-strip` (`grid-template-columns: repeat(5, minmax(0, 1fr))` on desktop, collapsing to 2 cols `<1120px`) displaying **all 5 core `$5,000` portfolios side-by-side**:
       - Each tile (`.pf-tile`, clickable button calling `onNavigate?.("Yield")`) displays its color swatch, concise portfolio name, monospace `$value`, signed `% return`, signed `extra_vs_hodl_usd` (`Baseline ($0.00)` for `spot_hodl_5k`), and `DD -X.X%`.
  3. **Strict Isolation:** Never add Yield Harvester's `$5,000` paper capital into Row 1's `80/20 Portfolio Equity` KPI or `Strategies` card.
- **Tests (`web/src/__tests__/Overview.test.tsx`):**
  1. When `api.yieldSummary()` returns `configured: false`, no Yield Harvester card renders on `Command`.
  2. When `api.yieldSummary()` returns populated 5-portfolio data, renders all 5 portfolio tiles (`Mode A`, `Mode B Trend`, `Mode B Trend+TVL`, `Spot HODL`, `USDC Only`), radar chips, `DAY X / 14` pill, and clicking `Open Yield →` or any tile calls `onNavigate("Yield")`.
  3. When `configured: true, reachable: false`, renders compact `OFFLINE` state cleanly without breaking the rest of `Command`.
- **Done when:**
  - `npm test` and `npm run build` pass cleanly.
  - Screenshot of `Command` tab via `?fixture=demo` showing Row 4 5-portfolio Yield Harvester strip attached in PR.
- **Out of scope:** Modifying `Yield.tsx` or backend routes.
