# Phase 3: Unattended Paper Core & `IBIT` `vol_vrp_condor` Shadow/Paper Sleeve — Per-Session Specifications

Written so that a session on **Gemini Hydrogen** can execute **one small spec at a time** without making design choices. Read `AGENTS.md` and `docs/SPECS.md` section A once, then only your assigned spec below.

---

## 0. Conventions & Guardrails for Every Phase 3 Session

Follow every rule in `AGENTS.md` and `docs/SPECS.md` section A, plus these Phase 3 rules:

1. **One spec, one branch, one PR:** Branch `devin/<spec-id>-<slug>` targeting `main`. Do not start the next spec.
2. **Hard live-safety invariants (NEVER violate):**
   - Never weaken live-mode approval requirements, `risk.check_plan()`, staleness checks, or the 35% drawdown halt.
   - Any unattended auto-approval flag (`paper_auto_approve_all`) MUST be a hard no-op whenever `settings.mode != "paper"` or `settings.live_enabled` is `True`.
   - Shadow sleeves (`src/trader/shadow/`) NEVER create plans, orders, fills, or modify live/paper balances.
3. **No real API keys or paid data in code/tests:** All tests must pass offline with mocked HTTP / synthetic fixtures. Never commit vendor CSVs (`ibit_canonical.csv`, `raw_ibit_eod.csv`, `ibit_options_eod.csv`).
4. **Files rule:** Create or modify only the files listed under **Files** in your spec.
5. **Checks (document both PowerShell and Unix forms):**
   - Linux / macOS: `ruff check . && ruff format --check . && mypy src/trader && pytest`
   - Windows PowerShell: `ruff check .; ruff format --check .; mypy src/trader; pytest`

---

## 1. Execution Sequence

```text
P3.1 (Unattended paper-mode auto-approval — paper-only, live-mode untouched)
  │
  ▼
P3.2 (Daily Deribit DVOL collector + vol_index DB table & Alembic migration)
  │
  ▼
P3.3 (vol_vrp_condor shadow sleeve: BTC regime + DVOL gate -> IBIT defined-risk paper lifecycle)
  │
  ▼
P3.4 (Daily/weekly digest reporting for vrp_condor + optional read-only IBIT quote hook)
```

| Spec | Branch Slug | Execution Model | ~Scope |
|---|---|---|---|
| `P3.1` | `devin/p3.1-paper-unattended-auto-approve` | Gemini Hydrogen | ~70 LOC + tests |
| `P3.2` | `devin/p3.2-deribit-dvol-collector` | Gemini Hydrogen | ~120 LOC + migration + tests |
| `P3.3` | `devin/p3.3-vrp-options-shadow-sleeve` | Gemini Hydrogen | ~160 LOC + tests |
| `P3.4` | `devin/p3.4-vrp-digest-and-quote-hook` | Gemini Hydrogen | ~100 LOC + tests |

---

## 2. Specifications

---

### P3.1 Unattended Paper-Mode Auto-Approval (`paper_auto_approve_all`)

- **Goal:** Allow the owner to run strategic buys and sells in **paper mode** completely unattended without manually approving each daily/intraday plan, while keeping **live mode** approval, `risk.check_plan()`, price-freshness checks, and the 35% drawdown halt 100% intact.
- **Depends on:** existing `main`.
- **Execution model:** Gemini Hydrogen.
- **Files:**
  - `src/trader/core/config.py`
  - `src/trader/core/runtime_settings.py`
  - `src/trader/api/routes/settings.py`
  - `src/trader/plans/approval.py`
  - `tests/plans/test_paper_auto_approve.py`
