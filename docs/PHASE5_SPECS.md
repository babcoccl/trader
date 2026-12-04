# Phase 5: Lean Crypto-Native Research, Zero-Regression Lock & Portfolio Survival — Per-Session Specifications

Written so that **Devin.ai (Lite model)** can execute **one small, atomic spec at a time** without making design choices, touching production code, or burning tokens scanning large files. Read `AGENTS.md`, `docs/SPECS.md` section A, and Section 0 below once, then **only** your assigned spec.

> **Scope of Phase 5 (`P5.0`–`P5.2`):** Strictly **crypto & `IBIT` only** (zero commodity, bond, FX, or equity-brokerage datasets). All work is isolated inside `src/trader/backtest/`, `scripts/`, and `tests/backtest/`. **Never** edit live trading, risk, execution, ledger, strategy, or shadow modules. Every Phase 5 spec is strictly additive and protected by the `P5.0` Golden Baseline Regression Suite (`tests/backtest/test_baseline_regression.py`) locking `regime_composite`, `vol_vrp_condor`, and `vol_vrp_regime_options` to `abs=1e-9`.

---

## 0. Conventions, Zero-Regression Guardrails & Token-Saving Rules for Devin Sessions

Follow every rule in `AGENTS.md` and `docs/SPECS.md` section A, plus these Phase 5 rules:

1. **One spec, one branch, one PR:** Branch `devin/<spec-id>-<slug>` targeting `main` of `babcoccl/trader`. Stop after opening the PR; do not start the next spec.
2. **Hard live/shadow isolation (NEVER violate):**
   - Never edit `src/trader/risk/`, `src/trader/plans/`, `src/trader/execution/`, `src/trader/engine/`, `src/trader/ledger/`, `src/trader/shadow/`, or `src/trader/strategy/`.
   - Never weaken live/paper approval requirements or the live/paper `35%` drawdown halt. (Any CPPI / FFC drawdown control in `P5.2` is a **strictly shrink-only backtest analytic**, never a live risk override.)
   - Never import `research/` from `src/`, never use real API keys, never place real orders, never commit locally generated research CSVs (`macro_events.csv`, `cme_cot_weekly.csv`, `ibit_options_eod.csv`, `futures_basis_daily.csv`, `macro_onchain_daily.csv`).
3. **Zero-regression additive discipline:**
   - Never edit any committed data fixture in `src/trader/backtest/data/` (`btc_eth_daily.csv`, `btc_eth_intraday_1h.csv`, `cfm_alt_intraday_1h.csv`, `factors_daily.csv`, `funding_daily.csv`, `multi_asset_daily.csv`, `vol_index_daily.csv`).
   - Never alter existing `CANDIDATE_PRESETS` default behavior for `regime_composite`, `vol_vrp_condor`, or `vol_vrp_regime_options`. Every new optional parameter MUST default to disabled (`None` / `0` / `"daily"`) so all existing callers stay bit-for-bit identical.
   - Once `P5.0` merges, `tests/backtest/test_baseline_regression.py` MUST pass unchanged on every PR — never loosen tolerances or edit golden numbers to hide drift.
4. **Zero new third-party dependencies:** `pyproject.toml` has `numpy`, `pandas`, `pydantic`, `fastapi` — **NO `scipy`, NO `statsmodels`, NO `arch`**. All math MUST use Python 3.12 stdlib + `numpy` + `pandas` only, passing `mypy --strict`.
5. **Files & Read budget rule:** Create or modify **only** the files listed under **Files** in your assigned spec. Respect each spec's **Read budget** line ranges so you do not dump multi-thousand-line files into context.
6. **Token-efficiency discipline (for `caveman` / `ponytail` / `rtk`):**
   - Keep chat/status updates and PR prose terse (`caveman` style). **Never compress Python code, type annotations, formulas, docstrings, or test assertions.**
   - During development, run **only** your spec's targeted test file (`pytest tests/backtest/test_<name>.py -q --tb=short`) and targeted `ruff`/`mypy`. Run the full CI gate **once** at the end before opening the PR.
   - If `rtk` is installed in the VM, prefix noisy shell checks with `rtk`.
7. **Full CI gate commands (document both forms in any docs/PRs):**
   - Linux / macOS: `ruff check . && ruff format --check . && mypy src/trader && pytest -q --tb=short`
   - Windows PowerShell: `ruff check .; ruff format --check .; mypy src/trader; pytest -q --tb=short`

---

## 1. Reusable One-Swap Devin Lite Session Prompt

Copy the block below into **Devin.ai (Lite model)** and replace **`P5.0`** in **one place** (`SPEC_ID`):

```text
SPEC_ID = P5.0

Implement ONLY spec `SPEC_ID` from `docs/PHASE5_SPECS.md` on branch `devin/<spec-id>-<slug>` (exact slug in `docs/PHASE5_SPECS.md` section 2) and open one PR to `main`.

Token-efficiency, zero-regression & model rules:
- Use terse `caveman` style for chat narration and PR summary ONLY. Never compress Python code, type hints, formulas, docstrings, or tests.
- Read ONLY `AGENTS.md`, `docs/PHASE5_SPECS.md` section 0, and your assigned `SPEC_ID` section — do NOT read other specs or unrelated modules.
- Obey the spec's "Read budget" line ranges (do not dump full 2,200-line files).
- Touch ONLY the files listed under "Files" in your spec. Never edit live/shadow/strategy modules or committed data CSVs.
- Zero new pip dependencies (Python 3.12 stdlib + `numpy` + `pandas` only; `mypy --strict` clean).
- Zero regressions: never alter existing champion defaults or loosen `tests/backtest/test_baseline_regression.py`.
- Iterate with targeted checks (`pytest <spec_test> -q --tb=short`), then run the full gate ONCE before opening the PR:
  - Linux/macOS: `ruff check . && ruff format --check . && mypy src/trader && pytest -q --tb=short`
  - PowerShell:  `ruff check .; ruff format --check .; mypy src/trader; pytest -q --tb=short`
- PR summary must include: what was built, how each "Done when" line was checked, and what is not done.
- If anything contradicts the codebase or is ambiguous, stop and ask instead of guessing.
```

---

## 2. Execution Sequence

```text
[Prerequisite — already implemented on origin/devin/p4.2b-vrp-regime-shadow-sleeve]
  Merge P4.2b -> main (starts 8-week live shadow clock for vrp_regime_options)
  │
  ▼
P5.0 (Golden Baseline Regression Lock + FOMC/CPI/NFP Macro-Event Veto Ablation on IBIT VRP)
  │
  ├──► P5.1 (Crypto-Only Non-OHLC Gate 0: CFTC CME BTC/ETH TFF COT + Turn-of-Month Calendar)
  │      └──► [Conditional ONLY if P5.1 clears BH-FDR oos_q <= 0.10] Follow-up strategy spec P5.1b
  │
  └──► P5.2 (Portfolio Risk & Survival Upgrades: Chan CPPI, Durenard FFC, Cole 3-Pt Audit, Kýček Rebalance)
  │
  ▼
Phase 6 (`P4.7` in docs/PHASE4_SPECS.md §4 — Local LLM Crypto News-Event Shadow Logger on 2x RTX 5060 Ti box)
```