- **Interfaces:**
  - `core/config.py` (`Settings`): add `paper_auto_approve_all: bool = False` (env `TRADER_PAPER_AUTO_APPROVE_ALL`, default `False`).
  - `core/runtime_settings.py`: add `"paper_auto_approve_all"` to `OVERRIDE_KEYS`, `RuntimeOverrides`, and `load_runtime_overrides()`.
  - `api/routes/settings.py`: expose `"paper_auto_approve_all": (_ENV, _strict_bool("paper_auto_approve_all"))` in the settings registry, and reject setting it to `True` with HTTP `400` if `get_settings().mode != "paper"` or `get_settings().live_enabled`.
  - `plans/approval.py` (`maybe_auto_approve()`):
    - After checking `plan.status == "pending"` and `not risk.state(session, clock).halted` (and after the existing `ping_pong` check):
    - If `settings.mode == "paper" and not settings.live_enabled and overrides.paper_auto_approve_all`:
      - Call `approve(session, plan.id, size_fraction=Decimal("1"), clock=clock, limits=limits, actor="auto")` inside `try ... except ApprovalError: return False` and return `True`.
      - Because it routes through `approve()`, `risk.check_plan()` (position caps, cash, staleness, halt) still runs on every plan and writes an `audit_log` row with `actor="auto"`.
    - When `settings.mode != "paper"` OR `settings.live_enabled` is `True`: completely ignore `overrides.paper_auto_approve_all` and fall through to existing Level 2 `auto_approve_enabled` logic unchanged.
- **Steps:**
  1. Add `paper_auto_approve_all` to `Settings`, `RuntimeOverrides`, and `api/routes/settings.py` (with the paper-only guard on `PATCH /settings`).
  2. Add the paper-only branch in `plans/approval.py::maybe_auto_approve()`.
  3. Write unit tests in `tests/plans/test_paper_auto_approve.py`.
- **Tests (`tests/plans/test_paper_auto_approve.py`):**
  - In `mode="paper"`, `live_enabled=False`, `paper_auto_approve_all=True`: a large strategic plan exceeding `auto_approve_max_notional_usd` (`$750`) and `auto_approve_max_loss_pct` (`1.5%`) auto-approves as `actor="auto"`.
  - When halted (`35%` drawdown halt active), `maybe_auto_approve()` returns `False` and leaves the plan `pending` even with `paper_auto_approve_all=True`.
  - In `mode="live"` OR `live_enabled=True`: `paper_auto_approve_all=True` is strictly ignored and a large plan stays `pending`.
  - `PATCH /settings` with `paper_auto_approve_all=True` fails with `400` when `mode="live"`.
- **Done when:** `ruff check .`, `ruff format --check .`, `mypy src/trader` (CI), and `pytest tests/plans/test_paper_auto_approve.py tests/plans/` pass; PR documents how to enable via `.env` (`TRADER_PAPER_AUTO_APPROVE_ALL=true`) or `PATCH /settings` in both PowerShell and Unix.
- **Out of scope:** Changing live-mode approval rules, weakening risk limits, or UI layout redesign.

---

### P3.2 Daily Deribit DVOL Collector & `vol_index` Table

- **Goal:** Collect and persist daily closed Deribit DVOL (`BTC-USD`, `ETH-USD`, decimal annualized) in Postgres so the Phase 3 `vrp_condor` shadow sleeve can evaluate `dvol >= 0.45` and its trailing 252-day percentile live without reading backtest CSVs.
- **Depends on:** `P3.1` (or independent on `main`).
- **Execution model:** Gemini Hydrogen.
- **Files:**
  - `src/trader/ledger/models.py`
  - `migrations/versions/<rev>_add_vol_index_table.py`
  - `src/trader/data/sources/deribit_dvol.py`
  - `src/trader/data/collector.py`
  - `tests/data/test_deribit_dvol.py`
- **Interfaces:**
  - `ledger/models.py`: add ORM model `VolIndex` mapped to table `vol_index` with columns:
    - `symbol: Mapped[str]` (`String(16)`, PK) — `"BTC-USD"` or `"ETH-USD"`
    - `time: Mapped[datetime]` (`DateTime(timezone=True)`, PK) — UTC 00:00 candle open time
    - `open: Mapped[Decimal]`, `high: Mapped[Decimal]`, `low: Mapped[Decimal]`, `close: Mapped[Decimal]` (`Numeric(38, 18)`) — decimal annualized vol (e.g., `Decimal("0.55")` for `55%`)
    - `source: Mapped[str]` (`String(32)`, default `"deribit"`)
  - `data/sources/deribit_dvol.py`:
    - `DVOL_API = "https://www.deribit.com/api/v2/public/get_volatility_index_data"`
    - `CURRENCIES = {"BTC": "BTC-USD", "ETH": "ETH-USD"}`
    - `fetch_daily_dvol(currency: str, start: datetime, end: datetime, *, client: httpx.Client | None = None) -> list[dict[str, Any]]`: fetches closed daily bars (`resolution=86400`), excludes still-open UTC day (`ts >= today_utc`), divides raw values by `100` into `Decimal`.
    - `collect_dvol(session: Session, clock: Clock, *, lookback_days: int = 300, client: httpx.Client | None = None) -> int`: upserts missing closed daily bars into `vol_index` (backfills up to `lookback_days` on first run so the 252-day percentile is immediately ready, then fetches only since last stored timestamp).
  - `data/collector.py`: call `collect_dvol(session, clock)` inside the daily collection path wrapped in `try ... except Exception: log.warning(...)` so a Deribit outage never breaks spot candle collection.