| Spec | Branch Slug | Target Model | ~Scope | Depends On | Status |
|---|---|---|---|---|---|
| `P5.0` | `devin/p5.0-baseline-lock-and-macro-veto` | Devin Lite | ~170 LOC + tests | `main` | Merged (#121 — macro veto KILLED) |
| `P5.1` | `devin/p5.1-crypto-cot-and-tom-factors` | Devin Lite | ~185 LOC + tests | `P5.0` | Merged (#122 — 0/6 FDR, KILLED) |
| `P5.2` | `devin/p5.2-portfolio-cppi-ffc-audit` | Devin Lite | ~185 LOC + tests | `P5.0` | Merged (#123 — monthly rebal + audit) |

*(After `P5.0` merges, `P5.1` and `P5.2` touch disjoint modules — except minor CLI flags in `__main__.py` — and can run sequentially `P5.0 → P5.1 → P5.2` or with a trivial rebase on `__main__.py`.)*

---

## 3. Specifications

---

### P5.0 Golden Baseline Regression Suite & `IBIT` VRP Macro-Event Veto Ablation

- **Goal:**
  1. Lock all three deployed/shadow champions (`regime_composite` with `downtrend_mode="cash"`, `vol_vrp_condor`, and `vol_vrp_regime_options`) behind a permanent offline Golden Baseline Regression test (`tests/backtest/test_baseline_regression.py`, `abs=1e-9`) so no future PR can ever introduce silent drift.
  2. Populate the `P4.1` `macro_events.csv` hook via a deterministic, zero-network calendar generator (`scripts/generate_macro_events.py`, covering verified 2021–2026 Federal Reserve FOMC rate decisions, BLS CPI releases, and US NFP first-Friday releases) and wire an **opt-in** macro-event entry veto (`macro_veto_pre_days: int | None = None`, default **disabled**) into `vol_vrp_condor` and `vol_vrp_regime_options` so we can run a clean 2-trial ablation (`pre_days=0` vs `pre_days=1` vs baseline `None`) on `IBIT` VRP options.
- **Depends on:** `main`.
- **Execution model:** Devin Lite.
- **Branch:** `devin/p5.0-baseline-lock-and-macro-veto`.
- **Read budget (strict — do NOT read lines 1–700 or 861–2245 of `service.py`):**
  - `src/trader/backtest/surface_factors.py`: lines 160–184 (`macro_event_flag`).
  - `src/trader/backtest/sleeves.py`: lines 736–801 (`vol_vrp_condor` & `vol_vrp_regime_options` in `CANDIDATE_PRESETS`).
  - `src/trader/backtest/service.py`: lines 707–860 (`_execute_options_candidate`).
  - `src/trader/backtest/__main__.py`: lines 260–280 and 408–475 (single-strategy CLI).
- **Files:**
  - `scripts/generate_macro_events.py` *(new)*
  - `src/trader/backtest/surface_factors.py`
  - `src/trader/backtest/sleeves.py`
  - `src/trader/backtest/service.py`
  - `src/trader/backtest/__main__.py`
  - `tests/backtest/test_baseline_regression.py` *(new)*
  - `tests/backtest/test_macro_event_veto.py` *(new)*
- **Interfaces & Exact Steps:**
  1. **`src/trader/backtest/surface_factors.py`:** Add pure helper:
     ```python
     def apply_macro_entry_veto(
         signal: pd.Series,
         events: pd.DataFrame,
         *,
         pre_days: int = 0,
         post_days: int = 0,
     ) -> pd.Series:
         """Mask out unshifted daily option entry signals whose next-day opening
         falls inside ``[event - pre_days, event + post_days]``.

         ``options_engine.run_defined_risk_options`` shifts ``entry_signal`` by
         +1 calendar day (so decision day ``D - 1`` opens on US session ``D``).
         Because scheduled FOMC/CPI/NFP calendars are published months in
         advance, mapping blocked entry days ``D`` back onto decision day
         ``D - 1`` via ``shift(-1, fill_value=False)`` is strictly causal.
         """
     ```
     Implementation:
     - Validate `pre_days >= 0` and `post_days >= 0` (raise `ValueError` otherwise).
     - `entry_blocked = macro_event_flag(pd.DatetimeIndex(signal.index), events, pre_days=pre_days, post_days=post_days) > 0.5`
     - `decision_blocked = entry_blocked.shift(-1, fill_value=False).astype(bool)`
     - Return `(signal.fillna(False).astype(bool) & (~decision_blocked)).astype(bool)`.
  2. **`src/trader/backtest/sleeves.py`:** In `CANDIDATE_PRESETS["vol_vrp_condor"]` and `CANDIDATE_PRESETS["vol_vrp_regime_options"]`:
     - Add to `"defaults"`: `"macro_veto_pre_days": None`, `"macro_veto_post_days": 0`.
     - Add to `"bounds"`: `"macro_veto_pre_days": [0, 2]`, `"macro_veto_post_days": [0, 2]`.
     - Leave every existing default value **completely unchanged**.
  3. **`src/trader/backtest/service.py` (`_execute_options_candidate`, ~L756–L785):**
     - After computing `signal`, check `veto_pre = p.get("macro_veto_pre_days")`.
     - **ONLY when `veto_pre is not None`** (so default `None` never reads `macro_events.csv` and stays bit-for-bit identical!):
       - Load `macro_events = load_macro_events(MACRO_EVENTS_CSV)`.
       - If `macro_events is None`: return `_missing_data_result(params, "macro_events data is missing")`.
       - `signal = apply_macro_entry_veto(signal, macro_events, pre_days=int(veto_pre), post_days=int(p.get("macro_veto_post_days", 0)))`.
     - Because `signal` feeds `meta`, `stress`, and `meta.entry_mask` (used by `options_gate_placebo`), all downstream metrics and `p_gate` update consistently.
  4. **`src/trader/backtest/__main__.py` (~L268–L275):**
     - In the non-factor-board branch, also wire `if args.macro_events_csv: service.MACRO_EVENTS_CSV = Path(args.macro_events_csv)` right alongside `--funding-csv`, `--intraday-csv`, `--factors-csv` so CLI strategy runs accept `--macro-events-csv`.
  5. **`scripts/generate_macro_events.py` (new, 100% offline-deterministic, zero network calls):**
     - CLI: `python scripts/generate_macro_events.py [--out <path>]` (default `src/trader/backtest/data/macro_events.csv`; **do NOT commit the generated CSV to git**).
     - Pure function `build_macro_events() -> list[tuple[str, str]]` returning sorted `(YYYY-MM-DD, event_type)` rows deduplicated per `(date, event_type)` for 2021–2026:
       - **`FOMC` (48 scheduled rate-decision dates, verified from `federalreserve.gov/monetarypolicy/fomccalendars.htm`):**
         - 2021: `2021-01-27, 2021-03-17, 2021-04-28, 2021-06-16, 2021-07-28, 2021-09-22, 2021-11-03, 2021-12-15`
         - 2022: `2022-01-26, 2022-03-16, 2022-05-04, 2022-06-15, 2022-07-27, 2022-09-21, 2022-11-02, 2022-12-14`
         - 2023: `2023-02-01, 2023-03-22, 2023-05-03, 2023-06-14, 2023-07-26, 2023-09-20, 2023-11-01, 2023-12-13`
         - 2024: `2024-01-31, 2024-03-20, 2024-05-01, 2024-06-12, 2024-07-31, 2024-09-18, 2024-11-07, 2024-12-18`
         - 2025: `2025-01-29, 2025-03-19, 2025-05-07, 2025-06-18, 2025-07-30, 2025-09-17, 2025-10-29, 2025-12-10`
         - 2026: `2026-01-28, 2026-03-18, 2026-04-29, 2026-06-17, 2026-07-29, 2026-09-16, 2026-10-28, 2026-12-09`
       - **`CPI` (71 verified BLS release dates 2021–2026; October 2025 standalone CPI was not collected during the federal appropriations lapse, with Sept 2025 CPI released `2025-10-24` and Nov 2025 CPI released `2025-12-18`):**
         - 2021: `2021-01-13, 2021-02-10, 2021-03-10, 2021-04-13, 2021-05-12, 2021-06-10, 2021-07-13, 2021-08-11, 2021-09-14, 2021-10-13, 2021-11-10, 2021-12-10`
         - 2022: `2022-01-12, 2022-02-10, 2022-03-10, 2022-04-12, 2022-05-11, 2022-06-10, 2022-07-13, 2022-08-10, 2022-09-13, 2022-10-13, 2022-11-10, 2022-12-13`
         - 2023: `2023-01-12, 2023-02-14, 2023-03-14, 2023-04-12, 2023-05-10, 2023-06-13, 2023-07-12, 2023-08-10, 2023-09-13, 2023-10-12, 2023-11-14, 2023-12-12`
         - 2024: `2024-01-11, 2024-02-13, 2024-03-12, 2024-04-10, 2024-05-15, 2024-06-12, 2024-07-11, 2024-08-14, 2024-09-11, 2024-10-10, 2024-11-13, 2024-12-11`
         - 2025: `2025-01-15, 2025-02-12, 2025-03-12, 2025-04-10, 2025-05-13, 2025-06-11, 2025-07-15, 2025-08-12, 2025-09-11, 2025-10-24, 2025-12-18`
         - 2026: `2026-01-13, 2026-02-13, 2026-03-11, 2026-04-10, 2026-05-12, 2026-06-10, 2026-07-14, 2026-08-12, 2026-09-11, 2026-10-14, 2026-11-10, 2026-12-10`
       - **`NFP` (71 verified BLS Employment Situation release dates 2021–2026 — explicit table rather than a first-Friday heuristic, capturing statutory second-Friday releases, Independence Day shifts, and the late-2025/early-2026 shutdown reschedules where Oct 2025 payrolls merged into the Dec 16, 2025 report):**
         - 2021: `2021-01-08, 2021-02-05, 2021-03-05, 2021-04-02, 2021-05-07, 2021-06-04, 2021-07-02, 2021-08-06, 2021-09-03, 2021-10-08, 2021-11-05, 2021-12-03`
         - 2022: `2022-01-07, 2022-02-04, 2022-03-04, 2022-04-01, 2022-05-06, 2022-06-03, 2022-07-08, 2022-08-05, 2022-09-02, 2022-10-07, 2022-11-04, 2022-12-02`
         - 2023: `2023-01-06, 2023-02-03, 2023-03-10, 2023-04-07, 2023-05-05, 2023-06-02, 2023-07-07, 2023-08-04, 2023-09-01, 2023-10-06, 2023-11-03, 2023-12-08`
         - 2024: `2024-01-05, 2024-02-02, 2024-03-08, 2024-04-05, 2024-05-03, 2024-06-07, 2024-07-05, 2024-08-02, 2024-09-06, 2024-10-04, 2024-11-01, 2024-12-06`
         - 2025: `2025-01-10, 2025-02-07, 2025-03-07, 2025-04-04, 2025-05-02, 2025-06-06, 2025-07-03, 2025-08-01, 2025-09-05, 2025-11-20, 2025-12-16`
         - 2026: `2026-01-09, 2026-02-11, 2026-03-06, 2026-04-03, 2026-05-08, 2026-06-05, 2026-07-02, 2026-08-07, 2026-09-04, 2026-10-02, 2026-11-06, 2026-12-04`
     - Write CSV header `date,event_type` and print `wrote <path> (<N> events)`.
  6. **`tests/backtest/test_baseline_regression.py` (new — permanent Golden Baseline Regression Guard):**
     - Execute all 3 champions over `start_date="2018-04-01"`, `end_date="2026-11-19"`, `include_series=False` (default `n_trials=60`) using bundled git-tracked fixtures only (must NOT depend on local uncommitted CSVs!), and assert exact match (`abs=1e-9` for floats, `==` for `trades`):
       1. `regime_composite` (`asset_universe=["BTC-USD", "ETH-USD"]`, `params={"downtrend_mode": "cash"}`, split `"oos_2022_plus"`):
          - `cagr == pytest.approx(0.21211622848874256, abs=1e-9)`
          - `sharpe == pytest.approx(1.0893341018217495, abs=1e-9)`
          - `max_dd == pytest.approx(-0.22187220766128835, abs=1e-9)`
          - `sortino == pytest.approx(1.7552244184196635, abs=1e-9)`
          - `trades == 257`
          - `placebo_p == pytest.approx(0.029850746268656716, abs=1e-9)`
       2. `vol_vrp_condor` (`asset_universe=["BTC-USD"]`, `params={}`, split `"oos_2024_plus"`):
          - `cagr == pytest.approx(0.013738316028015785, abs=1e-9)`
          - `sharpe == pytest.approx(0.84856727687182, abs=1e-9)`
          - `max_dd == pytest.approx(-0.019620712460451273, abs=1e-9)`
          - `sortino == pytest.approx(1.3011602266155882, abs=1e-9)`
          - `trades == 40`
          - `placebo_p == pytest.approx(0.08383233532934131, abs=1e-9)`
       3. `vol_vrp_regime_options` (`asset_universe=["BTC-USD"]`, `params={}`, split `"oos_2024_plus"`):
          - `cagr == pytest.approx(0.06082045014703086, abs=1e-9)`
          - `sharpe == pytest.approx(1.0529599973500408, abs=1e-9)`
          - `max_dd == pytest.approx(-0.05718692589115859, abs=1e-9)`
          - `sortino == pytest.approx(1.4753321040608014, abs=1e-9)`
          - `trades == 109`
          - `placebo_p == pytest.approx(0.005988023952095809, abs=1e-9)`
  7. **`tests/backtest/test_macro_event_veto.py` (new):**
     - `apply_macro_entry_veto`: an all-`True` daily signal over `2024-06-08..2024-06-15` with FOMC on Wednesday `2024-06-12` and `pre_days=1, post_days=0` clears decision days `2024-06-10` and `2024-06-11`, so after `options_engine.run_defined_risk_options` shifts by `+1`, `entry_mask` is `False` on Tuesday `2024-06-11` and Wednesday `2024-06-12` (and `True` on unblocked weekdays); Monday event `2024-06-10` with `pre_days=0` clears Sunday `2024-06-09` so Monday opening is blocked; negative `pre_days` raises `ValueError`.
     - Missing CSV guard: calling `execute_backtest` on `vol_vrp_regime_options` with `params={"macro_veto_pre_days": 0}` when `service.MACRO_EVENTS_CSV` points to a nonexistent `tmp_path` returns `data_status == "missing"`.
     - Default zero-regression check: with `params={}` (`macro_veto_pre_days=None`), `execute_backtest` never calls `load_macro_events` (verified via monkeypatch that raises if invoked).
     - `generate_macro_events.py`: writing to `tmp_path / "macro_events.csv"` produces valid CSV with columns `["date", "event_type"]`, `48` `FOMC` rows, `71` `CPI` rows, `71` `NFP` rows (`190` total), sorted ascending, zero Saturday/Sunday dates, and asserts verified edge-case dates (`("2021-10-08", "NFP")`, `("2025-08-12", "CPI")`, `("2025-09-11", "CPI")`, `("2025-11-20", "NFP")`, `("2025-12-16", "NFP")`) are present while heuristic/wrong dates (`("2021-10-01", "NFP")`, `("2025-08-13", "CPI")`, `("2025-09-10", "CPI")`) are absent.
- **Done when:** All new and existing tests pass offline without committing `macro_events.csv`; CI gate green (both Unix & PowerShell).
- **Out of scope:** Changing `vol_vrp_regime_options` defaults to enable the veto (ablation runs post-merge first; keep only if OOS Calmar, CVaR-99, and `G6_PLACEBO` improve without hurting `G5_CADENCE`) or touching `src/trader/shadow/`.

---

### P5.1 Crypto-Only Non-OHLC Gate 0 Factor Board: CFTC CME BTC/ETH COT & Turn-of-Month Calendar

- **Goal:** Build a zero-API-key, US-legal **CFTC Traders in Financial Futures (TFF)** weekly fetcher (`scripts/fetch_backtest_data.py --cot`) for **CME Bitcoin (`133741`, 2018–2026)** and **CME Ether (`146021`, 2021–2026)**, implement **6 strictly crypto-native, non-OHLC factors** (*Kaufman* Ch. 14 156-week COT Commercial/Institutional & Small-Trader indices + *Kaufman* Ch. 10 Turn-of-Month calendar windows), and add optional `--factors` BH-FDR scoping to `factors.run_board` so Phase 5 Gate 0 scores cleanly without diluting `oos_q` against dead Phase 4 factors.
- **Depends on:** `P5.0`.
- **Execution model:** Devin Lite.
- **Branch:** `devin/p5.1-crypto-cot-and-tom-factors`.
- **Read budget (strict — do NOT read full `service.py` or `factors.py`):**
  - `scripts/fetch_backtest_data.py`: lines 82–140 (`main`) and 780–827 (writer style).
  - `src/trader/backtest/service.py`: lines 288–410 (`DATA_DIR`, loaders, `data_availability`).
  - `src/trader/backtest/factors.py`: lines 335–400 (`FACTOR_SPECS` tail), 436–465 & 545–595 (`compute_asset_factors`), and 701–795 (`run_board`).
  - `src/trader/backtest/__main__.py`: lines 63–80 and 193–260 (`--factor-board` CLI).
- **Files:**
  - `src/trader/backtest/cot_calendar_factors.py` *(new — pure math for CFTC COT indices and Turn-of-Month calendar flags)*
  - `scripts/fetch_backtest_data.py`
  - `src/trader/backtest/service.py`
  - `src/trader/backtest/factors.py`
  - `src/trader/backtest/__main__.py`
  - `tests/backtest/test_cot_calendar_factors.py` *(new)*
- **Interfaces & Data Schema:**
  1. **Live-Verified Zero-API-Key CFTC TFF Endpoint (`scripts/fetch_backtest_data.py --cot`):**
     - Base URL: `https://publicreporting.cftc.gov/resource/gpe5-46if.json`
     - Contract codes (live-verified):
       - `BTC`: `cftc_contract_market_code='133741'` (`BITCOIN - CHICAGO MERCANTILE EXCHANGE`, 451+ weeks from `2018-04-10`)
       - `ETH`: `cftc_contract_market_code='146021'` (`ETHER CASH SETTLED - CHICAGO MERCANTILE EXCHANGE`, 295+ weeks from `2021-04-06`)
     - Query params: `$where=cftc_contract_market_code='{code}'`, `$order=report_date_as_yyyy_mm_dd ASC`, `$limit=5000`.
     - Verified JSON columns per row:
       - `report_date_as_yyyy_mm_dd` (ISO string, take `[:10]` → Tuesday as-of date)
       - `open_interest_all`
       - `asset_mgr_positions_long`, `asset_mgr_positions_short`
       - `lev_money_positions_long`, `lev_money_positions_short`
       - `dealer_positions_long_all`, `dealer_positions_short_all`
       - `nonrept_positions_long_all`, `nonrept_positions_short_all`
     - **Point-in-Time Release Hygiene (CRITICAL — zero lookahead!):** CFTC TFF positions are measured on Tuesday (`report_date`) and published **Friday at 15:30 ET (20:30 UTC)**. Compute `release_date = (date.fromisoformat(report_date) + timedelta(days=3)).isoformat()`.
     - Local CSV output (`src/trader/backtest/data/cme_cot_weekly.csv`, NOT committed to git and NOT required on CI):
       `report_date,release_date,BTC_oi,BTC_asset_mgr_net,BTC_lev_money_net,BTC_dealer_net,BTC_nonrept_net,ETH_oi,ETH_asset_mgr_net,ETH_lev_money_net,ETH_dealer_net,ETH_nonrept_net`
       where each `*_net = float(long) - float(short)` (missing/blank cells written as `""`).
     - Add pure helper `parse_cftc_tff_rows(rows: list[dict[str, Any]]) -> dict[str, dict[str, float]]` (keyed by `report_date[:10]`) plus `fetch_cme_cot(code: str)` and `write_cme_cot()` wired to `--cot` in `main()`.
  2. **`src/trader/backtest/cot_calendar_factors.py` (new, pure NumPy/pandas):**
     ```python
     def cot_rolling_index(
         weekly_net: pd.Series, lookback_weeks: int = 156, min_periods: int = 26
     ) -> pd.Series: ...
     def cot_align_daily(
         weekly_values: pd.Series,
         release_dates: pd.DatetimeIndex,
         target_index: pd.DatetimeIndex,
         limit: int = 10,
     ) -> pd.Series: ...
     def tom_window_flag(
         dates: pd.DatetimeIndex,
         *,
         pre_month_end_days: int = 2,
         post_month_start_days: int = 4,
     ) -> pd.Series: ...
     def tom_window_series(
         close: pd.Series,
         *,
         pre_month_end_days: int = 2,
         post_month_start_days: int = 4,
     ) -> pd.Series:
         """Adapter for ``factors.py``'s ``calendar`` branch: ignores price values
         and returns ``tom_window_flag(pd.DatetimeIndex(close.index), ...)``."""
     ```
     - **Exact Formulas:**
       - `cot_rolling_index(weekly_net, lookback_weeks=156, min_periods=26)` (*Kaufman* Ch. 14):
         - `lo = weekly_net.rolling(lookback_weeks, min_periods=min_periods).min()`
         - `hi = weekly_net.rolling(lookback_weeks, min_periods=min_periods).max()`
         - `span = (hi - lo).replace(0.0, np.nan)`
         - Return `100.0 * (weekly_net - lo) / span` (bounded in `[0.0, 100.0]`).
       - `cot_align_daily(weekly_values, release_dates, target_index, limit=10)`:
         - Re-index `weekly_values` onto `pd.DatetimeIndex(release_dates).normalize()`, deduplicate keeping last, sort ascending, then `reindex(target_index).ffill(limit=limit)`. (Bridges 7-day weekly cadence + holiday delays without carrying stale multi-week values; the Factor Board runner applies `.shift(1)` so Friday 20:30 UTC release is first tradable on **Saturday `report_date + 4 days`**!)
       - `tom_window_flag(dates, pre_month_end_days=2, post_month_start_days=4)` (*Kaufman* Ch. 10, `causal=True` pure calendar date):
         - For each date `d` in `dates`: let `days_in_month = d.days_in_month`.
         - Return `1.0` if `(d.day > days_in_month - pre_month_end_days) or (d.day <= post_month_start_days)` else `0.0`.
         - Examples:
           - Classic (`pre=2, post=4`): last 2 calendar days of month + days 1..4 of new month.
           - Modernized (`pre=4, post=1`): last 4 calendar days of month + day 1 of new month.
  3. **`src/trader/backtest/service.py`:**
     - Add `CME_COT_CSV = DATA_DIR / "cme_cot_weekly.csv"` and `load_cme_cot(path: Path = CME_COT_CSV) -> pd.DataFrame | None` (reads `parse_dates=["report_date", "release_date"]`; returns `None` if absent).
     - Add `("cme_cot", CME_COT_CSV)` to `data_availability()`.
  4. **`src/trader/backtest/factors.py`:**
     - Add 6 entries to `FACTOR_SPECS`:
       - `"cme_cot_asset_mgr_idx"`: `category="cme_cot"`, `cot_cols=("{A}_asset_mgr_net",)`, `params={"lookback_weeks": 156}`, `bounds={"lookback_weeks": [26, 260]}` (non-causal → runner shifts by 1 after Friday `release_date` alignment).
       - `"cme_cot_lev_money_idx"`: `category="cme_cot"`, `cot_cols=("{A}_lev_money_net",)`, `params={"lookback_weeks": 156}`, `bounds={"lookback_weeks": [26, 260]}`.
       - `"cme_cot_nonrept_idx"`: `category="cme_cot"`, `cot_cols=("{A}_nonrept_net",)`, `params={"lookback_weeks": 156}`, `bounds={"lookback_weeks": [26, 260]}`.
       - `"cme_cot_smart_minus_small"`: `category="cme_cot"`, `cot_cols=("{A}_asset_mgr_net", "{A}_nonrept_net")`, `params={"lookback_weeks": 156}`, `bounds={"lookback_weeks": [26, 260]}` → `cot_rolling_index(asset_mgr_net) - cot_rolling_index(nonrept_net)` aligned via `cot_align_daily` (continuous Kaufman smart-vs-small positioning spread in `[-100, +100]`).
       - `"tom_window_classic"`: `category="calendar"`, `causal=True`, `params={"pre_month_end_days": 2, "post_month_start_days": 4}`, `bounds={"pre_month_end_days": [1, 7], "post_month_start_days": [1, 7]}`, `fn=tom_window_series`.
       - `"tom_window_modern"`: `category="calendar"`, `causal=True`, `params={"pre_month_end_days": 4, "post_month_start_days": 1}`, `bounds={"pre_month_end_days": [1, 7], "post_month_start_days": [1, 7]}`, `fn=tom_window_series`.
     - In `compute_asset_factors` and `run_board`: check missingness for `cat == "cme_cot"` by verifying `cme_cot is not None` and every formatted column in `spec["cot_cols"]` (`c.format(A=asset)`) is present in `cme_cot.columns` (same clean pattern as `macro_cols` in `P4.5`).
     - Add optional parameter `factor_names: tuple[str, ...] | None = None` to `run_board` (default `None` = all factors, 100% backward compatible):
       - When `factor_names is not None`: validate every requested name exists in `FACTOR_SPECS` (raise `ValueError(f"unknown factor {name!r}")`), iterate only over requested names in `run_board`, and compute BH-FDR `oos_q` strictly across the resulting rows!
  5. **`src/trader/backtest/__main__.py`:**
     - Add `--cme-cot-csv` (wired to `service.CME_COT_CSV` in `--factor-board`) and `--factors` (optional comma-separated list of factor names passed as `factor_names=...` to `factors.run_board`).
- **Tests (`tests/backtest/test_cot_calendar_factors.py`):**
  1. `cot_rolling_index`: monotone increasing weekly series `[0, 10, ..., 300]` gives `100.0` once warmed up (`>= 26` weeks); midpoint value gives `50.0`; constant series returns `NaN` (no division-by-zero).
  2. Strict point-in-time causality test: a weekly COT observation with Tuesday `report_date = 2024-06-04` and Friday `release_date = 2024-06-07` MUST be `NaN` (or carry prior week's value) on `2024-06-04`, `2024-06-05`, `2024-06-06`, AND `2024-06-07` inside `compute_asset_factors`, and FIRST appear on Saturday `2024-06-08` (after runner `.shift(1)`).
  3. `tom_window_flag`: over `2024-01-25..2024-02-06`, classic `(2, 4)` flags exactly Jan `30, 31` and Feb `1, 2, 3, 4`; modern `(4, 1)` flags Jan `28, 29, 30, 31` and Feb `1`.
  4. Mocked HTTP test for `fetch_cme_cot` / `parse_cftc_tff_rows` verifying `133741`/`146021` JSON parsing, `net = long - short`, and `release_date = report_date + 3 days` with zero network calls.
  5. `factors.run_board` integration:
     - With missing `cme_cot_weekly.csv` (monkeypatched to `tmp_path`), all 4 `cme_cot_*` factors emit `data_status == "missing"` without crashing, while `tom_window_classic` / `tom_window_modern` emit `data_status == "ok"`.
     - With a synthetic 200-week `cme_cot_weekly.csv` in `tmp_path`, `run_board(factor_names=("cme_cot_asset_mgr_idx", "tom_window_classic"), horizons=(10,))` returns **only** those 2 factors, computes BH-FDR `oos_q` solely across them, and raises `ValueError` on an unknown factor name.
     - Existing `tests/backtest/test_baseline_regression.py` stays 100% green unchanged.
- **Done when:** All tests pass offline; CI gate green (both Unix & PowerShell).
- **Out of scope:** Calling live network APIs in `pytest`, adding non-crypto contracts (gold/oil/bonds), or writing a `P5.1b` strategy before inspecting live Gate 0 BH-FDR (`oos_q <= 0.10`) results.

---

### P5.2 Portfolio Risk & Survival Upgrades (`portfolio.py`): CPPI Cushion, Durenard FFC, Cole 3-Point Audit & Kýček Rebalancing

- **Goal:** Upgrade `src/trader/backtest/portfolio.py` with four pure-NumPy, zero-dependency portfolio risk & live-survival diagnostics directly applicable to our crypto core + `IBIT` options portfolio (`regime_composite` + `vol_vrp_regime_options`):
  1. **Chan CPPI Drawdown Cushion** (`cppi_drawdown_overlay` — strictly shrink-only `0 <= exposure <= 1`, protecting against deep tail drawdowns without weakening the 35% live halt),
  2. **Durenard Fitness Feedback Control** (`fitness_feedback_control` — parallel shadow-simulator hysteresis switch `phi_off < phi_on`, optionally layered with Davey's `quit_dd`),
  3. **Cole 3-Point Correlation Audit** (`cole_correlation_audit` — active-day overlap `> 40%`, directional alignment `> 60%`, daily P&L correlation `> 0.30` / `> 0.60`),
  4. **Kýček Periodic Target-Weight Rebalancing** (`rebalanced_portfolio_returns` — `"daily"` vs `"weekly"` vs `"monthly"` vs `"none"` drift comparison),
  wired cleanly and backward-compatibly into `evaluate_portfolio` and `--portfolio-sleeves`.
- **Depends on:** `P5.0`.
- **Execution model:** Devin Lite.
- **Branch:** `devin/p5.2-portfolio-cppi-ffc-audit`.
- **Read budget:**
  - `src/trader/backtest/portfolio.py`: full file (239 lines).
  - `src/trader/backtest/__main__.py`: lines 106–116 and 281–387 (`--portfolio-sleeves` CLI).
- **Files:**
  - `src/trader/backtest/portfolio.py`
  - `src/trader/backtest/__main__.py`
  - `tests/backtest/test_portfolio_upgrades.py` *(new)*
- **Interfaces (`src/trader/backtest/portfolio.py`):**
  ```python
  RebalanceFreq = Literal["daily", "weekly", "monthly", "none"]


  def cppi_drawdown_overlay(
      daily_returns: pd.Series,
      *,
      max_dd_floor: float = 0.25,
      multiplier: float = 1.0,
      span_start: pd.Timestamp | None = None,
  ) -> dict[str, Any]:
      """Shrink-only Chan CPPI drawdown cushion (exposure clamped to [0.0, 1.0])."""


  def fitness_feedback_control(
      daily_returns: pd.Series,
      *,
      window: int = 60,
      phi_off: float = -0.5,
      phi_on: float = 0.25,
      quit_dd: float | None = None,
      span_start: pd.Timestamp | None = None,
  ) -> dict[str, Any]:
      """Durenard Fitness Feedback Control (FFC) shadow-simulator hysteresis."""


  def cole_correlation_audit(
      returns_df: pd.DataFrame,
      *,
      active_eps: float = 1e-9,
  ) -> list[dict[str, Any]]:
      """Cole 3-point correlation audit per distinct sleeve pair."""


  def rebalanced_portfolio_returns(
      returns_df: pd.DataFrame,
      weights: dict[str, float],
      *,
      rebalance_freq: RebalanceFreq = "daily",
  ) -> pd.Series:
      """Blended daily portfolio returns under daily, weekly, monthly, or no rebalancing."""
  ```
- **Exact Formulas & Steps:**
  1. `cppi_drawdown_overlay`:
     - Validate `0.0 < max_dd_floor < 1.0` and `multiplier > 0.0` (raise `ValueError` otherwise).
     - Iterate over `daily_returns` (`r_t`, replacing non-finite with `0.0`), starting `equity = 1.0`, `peak = 1.0`:
       - `floor_t = peak * (1.0 - max_dd_floor)`
       - `cushion_frac = max(0.0, (equity - floor_t) / (peak * max_dd_floor))`
       - `exposure_t = min(1.0, max(0.0, multiplier * cushion_frac))` (strictly shrink-only!)
       - `r_cppi_t = exposure_t * r_t`
       - `equity = max(1e-9, equity * (1.0 + r_cppi_t))`
       - `peak = max(peak, equity)`
     - Return `{"returns": r_cppi_series, "exposure": exp_series, "max_dd_floor": float(max_dd_floor), "avg_exposure": float(exp_series.mean()) if len(exp_series) else 0.0, "min_exposure": float(exp_series.min()) if len(exp_series) else 0.0, "floor_breached": bool(metrics["max_dd"] < -max_dd_floor - 1e-9), "metrics": metrics}` where `metrics = _series_metrics(r_cppi_series, span_start=span_start)`.
  2. `fitness_feedback_control`:
     - Validate `window >= 5` and `phi_on > phi_off` (raise `ValueError` otherwise — enforces hysteresis deadband).
     - Shadow simulator computes rolling annualized Sharpe of raw `daily_returns` using `periods_per_year = _infer_periods_per_year(len(r), elapsed_days)` (matching `_series_metrics` so weekday-only options curves are not over-annualized):
       - `roll_mean = r.rolling(window, min_periods=window).mean()`
       - `roll_std = r.rolling(window, min_periods=window).std(ddof=1).replace(0.0, np.nan)`
       - `fitness_lag = (roll_mean / roll_std * math.sqrt(periods_per_year)).shift(1)` (strict 1-day causality!).
     - Walk chronologically (`active = True`, `live_eq = 1.0`, `live_peak = 1.0`, `switches = 0`):
       - Before bar `t`, compute lagged drawdown `live_dd = (live_eq / live_peak) - 1.0` and read `fit = fitness_lag.iloc[t]`.
       - If `active`: turn `active = False` and increment `switches` if `(math.isfinite(fit) and fit < phi_off)` OR `(quit_dd is not None and live_dd <= quit_dd)`.
       - Else (`not active`): turn `active = True` and increment `switches` if `math.isfinite(fit) and fit > phi_on` (and reset `live_peak = live_eq` upon re-entry so the old drawdown does not immediately re-trip `quit_dd` on the same day).
       - Realized return `r_ffc_t = r_t if active else 0.0`; update `live_eq = max(1e-9, live_eq * (1.0 + r_ffc_t))`; `live_peak = max(live_peak, live_eq)`.
     - Return `{"returns": r_ffc_series, "active_mask": mask_series, "switches": int(switches), "pct_active": float(mask_series.mean()) if len(mask_series) else 0.0, "metrics": _series_metrics(r_ffc_series, span_start=span_start)}`.
  3. `cole_correlation_audit`:
     - For every distinct column pair `(a, b)` with `i < j`:
       - `ra = returns_df[a].to_numpy(dtype=float)`, `rb = returns_df[b].to_numpy(dtype=float)`.
       - `act_a = np.abs(ra) > active_eps`, `act_b = np.abs(rb) > active_eps`, `both = act_a & act_b`.
       - `overlap_pct = float(np.mean(both))` if `len(ra) > 0` else `0.0`.
       - `directional_align_pct = float(np.mean((ra[both] * rb[both]) > 0.0))` if `int(np.sum(both)) > 0` else `0.0`.
       - `pnl_corr`: finite Pearson correlation (else `0.0`).
       - `flags`: `"OVERLAP_GT_40PCT"` if `overlap_pct > 0.40`; `"DIRECTIONAL_ALIGN_GT_60PCT"` if `directional_align_pct > 0.60`; `"HIGH_PNL_CORR"` if `abs(pnl_corr) > 0.30`.
       - `verdict`: `"REDUNDANT"` if `abs(pnl_corr) > 0.60` or (`overlap_pct > 0.40` and `directional_align_pct > 0.60`), `"WATCH"` if `flags`, else `"DIVERSIFIED"`.
     - Return list of dicts `{"a": a, "b": b, "overlap_pct": ..., "directional_align_pct": ..., "pnl_corr": ..., "flags": ..., "verdict": ...}`.
  4. `rebalanced_portfolio_returns`:
     - Validate `rebalance_freq in ("daily", "weekly", "monthly", "none")` and `sum(weights.values()) > 0`.
     - If `rebalance_freq == "daily"`: return `pd.Series(rets_mat @ w_vec, index=returns_df.index, name="portfolio")` (bit-for-bit identical to existing `evaluate_portfolio`!).
     - Otherwise track dollar allocations starting at `1.0` with sleeves `sleeve_vals = w_vec.copy()`, `cash_val = 1.0 - float(np.sum(w_vec))`, and `prev_total = 1.0` (so `weights={"a": 0.8, "b": 0.2}` starts with sleeves `[0.8, 0.2]` and `0.0` cash, while `sum(w_vec) < 1.0` holds the remainder in zero-return cash):
       - On each date `idx[t]`:
         - If `t > 0` and period boundary crossed (`"weekly"`: ISO `(year, week)` changed; `"monthly"`: `(year, month)` changed; `"none"`: never): rebalance `sleeve_vals = prev_total * w_vec`, `cash_val = prev_total * (1.0 - float(np.sum(w_vec)))`.
         - Apply day `t` sleeve returns: `sleeve_vals = sleeve_vals * (1.0 + rets_mat[t])`; `new_total = float(np.sum(sleeve_vals) + cash_val)`.
         - `r_port[t] = (new_total / prev_total) - 1.0` if `prev_total > 1e-12` else `0.0`; `prev_total = max(1e-9, new_total)`.
       - Return `pd.Series(r_port, index=returns_df.index, name="portfolio")`.
  5. **Backward-compatible wiring into `evaluate_portfolio` & `__main__.py`:**
     - Add optional keyword args `rebalance_freq: RebalanceFreq = "daily"` and `cppi_max_dd: float | None = None` to `evaluate_portfolio`.
     - Compute `r_port = rebalanced_portfolio_returns(rets, weights, rebalance_freq=rebalance_freq)`.
     - Always add `"rebalance_freq": rebalance_freq` and `"cole_audit": cole_correlation_audit(rets)` to the returned dict.
     - When `cppi_max_dd is not None`, compute `cppi = cppi_drawdown_overlay(r_port, max_dd_floor=cppi_max_dd, span_start=span_start)` and add **JSON-safe scalar summary only** (no `pd.Series`!) under `"cppi": {"max_dd_floor": cppi["max_dd_floor"], "avg_exposure": cppi["avg_exposure"], "min_exposure": cppi["min_exposure"], "floor_breached": cppi["floor_breached"], "metrics": cppi["metrics"]}`.
     - In `__main__.py`: add optional `--rebalance-freq` (`choices=["daily", "weekly", "monthly", "none"]`, default `"daily"`) and `--cppi-max-dd` (`type=float`, default `None`) passed to `evaluate_portfolio`; print compact `cole_audit:` line (and `cppi:` summary line when `--cppi-max-dd` is set). Ensure `--format json` passes `allow_nan=False` cleanly.
- **Tests (`tests/backtest/test_portfolio_upgrades.py`):**
  1. `cppi_drawdown_overlay`: gradual `-1%/day` crash over 100 days (`raw max_dd < -0.60`) stays strictly above `-max_dd_floor` (`max_dd >= -0.25 - 1e-9`, `floor_breached is False`, `0.0 <= exposure <= 1.0` on every bar); positive-only series maintains `avg_exposure == pytest.approx(1.0)`; invalid `max_dd_floor <= 0` or `>= 1` raises `ValueError`.
  2. `fitness_feedback_control`: synthetic regime shift (120 days positive drift → 120 days sharp negative drift → 120 days recovery) switches OFF during the negative regime (`switches >= 1`, `pct_active < 1.0`), achieves strictly shallower `max_dd` than raw returns, and verifies strict 1-day causality (perturbing day `D` return does not change `active_mask[D]`); `phi_on <= phi_off` raises `ValueError`; `quit_dd=-0.086` trips OFF after an equity drop beyond `-8.6%`.
  3. `cole_correlation_audit`: two identical active sleeves produce `overlap_pct == pytest.approx(1.0)`, `directional_align_pct == pytest.approx(1.0)`, `verdict == "REDUNDANT"`; two non-overlapping sleeves (one active even days, one active odd days) produce `overlap_pct == 0.0`, `verdict == "DIVERSIFIED"`.
  4. `rebalanced_portfolio_returns`: Kýček compounding test — 2-period synthetic `+100% / -50%` alternating sleeves under `"daily"` (rebalanced each step) strictly beats `"none"` (`+56.25%` vs `0%` cumulative gain!); `"daily"` matches `rets @ w_vec` to `1e-12`.
  5. `evaluate_portfolio` JSON-safety & backward compatibility: calling `evaluate_portfolio(..., rebalance_freq="monthly", cppi_max_dd=0.20)` produces `json.dumps(..., allow_nan=False)`-clean output with `"cole_audit"` and `"cppi"`; all existing tests in `tests/backtest/test_portfolio.py` and `tests/backtest/test_baseline_regression.py` stay 100% green unchanged.
- **Done when:** All tests pass offline; CI gate green (both Unix & PowerShell).
- **Out of scope:** Automated live capital allocation or editing live/shadow runners.

---

## 4. Post-Merge Research Evaluation Commands & Phase 6 Handoff

Run these locally after each spec merges, then record every Pass/Kill decision (and cumulative `N_trials`) in `docs/BACKTEST_HISTORY.md`:

### After `P5.0` Merges — 2-Trial Macro-Event Veto Ablation (`IBIT` VRP)
- **Linux / macOS:**
  ```bash
  python scripts/generate_macro_events.py && \
  python -m trader.backtest --strategy vol_vrp_regime_options --assets BTC --combine-core --n-trials 62 --params '{"macro_veto_pre_days": 0}' && \
  python -m trader.backtest --strategy vol_vrp_regime_options --assets BTC --combine-core --n-trials 62 --params '{"macro_veto_pre_days": 1}'
  ```
- **Windows PowerShell:**
  ```powershell
  python scripts/generate_macro_events.py;
  python -m trader.backtest --strategy vol_vrp_regime_options --assets BTC --combine-core --n-trials 62 --params '{"macro_veto_pre_days": 0}';
  python -m trader.backtest --strategy vol_vrp_regime_options --assets BTC --combine-core --n-trials 62 --params '{"macro_veto_pre_days": 1}'
  ```
- **Decision rule:** Keep macro veto only if OOS Calmar, CVaR-99, and `G6_PLACEBO` (`p_gate`) improve over locked baseline (`1.06` Calmar, `p_gate = 0.0060`) without breaking `G5_CADENCE`; otherwise kill and log in `docs/BACKTEST_HISTORY.md`.

### After `P5.1` Merges — Crypto-Only Non-OHLC Gate 0 Factor Board
- **Linux / macOS:**
  ```bash
  python scripts/fetch_backtest_data.py --cot && \
  python -m trader.backtest --factor-board --assets BTC,ETH --horizons 5,10,20,30 \
    --factors cme_cot_asset_mgr_idx,cme_cot_lev_money_idx,cme_cot_nonrept_idx,cme_cot_smart_minus_small,tom_window_classic,tom_window_modern && \
  python -m trader.backtest --factor-board --target vrp --assets BTC,ETH --horizons 7,14 \
    --factors cme_cot_asset_mgr_idx,cme_cot_lev_money_idx,cme_cot_nonrept_idx,cme_cot_smart_minus_small,tom_window_classic,tom_window_modern
  ```
- **Windows PowerShell:**
  ```powershell
  python scripts/fetch_backtest_data.py --cot;
  python -m trader.backtest --factor-board --assets BTC,ETH --horizons 5,10,20,30 --factors cme_cot_asset_mgr_idx,cme_cot_lev_money_idx,cme_cot_nonrept_idx,cme_cot_smart_minus_small,tom_window_classic,tom_window_modern;
  python -m trader.backtest --factor-board --target vrp --assets BTC,ETH --horizons 7,14 --factors cme_cot_asset_mgr_idx,cme_cot_lev_money_idx,cme_cot_nonrept_idx,cme_cot_smart_minus_small,tom_window_classic,tom_window_modern
  ```
- **Decision rule:** Only draft a `P5.1b` strategy spec if >=1 factor clears `verdict == "PASS"` (same-sign IS/OOS IC + BH-FDR `oos_q <= 0.10`). If `0/6` clear FDR, log kills in `docs/BACKTEST_HISTORY.md` and close crypto daily tabular factor research permanently.

### After `P5.2` Merges — Portfolio Survival & Rebalancing Evaluation
- **Linux / macOS:**
  ```bash
  python -m trader.backtest --portfolio-sleeves regime_composite,vol_vrp_regime_options --portfolio-weights 0.80,0.20 --rebalance-freq monthly --cppi-max-dd 0.25 && \
  python -m trader.backtest --portfolio-sleeves regime_composite,vol_vrp_regime_options --portfolio-weights 0.80,0.20 --rebalance-freq none
  ```
- **Windows PowerShell:**
  ```powershell
  python -m trader.backtest --portfolio-sleeves regime_composite,vol_vrp_regime_options --portfolio-weights 0.80,0.20 --rebalance-freq monthly --cppi-max-dd 0.25;
  python -m trader.backtest --portfolio-sleeves regime_composite,vol_vrp_regime_options --portfolio-weights 0.80,0.20 --rebalance-freq none
  ```

### Next Horizon — Phase 6 (`P4.7`, Local LLM Crypto News-Event Shadow Logger)
Once `P5.0`–`P5.2` complete, transition directly to **Phase 6** (`docs/PHASE4_SPECS.md` §4) reusing `babcoccl/discover-feed` on the home Ubuntu box (`2x RTX 5060 Ti 16 GB`): log timestamped 7-field JSON crypto catalyst briefs silently in shadow mode for 8–12 weeks (`AUROC >= 0.62`, counterfactual `Veto Value > 0`, placebo `p <= 0.05` required before ever enabling shrink-only news vetoes on `regime_composite`).