- **Steps:**
  1. Add `VolIndex` to `src/trader/ledger/models.py` and generate/write the Alembic migration.
  2. Implement `src/trader/data/sources/deribit_dvol.py` with idempotent upsert.
  3. Hook `collect_dvol()` into `src/trader/data/collector.py`.
  4. Write unit tests in `tests/data/test_deribit_dvol.py`.
- **Tests (`tests/data/test_deribit_dvol.py`):**
  - Mocked Deribit JSON response converts percentage points (`62.5`) to `Decimal("0.625")`, drops the still-open UTC day, and inserts idempotently (re-running does not duplicate rows).
  - Collector survives a Deribit HTTP error without raising.
- **Done when:** `ruff check .`, `ruff format --check .`, `mypy src/trader` (CI), and `pytest tests/data/test_deribit_dvol.py` pass; Alembic upgrade/downgrade is clean.
- **Out of scope:** Options chain scraping or trading logic.

---

### P3.3 `vol_vrp_condor` Options Shadow Sleeve (`IBIT` Defined-Risk Paper Lifecycle)

- **Goal:** Paper/shadow-trade our Research Gate 2 & P2.11 champion (`BTC` `vol_vrp_condor`: 7-DTE 20Δ/10Δ defined-risk iron condors in `mixed` regime with `dvol >= 0.45` and trailing 252d `dvol_pct >= 0.50`, `5%` max-loss sizing, `50%` take-profit, `4%` idle collateral APY) inside `src/trader/shadow/`, persisting full cycle state and daily marks in `ShadowTrade` and `ShadowMark` without placing any live orders.
- **Depends on:** `P3.2`.
- **Execution model:** Gemini Hydrogen.
- **Files:**
  - `src/trader/shadow/vrp_condor.py`
  - `src/trader/shadow/runner.py`
  - `tests/shadow/test_vrp_condor.py`
- **Interfaces:**
  - `src/trader/shadow/vrp_condor.py`:
    - Constants (locked from Research Gate 2 & P2.11 — do NOT change):
      - `NAME = "vrp_condor"`
      - `SYMBOL = "BTC-USD"` (signal & underlying proxy; execution target label `"IBIT"`)
      - `DESCRIPTION = "Defined-risk 7-DTE 20d/10d iron condor shadow sleeve on BTC/IBIT when regime is mixed, DVOL >= 45%, and 252d DVOL percentile >= 50% (5% max loss, 50% TP, 4% T-bill collateral)."`
      - `MIN_DVOL = 0.45`, `MIN_DVOL_PCT = 0.50`, `DVOL_PCT_WINDOW = 252`, `DVOL_MIN_HISTORY = 60`
      - `DTE_DAYS = 7`, `SHORT_DELTA = 0.20`, `WING_DELTA = 0.10`, `MAX_LOSS_PCT = 0.05`, `TAKE_PROFIT_PCT = 0.50`, `EARLY_ASSIGN_DELTA = 0.85`, `COLLATERAL_APY = 0.04`
    - `run(session: Session, clock: Clock) -> ShadowMark | None`:
      - Skips if `book.marked(session, NAME, today.date())` is already True or if today's `BTC-USD` regime / latest `VolIndex` (`BTC-USD`) / fresh `BTC-USD` price is missing.
      - Uses only **US weekdays** (`today.weekday() < 5`) for cycle entries/exits/MTM (on weekends, accrues `COLLATERAL_APY / 365` on cash and writes the unchanged `ShadowMark` with note `"weekend"`).
      - **Open cycle management** (stored in an open `ShadowTrade` row for `sleeve=NAME`, with `details` JSON containing `expiry`, `legs` (`side`, `is_short`, `strike`), `units`, `width`, `credit_per_unit`, `entry_fee`, `entry_equity`, `dvol_entry`, `cash_before_mtm`):
        - Re-marks open legs via `options_pricing.bs_price` + `strike_iv` + `OptionsCostModel(spread_pct=0.06)` (reusing `src/trader/backtest/options_pricing.py` & `costs.py`).
        - Closes on (1) expiry (`today.date() >= expiry`), (2) early assignment (`rem_days <= 2` and short leg `|delta| >= 0.85`), or (3) `50%` take-profit net of exit spread + commissions.
      - **New cycle entry** (when flat and `today.weekday() < 5`):
        - Checks causal T-1 inputs: `regime == "mixed"`, `dvol_close >= 0.45`, and trailing 252-day rank percentile of `dvol_close >= 0.50` (requires at least `DVOL_MIN_HISTORY = 60` rows in `vol_index`).
        - Sizes strictly by defined-risk collateral (`units = min((MAX_LOSS_PCT * nav) / max_loss_per_unit, nav / width)`), records `ShadowTrade` with full leg specs in `details`, and writes daily `ShadowMark` with plain-English `note` (e.g., `"opened 7d condor dvol=58% pct=72%"`, `"holding 4d left mtm=+1.2%"`, `"flat regime=downtrend dvol=41%"`).
  - `src/trader/shadow/runner.py`: import `vrp_condor` and add it to `DAILY = (dip, funding, vrp_condor)`.
- **Steps:**
  1. Implement `src/trader/shadow/vrp_condor.py` reusing `options_pricing.py` and `OptionsCostModel`.
  2. Register `vrp_condor` in `src/trader/shadow/runner.py`.
  3. Write unit tests in `tests/shadow/test_vrp_condor.py`.
- **Tests (`tests/shadow/test_vrp_condor.py`):**
  - Opens a 7-DTE iron condor on a US weekday when `regime == "mixed"`, `dvol >= 0.45`, and `dvol_pct >= 0.50`; stays flat when `regime != "mixed"` or `dvol < 0.45` or `dvol_pct < 0.50`.
  - Closes on 50% take-profit when spot stays flat and IV decays; closes at expiry with bounded loss `>= -MAX_LOSS_PCT` on a `-35%` crash.
  - Idempotent on duplicate same-day `run()` calls; never writes to `plans` or `orders`.
- **Done when:** `ruff check .`, `ruff format --check .`, `mypy src/trader` (CI), and `pytest tests/shadow/test_vrp_condor.py tests/shadow/` pass.
- **Out of scope:** Placing real broker orders or live options execution adapters (Phase 4, after 60+ days of clean shadow tracking).

---

### P3.4 Digest Summary & Optional Read-Only `IBIT` EOD Quote Hook

- **Goal:** Include a concise `vrp_condor` status block in the daily/weekly digest (`ops/digest.py`) so the owner can monitor the shadow options sleeve passively, plus an optional read-only `IBIT` EOD quote lookup when `THETADATA_API_KEY` is present in the environment (falling back cleanly to parametric marks when absent).
- **Depends on:** `P3.3`.
- **Execution model:** Gemini Hydrogen.
- **Files:**
  - `src/trader/ops/digest.py`
  - `src/trader/shadow/vrp_condor.py`
  - `tests/ops/test_digest_vrp.py`
- **Interfaces:**
  - `ops/digest.py`: include `vrp_condor` in the shadow sleeves summary section (showing current equity, open/flat status, latest note, and closed-cycle win/loss count).
  - `shadow/vrp_condor.py`: add optional `quote_provider` hook (default `None` → uses parametric `options_pricing.py` marks; never requires network or third-party packages in tests).
- **Tests (`tests/ops/test_digest_vrp.py`):**
  - Digest renders the `vrp_condor` status line cleanly both when flat and when holding an open condor, and degrades gracefully if `vrp_condor` has zero marks.
- **Done when:** `ruff check .`, `ruff format --check .`, `mypy src/trader` (CI), and `pytest tests/ops/test_digest_vrp.py tests/ops/` pass.
- **Out of scope:** Automated broker order routing (Phase 4).
