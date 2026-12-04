# Phase 4: Backtesting Hardening & Validation Suite — Per-Session Specifications

Written so that **Devin.ai (Lite model)** can execute **one small, atomic spec at a time** without making design choices or burning tokens scanning large files. Read `AGENTS.md`, `docs/SPECS.md` section A, and Section 0 below once, then **only** your assigned spec.

> **Scope of `P4.0a`–`P4.0f`:** Backtesting, statistical validation, execution realism, stationarity pre-gating, and multi-sleeve portfolio diagnostics strictly inside `src/trader/backtest/`, backward-compatible fields in `src/trader/api/schemas.py` / `routes/backtest.py`, and `tests/backtest/`. **Never** edit live trading, risk, execution, ledger, or shadow modules. Clean extension seams remain open for Phase 4.1+ non-OHLC strategies (`IBIT` vol-surface + bipower jump + macro veto, futures basis/roll carry, on-chain/FRED macro overlays).

---

## 0. Conventions, Guardrails & Token-Saving Rules for Devin Sessions

Follow every rule in `AGENTS.md` and `docs/SPECS.md` section A, plus these Phase 4 rules:

1. **One spec, one branch, one PR:** Branch `devin/<spec-id>-<slug>` targeting `main` of `babcoccl/trader`. Stop after opening the PR; do not start the next spec.
2. **Hard live-safety invariants (NEVER violate):**
   - Never edit `src/trader/risk/`, `src/trader/plans/`, `src/trader/execution/`, `src/trader/engine/`, `src/trader/ledger/`, or `src/trader/shadow/`.
   - Never weaken live/paper approval requirements or the live/paper `35%` drawdown halt. (Note: Davey's `-0.40` Monte Carlo ruin threshold in `P4.0a` is **strictly a backtest simulation parameter**, not a live risk limit.)
   - Never import `research/` from `src/`, never use real API keys, never place real orders, never commit vendor CSVs (`ibit_options_eod.csv`, `raw_ibit_eod.csv`, `ibit_canonical.csv`).
3. **Zero new third-party dependencies:** `pyproject.toml` has `numpy`, `pandas`, `pydantic`, `fastapi` — **NO `scipy` and NO `statsmodels`**. All math MUST use Python 3.12 stdlib (`math`, `statistics.NormalDist`) + `numpy` + `pandas` only, passing `mypy --strict`.
4. **Files rule:** Create or modify **only** the files listed under **Files** in your assigned spec. Respect each spec's **Read budget** so you do not read 2,000-line files unnecessarily.
5. **Token-efficiency discipline (for `caveman` / `ponytail` / `rtk`):**
   - Keep chat/status updates and PR prose terse (`caveman` style). **Never compress Python code, type annotations, formulas, docstrings, or test assertions.**
   - During development, run **only** your spec's targeted test file (`pytest tests/backtest/test_<name>.py -q --tb=short`) and targeted `ruff`/`mypy` checks. Run the full suite **once** at the end before opening the PR.
   - If `rtk` (Rust Token Killer) is installed in the VM, prefix noisy shell checks with `rtk` (e.g., `rtk pytest -q --tb=short`).
6. **Checks (document both forms in any docs/PRs):**
   - Linux / macOS: `ruff check . && ruff format --check . && mypy src/trader && pytest -q --tb=short`
   - Windows PowerShell: `ruff check .; ruff format --check .; mypy src/trader; pytest -q --tb=short`

---

## 1. Reusable One-Swap Devin Session Prompt

Copy the block below into Devin and replace **`P4.0a`** in **one place** (`SPEC_ID`):

```text
SPEC_ID = P4.0a

Implement ONLY spec `SPEC_ID` from `docs/PHASE4_SPECS.md` on branch `devin/<spec-id>-<slug>` (exact slug in `docs/PHASE4_SPECS.md` section 2) and open one PR to `main`.

Token-efficiency & model rules:
- Use terse `caveman` style for chat narration and PR summary ONLY. Never compress Python code, type hints, formulas, docstrings, or tests.
- Read ONLY `AGENTS.md`, `docs/PHASE4_SPECS.md` section 0, and your assigned `SPEC_ID` section — do NOT read other specs or unrelated modules.
- Obey the spec's "Read budget" line ranges (do not dump full 2,000-line files).
- Zero new pip dependencies (use Python 3.12 stdlib `math`/`statistics.NormalDist` + `numpy`/`pandas` only).
- Iterate with targeted checks (`pytest <spec_test> -q --tb=short`), then run the full gate ONCE before PR:
  `ruff check . && ruff format --check . && mypy src/trader && pytest -q --tb=short`
- If anything contradicts the codebase or is ambiguous, stop and ask instead of guessing.
```

---

## 2. Execution Sequence

```text
P4.0a (Pure math: stats.py — DSR, moments, Sortino/CVaR, concentration, Davey MC, BH-FDR)
  │
  ▼
P4.0b (Wire stats.py into service.py, factors.py, schemas.py, __main__.py + G7_DSR & oos_q)
  │
  ├──► P4.0c (Sweep Romano-Wolf / Reality Check, parameter plateau, unanchored WFA WFE)
  │
  ├──► P4.0d (Execution realism: trade-through limit helper, convex/directional slippage, universe audit)
  │
  ├──► P4.0e (Pre-backtest stationarity gate: pure-NumPy ADF, Hurst exponent, OU half-life)
  │
  └──► P4.0f (Multi-sleeve allocator: Half-Kelly + worst-shock cap, corr audit, Davey 180d live cone)
  │
  └──► [Optional] P4.0g (React UI: display DSR/MC/quit-point/oos_q — run on Devin Standard+)
  │
  ▼
P4.0h (Polish: WFA calendar-span annualization, portfolio day-1 DD anchor, lazy psycopg in conftest) [Merged]
  │
  ├──► P4.1 (Tier 1 Factor Board: Bipower Jump-Vol, RVS, IBIT OPRA Skew/Slope & Macro-Event Veto) [Merged — bv_jump_ratio & rvs_20d KILLED]
  │      └──► P4.2 (Regime-Matched IBIT VRP Options Preset: vol_vrp_regime_options) [Merged (#119) — 6/6 core gates PASS, WFE=0.95, plateau PASS]
  │             └──► P4.2b (Shadow Sleeve #2: vrp_regime_options + Davey -8.6% quit-point monitor) [Merged (#120)]
  │
  ├──► P4.3 + P4.3b (Tier 2 Futures Basis Fetcher + Factor Board) [Merged — P4.4 KILLED: post-ETF basis below T-bills]
  │
  ├──► P4.5 (Tier 3 On-Chain + Macro + CUSUM Factor Board) [Merged — P4.6 KILLED: 0/9 cleared FDR]
  │
  └──► Phase 6 Option A (Self-Contained Local LLM Shadow Risk-Veto Brief Logger)
         ├──► P4.7a (RSS/Atom Fetcher + TF-IDF Clustering + OpenAI-Compat Client + Strict JSON Schema + Import Guard) [NEXT]
         └──► P4.7b (llm_events/llm_views Migration + Daily Shadow Runner + Read-Only Digest + 60d Forward Scorecard) [Queued]
```

| Spec | Branch Slug | Target Model | ~Scope | Depends On | Status |
|---|---|---|---|---|---|
| `P4.0a` | `devin/p4.0a-backtest-stats-math` | Devin Lite | ~160 LOC + tests (2 new files) | `main` | Merged (#102) |
| `P4.0b` | `devin/p4.0b-wire-dsr-mc-fdr` | Devin Lite | ~150 LOC + tests | `P4.0a` | Merged (#103) |
| `P4.0c` | `devin/p4.0c-sweep-rw-wfa-plateau` | Devin Lite | ~190 LOC + tests | `P4.0b` | Merged |
| `P4.0d` | `devin/p4.0d-execution-realism-hygiene` | Devin Lite | ~150 LOC + tests | `P4.0b` | Merged (#106) |
| `P4.0e` | `devin/p4.0e-stationarity-pregate` | Devin Lite | ~140 LOC + tests | `P4.0b` | Merged (#107) |
| `P4.0f` | `devin/p4.0f-portfolio-allocator-cone` | Devin Lite | ~170 LOC + tests | `P4.0b` | Merged (#109) |
| `P4.0g` | `devin/p4.0g-backtest-ui-metrics` | **Devin Standard+** | ~140 LOC TSX + Vitest | `P4.0b` | Merged (#111) |
| `P4.0h` | `devin/p4.0h-validation-polish` | Devin Lite | ~35 LOC + tests | `P4.0f` | Merged |
| `P4.1` | `devin/p4.1-vol-jump-surface-factors` | Devin Lite | ~190 LOC + tests | `P4.0b` | Merged (#114) |
| `P4.3` | `devin/p4.3-futures-basis-factors` | Devin Lite | ~180 LOC + tests | `P4.0b` | Merged (#116) |
| `P4.3b` | `devin/p4.3b-basis-pagination-and-factor-polish` | Devin Lite | ~25 LOC + tests | `P4.3` | Merged (#117) |
| `P4.5` | `devin/p4.5-onchain-macro-cusum-factors` | Devin Lite | ~195 LOC + tests | `P4.3b` | Merged (#118) |
| `P4.2` | `devin/p4.2-regime-matched-vrp-options` | Devin Lite | ~145 LOC + tests | `P4.0h` | Merged (#119) |
| `P4.2b` | `devin/p4.2b-vrp-regime-shadow-sleeve` | Devin Lite | ~160 LOC + tests | `P4.2` | Merged (#120) |
| `P4.7a` | `devin/p4.7a-llm-rss-client-schema` | Devin Lite | ~230 LOC + tests (pure, zero DB) | `main` | **Next** |
| `P4.7b` | `devin/p4.7b-llm-shadow-service` | Devin Lite | ~240 LOC + migration + tests | `P4.7a` | Queued |

*(After `P4.0b` merges, `P4.0c`, `P4.0d`, `P4.0e`, and `P4.0f` touch mostly disjoint modules and can be executed sequentially or carefully rebased in order `c → d → e → f`.)*

---

## 3. Specifications

---

### P4.0a Pure-Math Backtest Statistics, DSR, Davey Monte Carlo & BH-FDR

- **Goal:** Create a zero-dependency, `mypy --strict`-clean pure-math module `src/trader/backtest/stats.py` implementing Bailey & López de Prado Deflated Sharpe Ratio (DSR), return moments, universal Sortino & CVaR-99, trade PnL concentration, Davey's 2,500-run trade-reshuffling Monte Carlo (with `-40%` ruin floor and live quit-point drawdown), and Benjamini-Hochberg FDR `q`-values.
- **Depends on:** `main`.
- **Execution model:** Devin Lite.
- **Branch:** `devin/p4.0a-backtest-stats-math`.
- **Read budget:** Do NOT read `service.py` or `engine.py`. Only inspect `pyproject.toml` if verifying dependencies.
- **Files:**
  - `src/trader/backtest/stats.py` *(new)*
  - `tests/backtest/test_stats.py` *(new)*
- **Interfaces (`src/trader/backtest/stats.py`):**

  ```python
  from collections.abc import Sequence

  EULER_MASCHERONI: float = 0.5772156649015329
  DEFAULT_N_TRIALS: int = 60
  DEFAULT_MC_SIMS: int = 2500
  DEFAULT_MC_RUIN_DD: float = (
      -0.40
  )  # Davey 40% backtest MC ruin threshold (not live halt)


  def return_moments(returns: Sequence[float] | np.ndarray) -> dict[str, float]: ...
  def tail_risk_metrics(
      returns: Sequence[float] | np.ndarray, periods_per_year: float
  ) -> dict[str, float]: ...
  def deflated_sharpe_ratio(
      returns: Sequence[float] | np.ndarray,
      n_trials: int = DEFAULT_N_TRIALS,
      trial_sr_std: float | None = None,
  ) -> dict[str, float]: ...
  def trade_concentration(closing_pnls: Sequence[float]) -> dict[str, float]: ...
  def monte_carlo_trades(
      trade_returns: Sequence[float],
      trades_per_year: float,
      *,
      n_sims: int = DEFAULT_MC_SIMS,
      ruin_dd: float = DEFAULT_MC_RUIN_DD,
      hist_max_dd: float = 0.0,
      seed: int = 42,
  ) -> dict[str, float | bool]: ...
  def two_sided_normal_p(t_stat: float) -> float: ...
  def benjamini_hochberg_fdr(p_values: Sequence[float | None]) -> list[float | None]: ...
  ```

- **Exact Formulas & Steps:**
  1. Use `from statistics import NormalDist`; instantiate `_STD_NORM = NormalDist(0.0, 1.0)` for exact `cdf(z)` and `inv_cdf(p)` (no `scipy`).
  2. `return_moments(returns)`: convert to 1D float64 array and filter `np.isfinite`. Let `n = len(r)`. If `n < 4` or `float(np.std(r, ddof=0)) <= 1e-15`, return `{"n_obs": float(n), "skewness": 0.0, "excess_kurtosis": 0.0}`. Otherwise let `z = (r - r.mean()) / np.std(r, ddof=0)`:
     - `skewness = float(np.mean(z ** 3))`
     - `excess_kurtosis = float(np.mean(z ** 4) - 3.0)`
  3. `tail_risk_metrics(returns, periods_per_year)`: filter finite `r`. If `len(r) < 2` or `periods_per_year <= 0`: return `{"sortino": 0.0, "cvar_99": 0.0}`.
     - `downside_dev = float(np.sqrt(np.mean(np.minimum(r, 0.0) ** 2)))`
     - `sortino = float(np.mean(r) / downside_dev * math.sqrt(periods_per_year))` if `downside_dev > 1e-15` else `0.0`
     - `cutoff = float(np.quantile(r, 0.01))`; `cvar_99 = float(np.mean(r[r <= cutoff]))`
     - Clamp any non-finite outputs to `0.0`.
  4. `deflated_sharpe_ratio(returns, n_trials=DEFAULT_N_TRIALS, trial_sr_std=None)`:
     - If `n_trials < 1`: raise `ValueError("n_trials must be >= 1")`.
     - Filter finite `r`. Let `t = len(r)`. If `t < 4`: return `{"dsr": 0.0, "sr_hat": 0.0, "sr_star": 0.0, "skewness": 0.0, "excess_kurtosis": 0.0, "n_obs": float(t), "n_trials": float(n_trials)}`.
     - Per-period (non-annualized!) sample Sharpe: `s = float(np.std(r, ddof=1))`; if `s <= 1e-15`, return `dsr=0.0, sr_hat=0.0, sr_star=0.0, ...`. Otherwise `sr_hat = float(np.mean(r) / s)`.
     - Moments `skew = m["skewness"]`, `ex_kurt = m["excess_kurtosis"]`.
     - Benchmark per-period Sharpe `sr_star`:
       - If `n_trials == 1`: `sr_star = 0.0`.
       - Else let `sigma_sr = float(trial_sr_std) if (trial_sr_std is not None and trial_sr_std > 0) else 1.0 / math.sqrt(t)` and:
         `sr_star = sigma_sr * ((1.0 - EULER_MASCHERONI) * _STD_NORM.inv_cdf(1.0 - 1.0 / n_trials) + EULER_MASCHERONI * _STD_NORM.inv_cdf(1.0 - 1.0 / (n_trials * math.e)))`.
     - Variance factor: `denom_var = max(1e-12, 1.0 - skew * sr_hat + ((ex_kurt + 2.0) / 4.0) * (sr_hat ** 2))`.
     - Test statistic: `z = (sr_hat - sr_star) * math.sqrt(t - 1) / math.sqrt(denom_var)`.
     - `dsr = float(_STD_NORM.cdf(z))`.
  5. `trade_concentration(closing_pnls)`:
     - Filter finite values. `total_net = float(sum(pnls))`; `pos = sorted((p for p in pnls if p > 0.0), reverse=True)`.
     - If `not pos` or `total_net <= 0.0`: return `{"top5_pnl_share": 0.0, "max_trade_pnl_share": 0.0}`.
     - `top5_pnl_share = float(sum(pos[:5]) / total_net)` (intentionally unclamped: values `> 1.0` flag strategies whose top 5 wins subsidize net losses elsewhere).
     - `max_trade_pnl_share = float(pos[0] / total_net)`.
  6. `monte_carlo_trades(trade_returns, trades_per_year, *, n_sims=2500, ruin_dd=-0.40, hist_max_dd=0.0, seed=42)`:
     - Filter finite `tr = np.asarray(..., dtype=float)`. If `len(tr) < 5` or `trades_per_year <= 0.0` or `n_sims < 1`: return `{"mc_sufficient": False, "mc_median_ret": 0.0, "mc_median_dd": 0.0, "mc_dd95": 0.0, "mc_ruin_prob": 0.0, "mc_ret_dd": 0.0, "quit_dd_limit": 0.0}`.
     - `steps = max(1, int(round(trades_per_year)))`.
     - `rng = np.random.default_rng(seed)`; `idx = rng.integers(0, len(tr), size=(n_sims, steps))`; `sampled = tr[idx]`.
     - `growth = np.maximum(1.0 + sampled, 1e-9)`; `paths = np.concatenate([np.ones((n_sims, 1)), np.cumprod(growth, axis=1)], axis=1)`.
     - `peaks = np.maximum.accumulate(paths, axis=1)`; `max_dds = (paths / peaks - 1.0).min(axis=1)` (negative floats).
     - `end_rets = paths[:, -1] - 1.0`.
     - `mc_median_ret = float(np.median(end_rets))`; `mc_median_dd = float(np.median(max_dds))`; `mc_dd95 = float(np.quantile(max_dds, 0.05))`; `mc_ruin_prob = float(np.mean(max_dds <= ruin_dd))`; `mc_ret_dd = float(mc_median_ret / abs(mc_median_dd))` if `mc_median_dd < 0.0` else `0.0`.
     - Live retirement quit-point DD (negative float, tighter of `1.5×` historical DD and 95th-pct MC DD): if `hist_max_dd < 0.0`, `quit_dd_limit = -min(1.5 * abs(hist_max_dd), abs(mc_dd95))`, else `quit_dd_limit = mc_dd95`.
     - Return dict with `"mc_sufficient": True` plus the six floats.
  7. `two_sided_normal_p(t_stat)`: if not `math.isfinite(t_stat)`, return `float("nan")`; else `2.0 * (1.0 - _STD_NORM.cdf(abs(t_stat)))`.
  8. `benjamini_hochberg_fdr(p_values)`: collect valid indices where `p is not None and math.isfinite(p)`. Let `m = len(valid)`. If `m == 0`, return `[None for _ in p_values]`. Sort valid `(idx, p)` by `p` ascending; compute `raw[k] = p_k * m / (k + 1)` (0-indexed `k`); enforce monotone non-decreasing from right to left (`q[k] = min(raw[k], q[k+1])`), clamp `[0.0, 1.0]`, place back at original indices (`None` for invalid inputs).
- **Tests (`tests/backtest/test_stats.py`):**
  1. `deflated_sharpe_ratio` monotonicity: on a fixed seeded normal return series (`n=1000`, positive drift), `dsr(n_trials=1) > dsr(n_trials=10) > dsr(n_trials=60) > dsr(n_trials=500)`; `n_trials=0` raises `ValueError`; constant zero-variance series returns `dsr == 0.0`; negative skewness reduces DSR vs symmetric series with identical mean/std; golden check verifying `sr_star` at `n_trials=60, t=1000` matches the explicit Euler-Mascheroni formula to `1e-9`.
  2. `return_moments` & `tail_risk_metrics`: symmetric series gives `|skewness| < 0.05`; left-tail outlier drives negative `skewness`, positive `excess_kurtosis`, and `cvar_99 < 0`; positive-only series gives `sortino == 0.0` (zero downside dev) and finite `cvar_99`.
  3. `trade_concentration`: `[50, 30, 10, 5, 5, 0]` gives `top5_pnl_share == 1.0`, `max_trade_pnl_share == 0.5`; net-negative PnL list gives `0.0`; winners offset by losers (`[100, 100, 100, 100, 100, -400]`) gives `top5_pnl_share == 5.0`.
  4. `monte_carlo_trades`: deterministic given `seed=42`; `< 5` trades returns `mc_sufficient is False`; all-negative trades (`[-0.10]*20`) yields `mc_ruin_prob == 1.0` at `ruin_dd=-0.40`; verify `quit_dd_limit == -min(1.5 * abs(hist_max_dd), abs(mc_dd95))` sign & value.
  5. `benjamini_hochberg_fdr`: exact golden vector `[0.001, 0.01, 0.04, 0.50, None]` → `[0.004, 0.02, 0.053333..., 0.50, None]` within `1e-6`, monotone non-decreasing, preserves `None` positions.
- **Done when:** All unit tests in `tests/backtest/test_stats.py` pass; `ruff check .`, `ruff format --check .`, `mypy src/trader`, and full `pytest` are green.
- **Out of scope:** Wiring into `service.py`, `factors.py`, `schemas.py`, or CLI (that is `P4.0b`).

---

### P4.0b Wire DSR, Sortino/CVaR, Trade Concentration, Davey MC & Factor BH-FDR

- **Goal:** Wire `src/trader/backtest/stats.py` into `service.py`, `factors.py`, `schemas.py`, and `__main__.py` so every backtest reports `sortino`, `cvar_99`, `skewness`, `excess_kurtosis`, `dsr`, `n_trials`, `top5_pnl_share`, `monte_carlo` (`mc_dd95`, `mc_ruin_prob`, `quit_dd_limit`), overfitting warnings, and gate `G7_DSR`, and every Factor Board run computes `oos_p` and BH-FDR `oos_q` (`PASS` requires `oos_q <= 0.10`).
- **Depends on:** `P4.0a`.
- **Execution model:** Devin Lite.
- **Branch:** `devin/p4.0b-wire-dsr-mc-fdr`.
- **Read budget (strict — do NOT read lines 1–1250 of `service.py`):**
  - `src/trader/backtest/service.py`: read ONLY `_split_stats` (~L1295–L1361), `_compact` (~L1403–L1696), `_report` (~L1840–L1917), and `_missing_data_result` (~L1263–L1293).
  - `src/trader/backtest/factors.py`: read ONLY `_verdict` (~L379–L396), `run_board` (~L443–L593), and `render_compact` (~L665–L723).
  - `src/trader/api/schemas.py`: read ONLY `BacktestParams` (~L339–L376) and `FactorScoreRow` (~L465–L480).
  - `src/trader/backtest/__main__.py`: read full file (215 lines).
- **Files:**
  - `src/trader/backtest/service.py`
  - `src/trader/backtest/factors.py`
  - `src/trader/api/schemas.py`
  - `src/trader/backtest/__main__.py`
  - `tests/backtest/test_dsr_and_fdr_wiring.py` *(new)*
  - *(Update any existing test in `tests/backtest/` ONLY if an exact-keys assertion fails due to new optional fields; explain in PR if touched.)*
- **Interfaces:**
  1. `schemas.BacktestParams`: add optional `n_trials: int = Field(default=60, ge=1)` (backward-compatible default).
  2. `schemas.FactorScoreRow`: add optional `oos_p: float | None = None` and `oos_q: float | None = None`.
  3. `__main__.py`: add CLI flag `--n-trials` (`type=int, default=60`) passed to `BacktestParams(..., n_trials=args.n_trials)` (both single-strategy and `--sweep-all`).
  4. `service._split_stats`: add keys `"sortino"`, `"cvar_99"`, `"skewness"`, `"excess_kurtosis"`, `"top5_pnl_share"`, `"max_trade_pnl_share"` to every split dict (all `0.0` when empty).
  5. `service._compact`:
     - Compute `dsr_info = stats.deflated_sharpe_ratio(oos_bar_rets, n_trials=params.n_trials)` on the OOS equity return series (`metric_result.equity.loc[oos_start:].pct_change().dropna()`).
     - Compute `mc_info = stats.monte_carlo_trades(oos_trade_rets, trades_per_year=oos_trades_per_yr, hist_max_dd=splits[oos_split]["max_dd"])` using OOS closing fills normalized by lagged NAV (`t["pnl"] / nav`, same NAV lookup pattern as `fee_drag` in `_split_stats`).
     - Compute `overfit_warnings: list[str]`:
       - Append `"IS_SHARPE_GT_3"` if IS split `sharpe > 3.0`.
       - Append `"HIGH_CONCENTRATION_TOP5"` if OOS `top5_pnl_share > 0.65` and OOS closing trades `>= 5`.
       - Append `"HIGH_PARAM_DENSITY"` if `len(params.params) > 5` and OOS closing trades `< 500`.
     - Add gate `gates["G7_DSR"]`: `"INFO"` if `params.n_trials <= 1`, `"PASS"` if `dsr_info["dsr"] >= 0.95`, else `"FAIL"`. (In `_missing_data_result`, add `"G7_DSR": "INFO"`.)
     - Add to `compact` dict: `"dsr": dsr_info`, `"monte_carlo": mc_info`, `"overfit_warnings": overfit_warnings`.
     - Update `_report(compact)` to print two concise lines before `gates:`:
       - `forensics: sortino {s:.2f} cvar99 {c:.2%} skew {sk:.2f} kurt {ku:.2f} top5 {t5:.0%} dsr {dsr:.3f} (N={n})`
       - `monte_carlo: med_ret {r:.1%} med_dd {dd:.1%} dd95 {dd95:.1%} ruin40 {rp:.1%} quit_dd {qd:.1%}` (or `monte_carlo: insufficient` when `not mc_sufficient`), plus `warnings: ...` if non-empty.
  6. `factors.py`:
     - In `run_board`, compute `oos_p = stats.two_sided_normal_p(float(oos_s["t_eff"]))` for every row; after collecting all rows for the board run, compute `q_vals = stats.benjamini_hochberg_fdr([r["oos_p"] for r in rows])` and set each row's `"oos_q" = _clean(q)`.
     - Recompute `verdict` after `oos_q` is known: `PASS` requires existing `_verdict(...) == "PASS"` **AND** `oos_q is not None and oos_q <= 0.10`. If `_verdict` was `"PASS"` but `oos_q > 0.10`, downgrade to `"WATCH"`.
     - Add `oos_q` column to `render_compact` table (`factor | asset | h | is_ic | oos_ic | oos_t_eff | oos_q | {spread_label} | verdict`).
- **Tests (`tests/backtest/test_dsr_and_fdr_wiring.py`):**
  1. Running `execute_backtest` on `regime_composite` populates `splits["oos_2022_plus"]` with finite `sortino`, `cvar_99`, `skewness`, `excess_kurtosis`, `top5_pnl_share`, and `compact_summary` with `dsr`, `monte_carlo`, `overfit_warnings`, and `gates["G7_DSR"]`.
  2. Passing `n_trials=1` yields `gates["G7_DSR"] == "INFO"`; passing `n_trials=500` lowers `dsr["dsr"]` strictly compared to `n_trials=5`.
  3. `compact_report` includes both `forensics:` and `monte_carlo:` lines.
  4. `factors.run_board` populates `oos_p` and `oos_q` on every row, `FactorScoreRow(**r)` validates cleanly, and no row with `oos_q > 0.10` receives verdict `"PASS"`.
  5. CLI `--n-trials 100` parses without error via `subprocess` or `main` monkeypatch.
- **Done when:** All tests pass; CI green (`ruff check .`, `ruff format --check .`, `mypy src/trader`, `pytest -q --tb=short`).
- **Out of scope:** React UI changes (`P4.0g`), sweep-level Romano-Wolf (`P4.0c`).

---

### P4.0c Sweep Romano-Wolf Reality Check, Parameter Plateau & Unanchored WFA

- **Goal:** Add `src/trader/backtest/validation.py` with three pure-NumPy anti-overfitting validation tools from Lai & Xing, Kaufman, and Davey: (1) sweep-level **White's Reality Check & Romano-Wolf stepdown bootstrap**, (2) **parameter stability plateau** evaluator, and (3) **unanchored rolling Walk-Forward Analysis (`WFE`)**, plus optional CLI flags in `__main__.py`.
- **Depends on:** `P4.0b`.
- **Execution model:** Devin Lite.
- **Branch:** `devin/p4.0c-sweep-rw-wfa-plateau`.
- **Read budget:** Read ONLY `src/trader/backtest/__main__.py` (~220 lines) and `src/trader/api/routes/backtest.py` lines 60–125 (`_run_sweep`). Do NOT read full `service.py`.
- **Files:**
  - `src/trader/backtest/validation.py` *(new)*
  - `src/trader/backtest/__main__.py`
  - `tests/backtest/test_validation.py` *(new)*
- **Interfaces (`src/trader/backtest/validation.py`):**

  ```python
  def reality_check_romano_wolf(
      returns_matrix: pd.DataFrame,
      *,
      n_boot: int = 500,
      block_size: int = 10,
      seed: int = 42,
  ) -> dict[str, Any]:
      """Circular block bootstrap White's Reality Check + Romano-Wolf stepdown.
      Returns:
        {
          "white_rc_p": float,
          "romano_wolf_p": dict[str, float],
          "n_strategies": int,
          "n_obs": int,
        }
      """


  def plateau_stability(
      base_params: BacktestParams,
      param_grid: dict[str, list[Any]],
      *,
      oos_split: str = "oos_2022_plus",
  ) -> dict[str, Any]:
      """Evaluate Cartesian grid of parameter neighbors sharing one weights_cache.
      Returns:
        {
          "n_combos": int,
          "base_sharpe": float,
          "median_sharpe": float,
          "min_sharpe": float,
          "pct_profitable": float,
          "sharpe_retention": float,
          "verdict": "PASS" | "FAIL",
          "rows": list[dict[str, Any]],
        }
      """


  def unanchored_wfa(
      params: BacktestParams,
      *,
      is_days: int = 730,
      oos_days: int = 365,
      step_days: int = 365,
  ) -> dict[str, Any]:
      """Unanchored rolling IS/OOS splits over params.start_date..params.end_date.
      Returns:
        {
          "n_windows": int,
          "wfe": float,              # stitched OOS CAGR / mean IS CAGR
          "stitched_oos_cagr": float,
          "stitched_oos_max_dd": float,
          "pct_positive_oos": float,
          "windows": list[dict[str, Any]],
        }
      """
  ```

- **Exact Formulas & Steps:**
  1. `reality_check_romano_wolf`:
     - Align `returns_matrix` (columns = strategy names, rows = periodic returns), drop rows with all-NaN, fill remaining NaN with `0.0`. Let shape be `(T, K)`. If `T < 20` or `K < 1`, return `white_rc_p=1.0`, `romano_wolf_p={c: 1.0 ...}`.
     - Test statistic per strategy `k`: `t_k = mean(r_k) / std(r_k, ddof=1) * sqrt(T)` (0.0 if std <= 1e-15).
     - Center returns under null: `r_null = r - r.mean(axis=0, keepdims=True)`.
     - Draw `n_boot` circular block bootstrap samples of length `T` using fixed `block_size` and `rng = np.random.default_rng(seed)`. Compute bootstrap t-stats `t_boot` of shape `(n_boot, K)`.
     - **White's RC:** `max_boot = t_boot.max(axis=1)`; `white_rc_p = float((1 + np.sum(max_boot >= t_obs.max())) / (n_boot + 1))`.
     - **Romano-Wolf stepdown:** Sort strategies by `t_obs` descending (`order`). Initialize active set `S = set(range(K))`, `prev_p = 0.0`. Step through `idx` in `order`: compute `max_S = t_boot[:, list(S)].max(axis=1)`, `p_raw = float((1 + np.sum(max_S >= t_obs[idx])) / (n_boot + 1))`, enforce monotonicity `p_adj = max(prev_p, p_raw)`, store for `col[idx]`, set `prev_p = p_adj`, remove `idx` from `S`.
  2. `plateau_stability`:
     - Build Cartesian product (`itertools.product`) of `param_grid` (cap at 64 combos; raise `ValueError` if product > 64 to prevent accidental grid mining).
     - Run `service.execute_backtest` on `base_params` (with `include_series=False`) and each combo (merging combo into `params`), sharing a single `weights_cache`.
     - Extract OOS `sharpe` and `cagr` from each run's `compact_summary["splits"]` (fallback to `"oos_2024_plus"` if `oos_split` absent).
     - `pct_profitable = mean(cagr > 0)`; `sharpe_retention = median_sharpe / base_sharpe` if `base_sharpe > 0` else `0.0`; `verdict = "PASS"` if `pct_profitable >= 0.70 and sharpe_retention >= 0.65` else `"FAIL"`.
  3. `unanchored_wfa`:
     - Run `execute_backtest(params)` once with `include_series=True` (or use the equity curve directly for fixed-parameter OOS stability across rolling unanchored windows: slice `[w_start, w_start + is_days)` as IS and `[w_start + is_days, w_start + is_days + oos_days)` as OOS, advancing by `step_days`).
     - Compute per-window IS CAGR and OOS CAGR from equity curve segments; stitch OOS daily returns sequentially to compute `stitched_oos_cagr` and `stitched_oos_max_dd`; `wfe = stitched_oos_cagr / mean_is_cagr` if `mean_is_cagr > 0` else `0.0`.
  4. CLI in `__main__.py`: add `--wfa` (runs `unanchored_wfa` on `--strategy` and prints compact JSON/summary) and `--plateau-grid` (JSON dict string passed to `plateau_stability`).
- **Tests (`tests/backtest/test_validation.py`):**
  1. `reality_check_romano_wolf`: synthetic `(500, 10)` matrix where 9 columns are zero-mean noise and 1 column has strong positive drift yields `white_rc_p <= 0.05`, the signal column gets `rw_p <= 0.05`, and pure noise columns get `rw_p > 0.10`; all-noise matrix yields `white_rc_p > 0.10`; deterministic for fixed seed.
  2. `plateau_stability`: grid > 64 combos raises `ValueError`; small 3-point grid on `regime_composite` (`{"rebalance_band": [0.15, 0.20, 0.25]}`) runs cleanly and returns valid `pct_profitable`, `sharpe_retention`, and `verdict`.
  3. `unanchored_wfa`: running on `regime_composite` over `2018-04-01..2026-11-19` produces `n_windows >= 5`, finite `wfe`, `stitched_oos_cagr`, and `0.0 <= pct_positive_oos <= 1.0`.
- **Done when:** All tests pass; CI green.
- **Out of scope:** Re-optimizing parameters inside WFA windows (intentionally fixed-parameter rolling OOS stability to avoid parameter-mining bias).

---

### P4.0d Execution Realism & Multi-Asset Survivorship Hygiene

- **Goal:** Add three reusable execution/data-realism primitives to `costs.py` and `engine.py` without changing any existing backtest's default numbers: (1) strict **trade-through limit fill** helper (`low < limit`, never touch), (2) optional **convex & directional slippage** parameters on `CostModel` (defaulting to `0.0` / `1.0` for 100% backward compatibility), and (3) a **point-in-time multi-asset universe coverage/survivorship audit** helper.
- **Depends on:** `main` (or `P4.0b`).
- **Execution model:** Devin Lite.
- **Branch:** `devin/p4.0d-execution-realism-hygiene`.
- **Read budget:** Read ONLY `src/trader/backtest/costs.py` (113 lines) and `src/trader/backtest/engine.py` lines 148–265 (`run_weights`). Do NOT read the rest of `engine.py`.
- **Files:**
  - `src/trader/backtest/costs.py`
  - `src/trader/backtest/engine.py`
  - `tests/backtest/test_execution_realism.py` *(new)*
- **Interfaces:**
  1. `costs.CostModel`: add two optional defaulted fields (preserving positional compatibility):
     ```python
     @dataclass(frozen=True)
     class CostModel:
         maker_fee: float
         taker_fee: float
         slippage: float
         quadratic_impact: float = 0.0  # Preston convex impact: beta * (notional_frac ** 2)
         directional_slip_mult: float = (
             1.0  # Kaufman multiplier (>1 for momentum/chasing entries)
         )

         def trade_cost(self, traded_notional: float, equity: float) -> float:
             """Total fee + linear + convex slippage in normalized equity units."""
     ```
     Formula: `frac = traded_notional / equity` if `equity > 0` else `0.0`; `linear = traded_notional * (self.taker_fee + self.slippage * self.directional_slip_mult)`; `convex = equity * self.quadratic_impact * (frac ** 2)`; return `linear + convex`. Notice when `quadratic_impact == 0.0` and `directional_slip_mult == 1.0`, `trade_cost(traded, e)` equals `traded * (taker_fee + slippage)` bit-for-bit!
  2. `engine.limit_fill_price`:
     ```python
     def limit_fill_price(
         side: Literal["BUY", "SELL"],
         limit_price: float,
         bar_open: float,
         bar_high: float,
         bar_low: float,
         trade_through_bps: float = 1.0,
     ) -> float | None:
         """Strict trade-through limit fill (Narang/Davey).
         - BUY: if bar_open <= limit_price -> fill at bar_open (favorable gap);
                elif bar_low < limit_price * (1 - trade_through_bps / 10_000) -> fill at limit_price;
                else -> None (touch-only does NOT fill).
         - SELL: if bar_open >= limit_price -> fill at bar_open;
                 elif bar_high > limit_price * (1 + trade_through_bps / 10_000) -> fill at limit_price;
                 else -> None.
         """
     ```
  3. `engine.audit_universe_coverage`:
     ```python
     def audit_universe_coverage(
         closes: pd.DataFrame,
         start: str | None = None,
         end: str | None = None,
     ) -> dict[str, dict[str, Any]]:
         """Per-symbol listing & missing-bar survivorship audit over [start:end].
         Returns per symbol:
           {
             "first_valid": str | None,
             "last_valid": str | None,
             "total_bars": int,
             "missing_bars": int,
             "pre_listing_bars": int,
             "internal_gap_bars": int,
             "partial_history": bool,  # True if first_valid > window start
           }
         """
     ```
  4. In `engine.run_weights` (L192): replace `fee_paid = traded * fee_rate` with `fee_paid = cost.trade_cost(traded, e)` (exact same result under all existing `CostModel` instances!).
- **Tests (`tests/backtest/test_execution_realism.py`):**
  1. Backward compatibility: `CostModel(0.003, 0.004, 0.0001).trade_cost(0.5, 1.0) == pytest.approx(0.5 * 0.0041)`; adding `quadratic_impact=0.01` increases cost strictly quadratically (`trade_cost(1.0, 1.0) - linear == 4 * (trade_cost(0.5, 1.0) - linear)`); `directional_slip_mult=2.0` doubles slippage component without changing `taker_fee`.
  2. `limit_fill_price`: BUY at `100.0` with `trade_through_bps=1.0` does **not** fill when `bar_low == 100.0` or `bar_low == 99.995` (touch-only rejected); fills at `100.0` when `bar_low == 99.98`; fills at `98.5` when `bar_open == 98.5`; symmetric assertions for SELL.
  3. `audit_universe_coverage`: synthetic 2-asset frame where asset B starts 5 days late and has 2 internal NaNs reports `pre_listing_bars == 5`, `internal_gap_bars == 2`, `partial_history is True`, and asset A reports `partial_history is False`.
  4. Verify all existing `tests/backtest/test_engine.py` tests stay green unchanged.
- **Done when:** All tests pass; CI green.
- **Out of scope:** Changing default `FEE_TIERS` or modifying existing strategy presets.

---

### P4.0e Pre-Backtest Stationarity & Half-Life Gate (Pure-NumPy ADF, Hurst, OU)

- **Goal:** Add a zero-dependency stationarity pre-gate (`adf_test`, `hurst_exponent`, `ou_half_life`, `stationarity_screen`) so any future spread or relative-value hypothesis (`P4.8+`) must prove mean reversion (`ADF t <= -2.86`, `Hurst < 0.50`, practical OU half-life `2 <= HL <= 60` days) **before** spending a backtest trial (`N_trials`).
- **Depends on:** `P4.0b`.
- **Execution model:** Devin Lite.
- **Branch:** `devin/p4.0e-stationarity-pregate`.
- **Read budget:** Read ONLY `src/trader/backtest/stats.py` (to reuse style/helpers) and `src/trader/backtest/__main__.py` (215 lines). Do NOT read `service.py`.
- **Files:**
  - `src/trader/backtest/stationarity.py` *(new)*
  - `src/trader/backtest/__main__.py`
  - `tests/backtest/test_stationarity.py` *(new)*
- **Interfaces (`src/trader/backtest/stationarity.py`):**

  ```python
  ADF_CRIT_1PCT: float = -3.43
  ADF_CRIT_5PCT: float = -2.86
  ADF_CRIT_10PCT: float = -2.57


  def adf_test(
      series: Sequence[float] | np.ndarray, lags: int = 1
  ) -> dict[str, float | bool]: ...
  def hurst_exponent(
      series: Sequence[float] | np.ndarray, max_lag: int = 20
  ) -> float: ...
  def ou_half_life(series: Sequence[float] | np.ndarray) -> float: ...
  def stationarity_screen(
      series: pd.Series,
      *,
      name: str = "spread",
      lags: int = 1,
      max_lag: int = 20,
      min_half_life: float = 2.0,
      max_half_life: float = 60.0,
  ) -> dict[str, Any]: ...
  ```

- **Exact Formulas & Steps:**
  1. `adf_test(series, lags=1)`:
     - Convert to 1D finite float array `y`. Require `len(y) >= max(20, lags + 10)` else return `{"adf_t": 0.0, "gamma": 0.0, "is_stationary_5pct": False, "n_obs": len(y)}`.
     - Let `dy = np.diff(y)`. Regression rows `t = lags .. len(dy) - 1`:
       target `Y = dy[lags:]`, design matrix `X = [1, y[lags:-1], dy[lags-1:-1], ..., dy[0:-lags]]` (when `lags == 0`, just `[1, y[:-1]]`).
     - Solve OLS via `beta, _, _, _ = np.linalg.lstsq(X, Y, rcond=None)`.
     - Residuals `e = Y - X @ beta`; `dof = len(Y) - X.shape[1]`; `s2 = float((e @ e) / dof)`; `cov = s2 * np.linalg.pinv(X.T @ X)`.
     - `gamma = float(beta[1])`; `se_gamma = math.sqrt(max(float(cov[1, 1]), 1e-18))`; `adf_t = gamma / se_gamma`.
     - `is_stationary_5pct = bool(adf_t <= ADF_CRIT_5PCT)`.
  2. `hurst_exponent(series, max_lag=20)` (Chan's variance-scaling log-log slope):
     - Filter finite `y`. Require `len(y) >= max_lag * 3` else return `0.5`.
     - For `lag in range(2, max_lag + 1)`: `tau[lag] = float(np.std(y[lag:] - y[:-lag]))` (skip if `<= 1e-15`).
     - OLS slope of `log(tau)` on `log(lags)` via `np.polyfit(np.log(valid_lags), np.log(valid_taus), 1)[0]`. Return `float(slope)` (note: random walk has `tau ~ sqrt(lag)` → slope `0.5`; mean-reverting `< 0.5`; trending `> 0.5`).
  3. `ou_half_life(series)`:
     - OLS of `dy = y[1:] - y[:-1]` on `[1, y[:-1]]`: `lam = beta[1]`.
     - If `lam >= -1e-12`: return `float("inf")`; else `float(-math.log(2.0) / lam)`.
  4. `stationarity_screen(series, ...)`:
     - Computes `adf`, `hurst`, `half_life`, and verdict `"PASS"` iff `adf["is_stationary_5pct"] and hurst < 0.50 and min_half_life <= half_life <= max_half_life`, else `"FAIL"`.
  5. CLI in `__main__.py`: add `--stationarity-check` (runs `stationarity_screen` on the log ETH/BTC spread from bundled `btc_eth_daily.csv` as a built-in diagnostic, or any `--csv` column pair `<col_a>,<col_b>`, printing compact JSON).
- **Tests (`tests/backtest/test_stationarity.py`):**
  1. Synthetic AR(1) / OU series (`y_t = 0.85 * y_{t-1} + eps_t`, `n=500`, `seed=42`, true half-life `≈ 4.27` days): `adf["is_stationary_5pct"] is True`, `hurst < 0.35`, `2.5 <= ou_half_life <= 7.0`, `stationarity_screen(...)["verdict"] == "PASS"`.
  2. Synthetic random walk (`np.cumsum(eps)`, `n=500`, `seed=42`): `adf["is_stationary_5pct"] is False`, `hurst > 0.40`, `stationarity_screen(...)["verdict"] == "FAIL"`.
  3. Monotonic trending series (`np.arange(300)`): `hurst > 0.80`, `ou_half_life == float("inf")`, verdict `"FAIL"`.
- **Done when:** All tests pass; CI green.
- **Out of scope:** Johansen multi-asset VECM or pairs execution engine (only add if a spread clears this gate in Phase 4.8).

---

### P4.0f Multi-Sleeve Portfolio Allocator, Half-Kelly & Davey Live Incubation Cone

- **Goal:** Add `src/trader/backtest/portfolio.py` to evaluate multi-sleeve portfolios (e.g., `regime_composite + vol_vrp_condor + <new Phase 4 sleeve>`), computing Chan's **independent per-strategy Half-Kelly with worst-shock leverage cap**, Kýček/Cole's **pairwise correlation audit (`|corr| > 0.30` warning)**, combined OOS portfolio metrics, and Davey's **180-day Monte Carlo live incubation performance cone**.
- **Depends on:** `P4.0b`.
- **Execution model:** Devin Lite.
- **Branch:** `devin/p4.0f-portfolio-allocator-cone`.
- **Read budget:** Read ONLY `src/trader/backtest/stats.py`, `src/trader/backtest/service.py` lines 1698–1838 (`_combine_core`), and `src/trader/backtest/__main__.py`.
- **Files:**
  - `src/trader/backtest/portfolio.py` *(new)*
  - `src/trader/backtest/__main__.py`
  - `tests/backtest/test_portfolio.py` *(new)*
- **Interfaces (`src/trader/backtest/portfolio.py`):**

  ```python
  def independent_half_kelly(
      daily_returns: pd.Series,
      *,
      periods_per_year: float = 365.0,
      max_weight: float = 1.0,
      max_single_day_loss: float = 0.20,
  ) -> dict[str, float]:
      """Independent per-sleeve Half-Kelly capped by worst historical 1-day shock (Chan).
      Returns: {"full_kelly": float, "half_kelly": float, "shock_cap": float, "recommended_weight": float}.
      """


  def live_incubation_cone(
      daily_returns: pd.Series,
      *,
      horizon_days: int = 180,
      n_sims: int = 2500,
      seed: int = 42,
  ) -> dict[str, Any]:
      """Davey Monte Carlo performance cone (p05, p25, p50, p75, p95) at day checkpoints
      [30, 60, 90, 120, 180] (clamped to horizon_days) plus 95th-pct cone MaxDD.
      """


  def evaluate_portfolio(
      sleeve_equities: dict[str, pd.Series],
      weights: dict[str, float] | None = None,
      *,
      corr_warn_threshold: float = 0.30,
      seed: int = 42,
  ) -> dict[str, Any]:
      """Align sleeves on shared daily index, compute correlation matrix + high-corr warnings,
      per-sleeve Half-Kelly, blended CAGR/Sharpe/Sortino/MaxDD/Calmar/DSR, and 180d incubation cone.
      """
  ```

- **Exact Formulas & Steps:**
  1. `independent_half_kelly`:
     - Filter finite `r = daily_returns.dropna().to_numpy(dtype=float)`. If `len(r) < 30` or `np.var(r, ddof=1) <= 1e-15`, return all zeros.
     - `mu_ann = float(np.mean(r) * periods_per_year)`; `var_ann = float(np.var(r, ddof=1) * periods_per_year)`.
     - `full_kelly = max(0.0, mu_ann / var_ann)`; `half_kelly = 0.5 * full_kelly`.
     - Worst 1-day drop: `worst_drop = abs(float(np.min(r)))`; `shock_cap = (max_single_day_loss / worst_drop)` if `worst_drop > 1e-12` else `max_weight`.
     - `recommended_weight = min(max_weight, half_kelly, shock_cap)`.
  2. `live_incubation_cone`:
     - Bootstrap `(n_sims, horizon_days)` daily returns with replacement using `rng = np.random.default_rng(seed)`.
     - Compound equity paths from `1.0`; at each checkpoint `d` in `[30, 60, 90, 120, 180]` where `d <= horizon_days`, record `{"day": d, "p05": ..., "p25": ..., "p50": ..., "p75": ..., "p95": ...}` as cumulative returns (`equity - 1.0`). Also report `"cone_dd95": float(np.quantile(max_dds, 0.05))`.
  3. `evaluate_portfolio`:
     - Align all sleeves onto the union of weekday/daily dates via `ffill` on their shared overlap `[max_start, min_end]`, compute daily simple returns.
     - Default `weights`: equal weight across sleeves (`1 / N`) if omitted; validate `sum(weights.values()) > 0`.
     - Pairwise Pearson correlation matrix `corr`; collect `high_corr_pairs` for every distinct pair `(a, b)` where `abs(corr[a][b]) > corr_warn_threshold`.
     - Compute blended daily returns `r_port = sum(w_i * r_i)`, compound `eq_port = (1 + r_port).cumprod()`, compute `cagr`, `max_dd`, `calmar`, `sharpe`, `sortino`, `cvar_99`, `dsr` (with `n_trials=1` for portfolio summary), per-sleeve `kelly`, and `incubation_cone`.
  4. CLI in `__main__.py`: add `--portfolio-sleeves` (comma-separated candidate preset names, e.g., `regime_composite,vol_vrp_condor`) and optional `--portfolio-weights` (comma-separated floats) calling `execute_backtest` per sleeve and printing compact Markdown + JSON from `evaluate_portfolio`.
- **Tests (`tests/backtest/test_portfolio.py`):**
  1. `independent_half_kelly`: positive-drift series returns `half_kelly == 0.5 * full_kelly`; injecting a single `-0.50` crash day caps `recommended_weight <= 0.20 / 0.50 == 0.40`; negative-drift series returns `0.0`.
  2. `live_incubation_cone`: deterministic with `seed=42`; at every checkpoint `p05 <= p25 <= p50 <= p75 <= p95`; `cone_dd95 <= 0.0`.
  3. `evaluate_portfolio`: two identical sleeves trigger `high_corr_pairs` warning (`corr ≈ 1.0`); two orthogonal sleeves (`|corr| < 0.10`) trigger zero warnings and exhibit lower MaxDD / higher Sharpe than single sleeves.
- **Done when:** All tests pass; CI green.
- **Out of scope:** Automated live capital allocation or editing live/shadow runners.

---

### P4.0g *(Optional — Devin Standard+)* Dashboard Backtest Lab UI for Forensics & FDR

- **Goal:** Display the new `P4.0b` backend metrics (`DSR`, `G7_DSR`, `Sortino`, `CVaR-99`, `Top-5 Share`, `Davey MC DD95 / Ruin40 / Quit DD`, `Overfit Warnings`, and Factor Board `oos_q`) in the React Backtest Lab without breaking existing layouts.
- **Depends on:** `P4.0b`.
- **Execution model:** **Devin Standard (or higher)** — do NOT run on Lite.
- **Branch:** `devin/p4.0g-backtest-ui-metrics`.
- **Files:**
  - `web/src/pages/Backtest.tsx`
  - `web/src/__tests__/Backtest.test.tsx`
  - *(Plus `web/src/api/` type file ONLY if `FactorScoreRow` / `BacktestResult` TS interfaces live there.)*
- **Requirements:**
  1. Add a compact **Forensics & Monte Carlo** summary card below the existing backtest metrics reading `compact_summary.dsr`, `compact_summary.monte_carlo`, `compact_summary.overfit_warnings`, and `G7_DSR` badge (gracefully hidden when absent on legacy responses).
  2. Add the `oos_q` (FDR) column to the Factor Board table.
  3. Add Vitest rendering tests for both populated and legacy/missing fields.
- **Done when:** `npm test` / Vitest and `npm run build` pass in `web/`; CI green.
- **Out of scope:** New charts or backend edits.

---

### P4.0h Validation Polish: WFA Weekday Annualization, Day-1 DD Anchor & Lazy `psycopg`

- **Goal:** Fix three minor edge cases found in the Phase 4.0 review: (1) annualize `unanchored_wfa`'s `stitched_oos_cagr` by actual calendar days spanned across OOS windows (so weekday-only options curves aren't over-annualized by `365/260`), (2) prepend `1.0` to the equity curve in `portfolio._series_metrics` so a day-1 loss counts toward `max_dd`, and (3) lazy-import `psycopg` inside `tests/conftest.py` so backtest unit tests run in lightweight environments without `psycopg`.
- **Depends on:** `P4.0f`.
- **Execution model:** Devin Lite.
- **Branch:** `devin/p4.0h-validation-polish`.
- **Read budget:** Read ONLY `src/trader/backtest/validation.py` lines 208–268, `src/trader/backtest/portfolio.py` lines 120–152, and `tests/conftest.py` (67 lines).
- **Files:**
  - `src/trader/backtest/validation.py`
  - `src/trader/backtest/portfolio.py`
  - `tests/conftest.py`
  - `tests/backtest/test_validation.py`
  - `tests/backtest/test_portfolio.py`
- **Steps:**
  1. In `validation.py` (`unanchored_wfa`, ~L208–L255):
     - Track `oos_calendar_days: list[int] = []`. For each window, append `max(1, (oos_seg.index[-1] - oos_anchored.index[0]).days)` (the exact elapsed calendar days covered by `oos_anchored.pct_change().dropna()`, which is `oos_days` on 365-day daily spot and `~oos_days * 7/5` on weekday-only options).
     - Set `total_days = float(sum(oos_calendar_days))` (falling back to `float(len(stitched))` only if `total_days <= 0`) when computing `stitched_oos_cagr = float(growth_path.iloc[-1] ** (365.0 / total_days) - 1.0)`.
     - Also prepend `1.0` to `growth_path` (`path = pd.concat([pd.Series([1.0]), growth_path], ignore_index=True)`) before computing `stitched_oos_max_dd`.
  2. In `portfolio.py` (`_series_metrics`, ~L123–L136):
     - Compute `eq_with_start = pd.concat([pd.Series([1.0]), eq], ignore_index=True)` and `max_dd = float((eq_with_start / eq_with_start.cummax() - 1.0).min()) if n else 0.0`.
  3. In `tests/conftest.py`:
     - Remove top-level `from psycopg import connect, sql` (L11) and move it inside `_use_worker_database` right after the `if not workerinput or not raw_url: return` early exit. (Keep `check_test_database_url` and `_worker_database_name` working identically; verify `tests/core/test_db_guard.py` still passes.)
- **Tests:**
  1. In `tests/backtest/test_validation.py`: add a weekday-only (`freq="B"`) synthetic equity curve growing at constant 10% annualized calendar rate; assert `unanchored_wfa` returns `stitched_oos_cagr == pytest.approx(0.10, abs=0.015)` (not `~0.14` from `365/260` bar-count inflation).
  2. In `tests/backtest/test_portfolio.py`: add a 3-day return series `[-0.10, +0.02, +0.02]` and assert `_series_metrics` reports `max_dd == pytest.approx(-0.10, abs=1e-6)` (previously missed day-1 drop).
  3. Verify `tests/core/test_db_guard.py` and all existing backtest tests pass.
- **Done when:** All tests pass; CI green (`ruff check .`, `ruff format --check .`, `mypy src/trader`, `pytest -q --tb=short`).
- **Out of scope:** Changing WFA window slicing semantics or live modules.

---

### P4.1 Tier 1 Factor Board: Bipower Jump-Vol, RVS, `IBIT` OPRA Skew/Slope & Macro-Event Veto

- **Goal:** Add five strictly causal, non-OHLC-indicator volatility/surface/macro factors to the Factor Board so we can screen them on `--target vrp` and `--target return` under BH-FDR (`oos_q <= 0.10`) **before** writing any `P4.2` options strategy code:
  1. `bv_jump_ratio` (*Preston*): 1h Barndorff-Nielsen & Shephard realized variance vs. Bipower Variation jump share (`max(0, RV - BV) / RV`) from bundled `btc_eth_intraday_1h.csv`.
  2. `rvs_20d` (*Leahy*): Range Volatility Spike (`true_range / rolling_mean(true_range, 20)`) from bundled `multi_asset_daily.csv`.
  3. `ibit_rr25`: real OPRA `IBIT` 25Δ put-call IV skew (`iv_put25 - iv_call25`, `5..14` DTE) from optional local `ibit_options_eod.csv` (`oos_only=True`, BTC-only, `missing` when absent on CI).
  4. `ibit_iv_slope`: real OPRA `IBIT` front-vs-back ATM IV slope (`front_atm_iv - back_atm_iv`, `5..14` vs `21..45` DTE; positive = inverted term structure, `oos_only=True`, BTC-only).
  5. `macro_event_window` (*Cole*): scheduled FOMC/CPI/NFP event-window flag (`causal=True`, reads optional `macro_events.csv`, `missing` when absent).
- **Depends on:** `P4.0b`.
- **Execution model:** Devin Lite.
- **Branch:** `devin/p4.1-vol-jump-surface-factors`.
- **Read budget:**
  - Read ONLY `src/trader/backtest/factors.py` lines 120–345 and 443–595.
  - Read ONLY `src/trader/backtest/service.py` lines 285–370 (`DATA_DIR`, loaders, `data_availability`).
  - Read ONLY `src/trader/backtest/__main__.py` lines 60–145 (`--factor-board` CLI).
  - Do NOT read full `service.py` or `engine.py`.
- **Files:**
  - `src/trader/backtest/surface_factors.py` *(new — keeps `factors.py` small and cleanly testable)*
  - `src/trader/backtest/service.py`
  - `src/trader/backtest/factors.py`
  - `src/trader/backtest/__main__.py`
  - `tests/backtest/test_surface_factors.py` *(new)*
- **Interfaces:**
  1. `src/trader/backtest/surface_factors.py`:
     ```python
     def daily_bipower_jump_ratio(bars: pd.DataFrame, window: int = 3) -> pd.Series: ...
     def daily_range_vol_spike(
         highs: pd.Series, lows: pd.Series, closes: pd.Series, window: int = 20
     ) -> pd.Series: ...
     def ibit_surface_metrics(chain: pd.DataFrame) -> pd.DataFrame: ...
     def macro_event_flag(
         dates: pd.DatetimeIndex,
         events: pd.DataFrame,
         pre_days: int = 0,
         post_days: int = 0,
     ) -> pd.Series: ...
     ```
  2. `service.py`:
     - Add path constants `IBIT_OPTIONS_CSV = DATA_DIR / "ibit_options_eod.csv"` and `MACRO_EVENTS_CSV = DATA_DIR / "macro_events.csv"`.
     - Add `load_ibit_options(path: Path = IBIT_OPTIONS_CSV) -> pd.DataFrame | None` (reads `date,expiry,side,strike,bid,ask,delta,iv,spot` with `parse_dates=["date", "expiry"]`; returns `None` if file absent).
     - Add `load_macro_events(path: Path = MACRO_EVENTS_CSV) -> pd.DataFrame | None` (reads `date,event_type` with `parse_dates=["date"]`; returns `None` if file absent).
  3. `factors.py` (`FACTOR_SPECS` additions):
     - `"bv_jump_ratio"`: `category="intraday"`, `params={"window": 3}`, `bounds={"window": [1, 14]}`.
     - `"rvs_20d"`: `category="ohlc"`, `params={"window": 20}`, `bounds={"window": [5, 60]}`.
     - `"ibit_rr25"`: `category="options_surface"`, `surface_col="ibit_rr25"`, `btc_only=True`, `oos_only=True`, `params={}`, `bounds={}`.
     - `"ibit_iv_slope"`: `category="options_surface"`, `surface_col="ibit_iv_slope"`, `btc_only=True`, `oos_only=True`, `params={}`, `bounds={}`.
     - `"macro_event_window"`: `category="macro_events"`, `causal=True`, `params={"pre_days": 0, "post_days": 0}`, `bounds={"pre_days": [0, 2], "post_days": [0, 2]}`.
  4. `__main__.py`: add optional `--ibit-options-csv` and `--macro-events-csv` overrides wired to `service.IBIT_OPTIONS_CSV` and `service.MACRO_EVENTS_CSV` in the `--factor-board` branch.
- **Exact Formulas & Steps:**
  1. `daily_bipower_jump_ratio(bars, window=3)`:
     - Input `bars` has `close` column and `DatetimeIndex` (1h UTC bars). Compute hourly log returns `r = np.log(bars["close"].astype(float) / bars["close"].astype(float).shift(1))`.
     - Group finite `r` by UTC calendar day (`r.index.normalize()`). For each day with `m >= 12` hourly returns:
       - `rv = float(np.sum(vals ** 2))`
       - `bv = float((math.pi / 2.0) * (m / (m - 1)) * np.sum(np.abs(vals[1:]) * np.abs(vals[:-1])))`
       - `jr = max(0.0, rv - bv) / rv` if `rv > 1e-12` else `0.0`.
     - Days with `< 12` returns are omitted (`NaN` after reindex). Return `daily_jr.sort_index().rolling(window, min_periods=1).mean()`. (Runner applies `.shift(1)` for strict causality.)
  2. `daily_range_vol_spike(highs, lows, closes, window=20)`:
     - `prev = closes.shift(1)`
     - `tr = pd.concat([(highs - lows).abs(), (highs - prev).abs(), (lows - prev).abs()], axis=1).max(axis=1)`
     - `denom = tr.rolling(window, min_periods=window).mean()`
     - Return `tr / denom.replace(0.0, np.nan)`. (Runner applies `.shift(1)`.)
  3. `ibit_surface_metrics(chain)`:
     - Filter valid quotes: `bid > 0`, `ask >= bid`, `0.05 <= iv <= 5.0`, `delta` finite. Compute `dte = (expiry - date).dt.days`.
     - For each unique `date` (sorted ascending):
       - **`ibit_rr25`**: pick nearest expiry with `5 <= dte <= 14` (fallback `3 <= dte <= 21`). Select put (`side == "put"` and `-0.40 <= delta <= -0.10`) minimizing `abs(delta + 0.25)` and call (`side == "call"` and `0.10 <= delta <= 0.40`) minimizing `abs(delta - 0.25)`. If both exist: `iv_put - iv_call`, else `NaN`.
       - **`ibit_iv_slope`**: front expiry = nearest `5 <= dte <= 14`; back expiry = nearest `21 <= dte <= 45`. For an expiry, ATM IV = mean IV of the call closest to `delta == 0.50` (`0.35 <= delta <= 0.65`) and put closest to `delta == -0.50` (`-0.65 <= delta <= -0.35`) (use whichever side is present if one missing). If both front and back ATM IVs exist: `front_atm_iv - back_atm_iv`, else `NaN`.
     - Return `DataFrame` indexed by `pd.DatetimeIndex` (`date`) with columns `["ibit_rr25", "ibit_iv_slope"]`.
  4. `macro_event_flag(dates, events, pre_days=0, post_days=0)`:
     - Normalize `event_days = pd.DatetimeIndex(events["date"]).normalize().unique()`.
     - Build expanded set `{d + pd.Timedelta(days=offset) for d in event_days for offset in range(-pre_days, post_days + 1)}`.
     - Return `pd.Series([1.0 if d in expanded else 0.0 for d in dates.normalize()], index=dates, dtype=float)`.
  5. Wiring in `factors.py`:
     - In `compute_asset_factors` and `run_board`: load `intraday = service.load_intraday(service.INTRADAY_CSV)`, daily OHLC from `service._load_fixture_ohlc(str(service.FIXTURE))` (guarded if fixture missing), `ibit_chain = service.load_ibit_options(service.IBIT_OPTIONS_CSV)`, and `macro_events = service.load_macro_events(service.MACRO_EVENTS_CSV)`.
     - For `btc_only` factors (`ibit_rr25`, `ibit_iv_slope`): when `asset != "BTC"` or `ibit_chain is None`, emit all-NaN series with `data_status="missing"`.
     - Never commit `ibit_options_eod.csv` or any vendor CSV.
- **Tests (`tests/backtest/test_surface_factors.py`):**
  1. `daily_bipower_jump_ratio`: smooth constant-step hourly returns give `jump_ratio ≈ 0.0` (`< 0.05`); injecting one large 10% single-hour jump into an otherwise quiet day pushes `jump_ratio > 0.50`; days with `< 12` bars are omitted.
  2. `daily_range_vol_spike`: constant 1-dollar daily range for 25 days followed by a 3-dollar range day yields `rvs == pytest.approx(3.0)` on that day (after `window=20` warmup).
  3. `ibit_surface_metrics`: synthetic 2-expiry option chain (`7` DTE and `30` DTE) with known 25Δ put IV `0.70`, 25Δ call IV `0.55`, front ATM IV `0.65`, back ATM IV `0.50` produces `ibit_rr25 == pytest.approx(0.15)` and `ibit_iv_slope == pytest.approx(0.15)`; invalid quotes (`bid <= 0`, `iv > 5.0`) are ignored.
  4. `macro_event_flag`: single event on `2024-06-12` with `pre_days=1, post_days=0` flags `2024-06-11` and `2024-06-12` as `1.0` and all other dates as `0.0`.
  5. `factors.run_board` integration: with missing `ibit_options_eod.csv` and `macro_events.csv` (monkeypatched to nonexistent paths in `tmp_path`), `ibit_rr25`, `ibit_iv_slope`, and `macro_event_window` emit `data_status == "missing"` without crashing, while `bv_jump_ratio` and `rvs_20d` score with `data_status == "ok"` and valid `oos_p`/`oos_q`. With synthetic CSVs in `tmp_path`, `ibit_rr25`/`ibit_iv_slope` score on BTC and stay `missing` on ETH.
- **Done when:** All tests pass offline; CI green.
- **Out of scope:** Writing `P4.2` options strategies (conditional on inspecting `P4.1` Factor Board OOS results first) or committing vendor CSVs.

---

### P4.3 Tier 2 Futures Term-Structure Basis Fetcher & Factor Board

- **Goal:** Build a zero-API-key, US-accessible dated-futures basis fetcher (`scripts/fetch_backtest_data.py --basis`) using Deribit's public historical futures endpoints (verified accessible from US with 96+ monthly/quarterly contracts back to 2017) and add four strictly causal basis/roll-yield factors (`basis_ann_30d`, `basis_term_slope`, `basis_mom_14d`, `basis_minus_funding`) to the Factor Board so we can test Chan/Preston's term-structure edge before writing any `P4.4` cash-and-carry engine.
- **Depends on:** `P4.0b`.
- **Execution model:** Devin Lite.
- **Branch:** `devin/p4.3-futures-basis-factors`.
- **Read budget:**
  - Read ONLY `scripts/fetch_backtest_data.py` lines 80–125 (`main`) and 265–325 (`fetch_dvol` pattern).
  - Read ONLY `src/trader/backtest/service.py` lines 285–370 (`DATA_DIR`, loaders, `data_availability`).
  - Read ONLY `src/trader/backtest/factors.py` lines 180–255, 290–345, and 460–530.
  - Read ONLY `src/trader/backtest/__main__.py` lines 60–115.
- **Files:**
  - `scripts/fetch_backtest_data.py`
  - `src/trader/backtest/service.py`
  - `src/trader/backtest/factors.py`
  - `src/trader/backtest/__main__.py`
  - `tests/backtest/test_basis_factors.py` *(new)*
- **Interfaces & Data Schema:**
  1. CSV output (`src/trader/backtest/data/futures_basis_daily.csv`, NOT required to exist on CI — fetcher generates it locally):
     Columns: `date,BTC-USD_front_basis_ann,BTC-USD_back_basis_ann,BTC-USD_front_dte,BTC-USD_back_dte,ETH-USD_front_basis_ann,ETH-USD_back_basis_ann,ETH-USD_front_dte,ETH-USD_back_dte`
  2. `scripts/fetch_backtest_data.py`:
     - Endpoints (zero API key, US-accessible):
       - Expired instruments: `https://history.deribit.com/api/v2/public/get_instruments?currency={cur}&kind=future&expired=true`
       - Active instruments: `https://www.deribit.com/api/v2/public/get_instruments?currency={cur}&kind=future&expired=false`
       - Daily closes: `https://www.deribit.com/api/v2/public/get_tradingview_chart_data?instrument_name={name}&start_timestamp={start_ms}&end_timestamp={end_ms}&resolution=1D` (`result["ticks"]` ms, `result["close"]`).
     - Pure helper `compute_daily_term_basis(spot_closes: dict[str, float], contracts: list[dict[str, Any]], contract_closes: dict[str, dict[str, float]]) -> dict[str, tuple[float | None, float | None, int | None, int | None]]`:
       - Filter contracts with `settlement_period == "month"` and `quote_currency == "USD"`.
       - For each UTC day `d` present in `spot_closes` (with `spot > 0`):
         - Compute `dte = (expiry_date - d).days` for every contract having a close `F > 0` on day `d`.
         - **Front contract:** eligible `15 <= dte <= 60`, pick the one minimizing `abs(dte - 30)`; `front_basis_ann = (F / spot - 1.0) * (365.0 / dte)`.
         - **Back contract:** eligible `61 <= dte <= 180`, pick the one minimizing `abs(dte - 90)`; `back_basis_ann = (F / spot - 1.0) * (365.0 / dte)`.
     - Add `--basis` CLI flag to `fetch_backtest_data.py` calling `write_basis()`.
  3. `service.py`:
     - Add `BASIS_CSV = DATA_DIR / "futures_basis_daily.csv"` and `load_basis(path: Path = BASIS_CSV) -> pd.DataFrame | None` (reads with `parse_dates=["date"]`, `.set_index("date")`; returns `None` if absent).
     - Add `("basis", BASIS_CSV)` to `data_availability()`.
  4. `factors.py` (`FACTOR_SPECS` additions, all `category="basis"`, shifted by 1 by runner for strict causality):
     - `"basis_ann_30d"`: `params={"window": 3}`, `bounds={"window": [1, 14]}` → rolling mean of `{A}-USD_front_basis_ann`.
     - `"basis_term_slope"`: `params={}`, `bounds={}` → `{A}-USD_back_basis_ann - {A}-USD_front_basis_ann` (positive = steep contango, negative = front inversion).
     - `"basis_mom_14d"`: `params={"window": 14}`, `bounds={"window": [3, 60]}` → `front_basis_ann - front_basis_ann.shift(window)`.
     - `"basis_minus_funding"`: `params={"funding_window": 7}`, `bounds={"funding_window": [1, 30]}` → `front_basis_ann - (funding.rolling(funding_window, min_periods=1).mean() * 3.0 * 365.0)` (annualized front basis minus annualized 8h perp funding; returns all-NaN if `funding` is missing).
  5. `__main__.py`: add `--basis-csv` flag wired to `service.BASIS_CSV` in the `--factor-board` branch.
- **Tests (`tests/backtest/test_basis_factors.py`):**
  1. `compute_daily_term_basis` exact math: spot `100.0`, front contract expiring in 30 days at `101.0` → `front_basis_ann == pytest.approx(0.01 * 365 / 30)` and `front_dte == 30`; back contract expiring in 90 days at `104.0` → `back_basis_ann == pytest.approx(0.04 * 365 / 90)` and `back_dte == 90`; contracts with `dte < 15` or `dte > 180` are ignored.
  2. Mocked HTTP test for `fetch_basis` verifying `history.deribit.com` + `www.deribit.com` JSON parsing without making network calls.
  3. `factors.run_board` with missing `futures_basis_daily.csv` emits `data_status == "missing"` cleanly for all 4 basis factors; with a synthetic 120-day `futures_basis_daily.csv` in `tmp_path`, all 4 basis factors score cleanly with `data_status == "ok"`, strict 1-day lag (zero lookahead verified by perturbing day `D` basis and asserting day `D` factor value is unchanged), and valid `oos_p`/`oos_q`.
- **Done when:** All tests pass offline; CI green.
- **Out of scope:** Writing `P4.4` cash-and-carry strategy (conditional on inspecting `P4.3` Factor Board OOS results first) or calling live network APIs during `pytest`.

---

### P4.3b Hotfix: Deribit Basis Empty-Chunk Pagination & Factor Board Polish

- **Goal:** Fix a real pagination bug found in live probing of `P4.3` (`ETH-PERPETUAL` launched in 2019, so its first 365-day chunk `2017-08-17..2018-08-17` returns `ticks: []` and hits `if not ticks: break`, yielding zero ETH basis rows!), plus two tiny `factors.py` polish items from the `P4.1` review (`n_eff <= 2.0` sqrt guard and BTC-only OPRA load).
- **Depends on:** `P4.3`.
- **Execution model:** Devin Lite.
- **Branch:** `devin/p4.3b-basis-pagination-and-factor-polish`.
- **Read budget:**
  - Read ONLY `scripts/fetch_backtest_data.py` lines 550–585 (`fetch_contract_closes`).
  - Read ONLY `src/trader/backtest/factors.py` lines 362–390 (`compute_asset_factors`) and 545–570 (`_score_row`).
- **Files:**
  - `scripts/fetch_backtest_data.py`
  - `src/trader/backtest/factors.py`
  - `tests/backtest/test_basis_factors.py`
  - `tests/backtest/test_surface_factors.py`
- **Steps:**
  1. In `scripts/fetch_backtest_data.py` (`fetch_contract_closes`, ~L555–L582):
     - When `not ticks`, do **not** `break` early — advance past the empty chunk:
       ```python
       if not ticks:
           start_ms = chunk_end + MS_DAY
           time.sleep(0.2)
           continue
       ```
     - After processing non-empty `ticks`, guard against stalling by setting `next_ms = int(ticks[-1]) + MS_DAY`; `start_ms = next_ms if next_ms > start_ms else chunk_end + MS_DAY`.
  2. In `src/trader/backtest/factors.py` (`_score_row`, ~L558):
     - Replace `t_eff = ic * np.sqrt((n_eff - 2) / max(1e-12, 1 - ic**2))` with:
       ```python
       t_eff = (
           ic * np.sqrt((n_eff - 2) / max(1e-12, 1 - ic**2)) if n_eff > 2.0 else float("nan")
       )
       ```
  3. In `src/trader/backtest/factors.py` (`compute_asset_factors`, ~L377–L378):
     - Only load `ibit_chain` and compute `ibit_surface_metrics(ibit_chain)` when `asset == "BTC"` (otherwise `surface = None`), avoiding parsing the 12 MB OPRA CSV on ETH.
- **Tests:**
  1. In `tests/backtest/test_basis_factors.py`: add a regression test for `fetch_contract_closes` where chunk 1 returns `{"status": "no_data", "ticks": [], "close": []}` and chunk 2 returns valid daily candles; assert chunk 2 closes are collected rather than returning `{}`.
  2. In `tests/backtest/test_surface_factors.py`: add a test verifying `_score_row` with `n = 40` and `horizon = 30` (`n_eff < 2.0`) returns `math.isnan(t_eff)` with zero `RuntimeWarning`, and verifying `compute_asset_factors(..., asset="ETH")` does not call `load_ibit_options`.
- **Done when:** All tests pass offline with zero `sqrt` RuntimeWarnings; CI green.
- **Out of scope:** Calling live network APIs during `pytest` or writing `P4.4`.

---

### P4.5 Tier 3 Factor Board: On-Chain Fundamentals, Macro Risk/Rates & CUSUM Vol-Shift

- **Goal:** Build a zero-API-key, US-verified fetcher (`scripts/fetch_backtest_data.py --macro-onchain`) using live-verified **Blockchain.com** (10-year BTC on-chain series) and **Yahoo Finance v8** (10-year daily `^VIX`, `^TNX`, `DX-Y.NYB`, `HYG`), plus pure-NumPy **Lai & Xing CUSUM variance change-point** detection, and wire 9 strictly causal medium-horizon factors into the Factor Board (`--horizons 10,20,30,60`) **before** designing any `P4.6` regime overlay on `regime_composite`.
- **Depends on:** `P4.3b`.
- **Execution model:** Devin Lite.
- **Branch:** `devin/p4.5-onchain-macro-cusum-factors`.
- **Read budget:**
  - Read ONLY `scripts/fetch_backtest_data.py` lines 80–130 (`main`) and 520–560 (constant/helper style).
  - Read ONLY `src/trader/backtest/service.py` lines 285–395 (`DATA_DIR`, loaders, `data_availability`).
  - Read ONLY `src/trader/backtest/factors.py` lines 270–330 (`FACTOR_SPECS`) and 362–480 (`compute_asset_factors` / `run_board` status).
  - Read ONLY `src/trader/backtest/__main__.py` lines 60–115.
- **Files:**
  - `src/trader/backtest/macro_factors.py` *(new — pure math for on-chain, macro, and CUSUM)*
  - `scripts/fetch_backtest_data.py`
  - `src/trader/backtest/service.py`
  - `src/trader/backtest/factors.py`
  - `src/trader/backtest/__main__.py`
  - `tests/backtest/test_macro_onchain_factors.py` *(new)*
- **Interfaces & Data Schema:**
  1. CSV output (`src/trader/backtest/data/macro_onchain_daily.csv`, NOT required on CI — fetcher generates locally):
     Columns: `date,btc_active_addresses,btc_tx_vol_usd,btc_market_cap_usd,btc_hash_rate,btc_miners_revenue_usd,vix_close,us10y_close,dxy_close,hyg_close`
  2. Live-verified zero-API-key endpoints in `scripts/fetch_backtest_data.py` (NOTE: do **not** use `fredgraph.csv` or `stooq.com`, which timed out / bot-blocked in live tests):
     - **Blockchain.com Charts JSON** (`{"values": [{"x": unix_sec, "y": float}, ...]}`; group by UTC date keeping last value per day):
       - `https://api.blockchain.info/charts/n-unique-addresses?timespan=10years&format=json&sampled=false`
       - `https://api.blockchain.info/charts/estimated-transaction-volume-usd?timespan=10years&format=json&sampled=false`
       - `https://api.blockchain.info/charts/market-cap?timespan=10years&format=json&sampled=true` *(must use `sampled=true`; `sampled=false` returns 500k+ 10-min rows)*
       - `https://api.blockchain.info/charts/hash-rate?timespan=10years&format=json&sampled=false`
       - `https://api.blockchain.info/charts/miners-revenue?timespan=10years&format=json&sampled=true`
     - **Yahoo Finance v8 Chart JSON** (`headers={"User-Agent": "Mozilla/5.0"}`; `result[0]["timestamp"]` unix sec + `result[0]["indicators"]["quote"][0]["close"]`; drop `None` closes; group by UTC date keeping last):
       - `^VIX` (`%5EVIX`), `^TNX` (`%5ETNX`), `DX-Y.NYB`, `HYG` via `https://query1.finance.yahoo.com/v8/finance/chart/{encoded_sym}?range=10y&interval=1d`.
     - Add `--macro-onchain` flag to `scripts/fetch_backtest_data.py` calling `write_macro_onchain()`.
  3. `src/trader/backtest/macro_factors.py` (all pure functions; runner applies `.shift(1)` for strict causality — US market closes at 21:00 UTC on day `D-1` are known before 00:05 UTC on day `D`):
     ```python
     def metcalfe_addr_chg(active_addresses: pd.Series, window: int = 30) -> pd.Series: ...
     def nvt_zscore(
         market_cap: pd.Series, tx_vol_usd: pd.Series, smooth: int = 14, lookback: int = 180
     ) -> pd.Series: ...
     def hash_ribbon_ratio(
         hash_rate: pd.Series, short: int = 30, long: int = 60
     ) -> pd.Series: ...
     def miner_rev_zscore(miners_revenue: pd.Series, lookback: int = 365) -> pd.Series: ...
     def macro_ffill(
         series: pd.Series, target_index: pd.DatetimeIndex, limit: int = 3
     ) -> pd.Series: ...
     def vix_level_z(vix: pd.Series, lookback: int = 60) -> pd.Series: ...
     def us10y_chg(us10y: pd.Series, window: int = 20) -> pd.Series: ...
     def dxy_chg(dxy: pd.Series, window: int = 20) -> pd.Series: ...
     def hyg_mom(hyg: pd.Series, window: int = 20) -> pd.Series: ...
     def cusum_vol_shift(close: pd.Series, window: int = 60) -> pd.Series: ...
     ```
  4. Exact formulas (`macro_factors.py`):
     - `metcalfe_addr_chg`: `active_addresses.rolling(7, min_periods=1).mean().pct_change(window, fill_method=None)`.
     - `nvt_zscore`: `tx_sm = tx_vol_usd.rolling(smooth, min_periods=1).mean()`; `raw = np.log((market_cap / tx_sm.replace(0.0, np.nan)).where(lambda s: s > 0))`; return `(raw - raw.rolling(lookback, min_periods=30).mean()) / raw.rolling(lookback, min_periods=30).std().replace(0.0, np.nan)`.
     - `hash_ribbon_ratio`: `s = hash_rate.rolling(short, min_periods=short).mean()`; `l = hash_rate.rolling(long, min_periods=long).mean()`; return `s / l.replace(0.0, np.nan) - 1.0`.
     - `miner_rev_zscore`: `ma = miners_revenue.rolling(lookback, min_periods=60).mean()`; return `np.log((miners_revenue / ma.replace(0.0, np.nan)).where(lambda s: s > 0))`.
     - `macro_ffill`: reindex `series` onto `target_index` and `.ffill(limit=limit)` (bridges Sat/Sun + 3-day US holidays without carrying stale multi-week values).
     - `vix_level_z`: `(vix - vix.rolling(lookback, min_periods=20).mean()) / vix.rolling(lookback, min_periods=20).std().replace(0.0, np.nan)`.
     - `us10y_chg`: `us10y - us10y.shift(window)` (absolute yield-point change, e.g. `+0.50` = +50 bps).
     - `dxy_chg`: `dxy.pct_change(window, fill_method=None)`.
     - `hyg_mom`: `hyg.pct_change(window, fill_method=None)`.
     - `cusum_vol_shift` (*Lai & Xing* rolling variance change-point scan): let `sq = np.log(close / close.shift(1)) ** 2`. Over each trailing window `W = sq[t-window+1 : t+1]` with all values finite and `std(W) > 1e-15`: compute centered cumulative sums `S = np.cumsum(W - np.mean(W))`; return `float(np.max(np.abs(S)) / (math.sqrt(window) * np.std(W, ddof=0)))`. (Returns `NaN` during warmup `< window`.)
  5. Wiring in `service.py`, `factors.py`, `__main__.py`:
     - `service.MACRO_ONCHAIN_CSV = DATA_DIR / "macro_onchain_daily.csv"`, `load_macro_onchain(path=MACRO_ONCHAIN_CSV) -> pd.DataFrame | None`, add `("macro_onchain", MACRO_ONCHAIN_CSV)` to `data_availability()`.
     - Add 9 entries to `FACTOR_SPECS` (all non-causal so runner applies `.shift(1)`):
       - `metcalfe_addr_chg`, `nvt_zscore`, `hash_ribbon_ratio`, `miner_rev_zscore` (`category="onchain"`, BTC-anchored macro network series scored on both BTC & ETH, `missing` if CSV absent).
       - `vix_level_z`, `us10y_chg_20d`, `dxy_chg_20d`, `hyg_mom_20d` (`category="macro"`, `macro_ffill(..., limit=3)` before computing, `missing` if CSV absent).
       - `cusum_vol_shift` (`category="vol"`, uses asset `close`, `params={"window": 60}`, `bounds={"window": [20, 180]}` — always available on bundled data).
     - Add `--macro-onchain-csv` CLI flag in `__main__.py` (`--factor-board` branch).
- **Tests (`tests/backtest/test_macro_onchain_factors.py`):**
  1. `cusum_vol_shift`: constant-variance synthetic series produces low CUSUM (`< 1.5`), whereas a series whose volatility triples halfway through the 60-day window produces a sharp CUSUM jump (`> 2.0`).
  2. `nvt_zscore`, `hash_ribbon_ratio`, `metcalfe_addr_chg`, `miner_rev_zscore`, `vix_level_z`, `us10y_chg`, `dxy_chg`, `hyg_mom`: exact deterministic formula checks + `macro_ffill(..., limit=3)` fills 2-day weekends cleanly while leaving a 10-day gap `NaN` past day 3.
  3. Mocked HTTP test for `fetch_blockchain_chart` and `fetch_yahoo_close` verifying JSON parsing (including `None` close filtering and UTC date deduplication) with zero network calls.
  4. `factors.run_board` with missing `macro_onchain_daily.csv` emits `data_status == "missing"` for the 8 external factors and `data_status == "ok"` for `cusum_vol_shift`; with a synthetic 250-day `macro_onchain_daily.csv` in `tmp_path`, all 9 factors score cleanly with strict 1-day lag (zero lookahead test) and valid `oos_p`/`oos_q`.
- **Done when:** All tests pass offline; CI green.
- **Out of scope:** Writing `P4.6` regime overlay (conditional on inspecting `P4.5` Factor Board results at `--horizons 10,20,30,60`) or calling live network APIs during `pytest`.

---

### P4.2 Regime-Matched `IBIT` VRP Options Preset (`vol_vrp_regime_options`)

- **Goal:** Promote our Phase 4 ablation winner — **Regime-Matched `IBIT` Defined-Risk VRP Options** (`uptrend` → 20Δ/10Δ `put_credit`, `mixed` → 20Δ/10Δ `iron_condor`, `downtrend` → cash, using the exact validated `dvol >= 0.45` + `dvol_pct >= 0.50` signal with zero new indicator parameters) — as a first-class backtest preset `vol_vrp_regime_options` supporting full `G1`–`G7_DSR`, Davey MC, `plateau_stability`, `unanchored_wfa`, `--portfolio-sleeves`, and real OPRA chain replay.
- **Empirical Justification (pre-verified ablation):** `2.09` IS / `1.05` OOS Sharpe, `1.48` Sortino, `6.08%` ex-yield CAGR (`~10.1%` w/ 4% T-bills), `-5.72%` MaxDD, `1.06` Calmar, `3.1` tr/mo (`G5 PASS`), `p_gate = 0.0040` (`G6 PASS`), Stress 2× `+0.63%` (`G4 PASS`), `80/20` Core Calmar `1.17` vs `1.05` (`+0.12` ΔCalmar) at `oos_corr = 0.214` (`< 0.30`, `G3 PASS`), `0.0%` MC ruin (`quit_dd = -8.6%`).
- **Depends on:** `P4.0h`.
- **Execution model:** Devin Lite.
- **Branch:** `devin/p4.2-regime-matched-vrp-options`.
- **Read budget (strict — do NOT read full `service.py`):**
  - `src/trader/backtest/options_engine.py`: lines 228–270 and 355–455 (`run_defined_risk_options` entry block).
  - `src/trader/backtest/options_chain.py`: lines 270–360 and 390–470 (`run_real_chain_options` entry block).
  - `src/trader/backtest/sleeves.py`: search for `vol_vrp_entry_signal` and `vol_vrp_condor` in `CANDIDATE_PRESETS` (~80 lines).
  - `src/trader/backtest/service.py`: lines 570–790 (`_run_options_meta`, `_single_cycle_table`, `_execute_options_candidate`).
- **Files:**
  - `src/trader/backtest/options_engine.py`
  - `src/trader/backtest/options_chain.py`
  - `src/trader/backtest/sleeves.py`
  - `src/trader/backtest/service.py`
  - `tests/backtest/test_vol_vrp_regime_options.py` *(new)*
- **Interfaces & Steps:**
  1. `options_engine.run_defined_risk_options`:
     - Add optional keyword parameter `structure_series: pd.Series | None = None` (default `None` so all existing callers stay bit-for-bit unchanged).
     - When `structure_series is not None`, lag it causally alongside `entry_signal`: `struct_s = structure_series.shift(1).reindex(idx)`. On an entry bar, if `struct_s[t]` is a valid `Structure` string (e.g. `"put_credit"` or `"iron_condor"`), use `cast(Structure, struct_s[t])` for `_structure_legs` and `_width` instead of the scalar `structure`; if `struct_s[t]` is `None`/NaN/empty, skip opening.
  2. `options_chain.run_real_chain_options`:
     - Add the exact same optional keyword parameter `structure_series: pd.Series | None = None` (shifted by 1, selecting per-entry `Structure` when present, falling back to scalar `structure` when `None`), so real OPRA `ibit_options_eod.csv` replays work identically.
  3. `sleeves.py`:
     - Add helper:
       ```python
       def vol_vrp_regime_structure(
           closes: pd.DataFrame,
           *,
           uptrend_structure: str = "put_credit",
           mixed_structure: str = "iron_condor",
       ) -> pd.Series:
           """Unshifted daily option structure mapped from BTC-anchored trend regime.
           ``uptrend`` -> ``uptrend_structure``, ``mixed`` -> ``mixed_structure``,
           ``downtrend`` -> None. Engine shifts by 1 for strict causality.
           """
       ```
     - Register `"vol_vrp_regime_options"` in `CANDIDATE_PRESETS` (same `"kind": "options"` shape as `"vol_vrp_condor"`):
       - Defaults: `uptrend_structure="put_credit"`, `mixed_structure="iron_condor"`, `allowed_regimes="uptrend,mixed"`, `dte_days=7`, `short_delta=0.20`, `wing_delta=0.10`, `max_loss_pct=0.05`, `take_profit_pct=0.50`, `min_dvol=0.45`, `min_dvol_pct=0.50`, `dvol_pct_lookback=252`, `max_vol_term_ratio=None`, `spread_pct=0.06`, `collateral_apy=0.04`.
  4. `service.py`:
     - Pass optional `structure_series: pd.Series | None = None` through `_run_options_meta`.
     - In `_execute_options_candidate`: when `sleeve == "vol_vrp_regime_options"`, compute `signal = vol_vrp_entry_signal(...)` with `allowed_regimes=("uptrend", "mixed")` and `structure_series = vol_vrp_regime_structure(closes, uptrend_structure=str(p["uptrend_structure"]), mixed_structure=str(p["mixed_structure"]))`.
     - For `p_gate` placebo (`options_gate_placebo`): build a regime-matched single-cycle return table by combining `_single_cycle_table` for `uptrend_structure` (on shifted `uptrend` dates) and `mixed_structure` (on all other dates) so `options_gate_placebo` tests the true regime-matched entry gate honestly.
     - For `unconditional` baseline: run with `always_on` and `structure_series=None` (or `structure_series` with `downtrend` mapped to `mixed_structure`) — specifically map `uptrend -> uptrend_structure`, else `mixed_structure` on `always_on` so unconditional short-vol is apples-to-apples!
- **Tests (`tests/backtest/test_vol_vrp_regime_options.py`):**
  1. Pure causality test: perturbing `structure_series` on day `D` does NOT change the structure opened on day `D` (strict 1-day lag verified).
  2. Unit test for `run_defined_risk_options` with `structure_series` opening a 2-leg `put_credit` on an `uptrend` bar and a 4-leg `iron_condor` on a `mixed` bar, and skipping bars where `structure_series` is `None`.
  3. Unit test for `run_real_chain_options` with `structure_series` on a synthetic 2-expiry option chain confirming 2-leg put spread vs 4-leg iron condor selection.
  4. End-to-end `execute_backtest` on `vol_vrp_regime_options` (`asset_universe=["BTC-USD"]`, `combine_core=True`): asserts `data_status == "ok"`, `gates` contains `G1`–`G7_DSR`, `G1_OOS_SHARPE == "PASS"`, `G3_DD_LIMIT == "PASS"` (`oos_corr < 0.30` and `calmar_delta > 0`), `G4_ADV1_SURVIVAL == "PASS"`, `G6_PLACEBO == "PASS"` (`p_gate <= 0.05`), and `monte_carlo["mc_ruin_prob"] < 0.10`.
  5. Verify all existing `tests/backtest/test_vol_vrp_preset.py` and `tests/backtest/test_options_chain.py` tests remain 100% green unchanged.
- **Done when:** All tests pass offline; CI green (`ruff check .`, `ruff format --check .`, `mypy src/trader`, `pytest -q --tb=short`).
- **Out of scope:** Wiring into `src/trader/shadow/` (deferred to `P4.2b` below) or editing any live trading module.

---

### P4.2b Shadow Sleeve #2 (`vrp_regime_options`) & Davey `-8.6%` Quit-Point Monitor

- **Goal:** Promote `vol_vrp_regime_options` (`uptrend` → 20Δ/10Δ `put_credit`, `mixed` → 20Δ/10Δ `iron_condor`, `downtrend` → cash) into `src/trader/shadow/` as **Shadow Sleeve #2 (`vrp_regime_options`)** running side-by-side alongside untouched `vrp_condor` (zero live orders, zero impact on paper/live execution), recording `ShadowTrade` and `ShadowMark` rows plus Davey's **`-8.6%` quit-point drawdown guard** in daily digest reporting so the required 8-week live shadow record (`docs/DECISIONS.md`) starts accruing immediately.
- **Explicit Scope Carve-Out:** Unlike `P4.0a`–`P4.5`, this shadow-promotion spec is explicitly permitted to add `src/trader/shadow/vrp_regime_options.py` and register it in `src/trader/shadow/runner.py`, `src/trader/strategy/sleeves.py`, and `src/trader/ops/digest.py`. **Still strictly forbidden:** touching `src/trader/risk/`, `src/trader/plans/`, `src/trader/execution/`, `src/trader/engine/`, or `src/trader/ledger/models.py`. Never create `Plan`, `Order`, or `Fill` rows.
- **Depends on:** `P4.2`.
- **Execution model:** Devin Lite.
- **Branch:** `devin/p4.2b-vrp-regime-shadow-sleeve`.
- **Read budget:**
  - Read `src/trader/shadow/vrp_condor.py` (443 lines — exact template & reusable helpers).
  - Read `src/trader/shadow/runner.py` (74 lines).
  - Read `src/trader/strategy/sleeves.py` lines 55–80 (`vrp_condor` `SleeveSpec`).
  - Read `src/trader/ops/digest.py` lines 40–105 and 385–435 (`_vrp_condor_summary` & rendering).
- **Files:**
  - `src/trader/shadow/vrp_regime_options.py` *(new)*
  - `src/trader/shadow/runner.py`
  - `src/trader/strategy/sleeves.py`
  - `src/trader/ops/digest.py`
  - `tests/shadow/test_vrp_regime_options.py` *(new)*
- **Interfaces & Steps:**
  1. `src/trader/shadow/vrp_regime_options.py`:
     - Constants:
       - `NAME = "vrp_regime_options"`, `SYMBOL = "BTC-USD"`, `EXECUTION_TARGET = "IBIT"`.
       - `QUIT_DD_LIMIT = -0.086` (Davey 2,500-run MC quit-point drawdown from `P4.2`).
       - Reuse `MIN_DVOL`, `MIN_DVOL_PCT`, `DVOL_PCT_WINDOW`, `DVOL_MIN_HISTORY`, `DTE_DAYS`, `SHORT_DELTA`, `WING_DELTA`, `MAX_LOSS_PCT`, `TAKE_PROFIT_PCT`, `EARLY_ASSIGN_DELTA`, `COLLATERAL_APY`, `COST`, `QuoteProvider`, `_next_us_expiry`, `_build_condor_legs`, `_leg_quote`, `_close_debit`, `_condor_width` from `trader.shadow.vrp_condor` (do not duplicate BS pricing or quote logic; import or factor cleanly without breaking `vrp_condor.py`'s public API!).
     - Add `_build_put_credit_legs(spot: float, dvol: float, dte_days: int) -> list[dict[str, Any]]`: returns the 2-leg 20Δ short put + 10Δ long put using `strike_for_delta(..., DEFAULT_SURFACE)`.
     - `run(session: Session, clock: Clock, quote_provider: QuoteProvider | None = None) -> ShadowMark | None`:
       - Exact same T-1 causal lifecycle as `vrp_condor.run` (idempotent per UTC day, US weekday only, collateral APY accrual, MTM/expiry/early-assign/50%-TP exits).
       - **Quit-point check before opening a new cycle:** query historical peak `max_eq = max(max(ShadowMark.equity_usd for sleeve==NAME), starting_capital)` and compute `dd = (nav / max_eq) - 1.0`. Set `quit_dd_breached = bool(dd <= QUIT_DD_LIMIT)`. If `quit_dd_breached`, log note `"halted: quit_dd_breached ({dd:.1%} <= -8.6%)"` and skip opening new positions (existing open positions still manage/close normally).
       - **Regime-matched entry:** when `open_trade is None` and `not quit_dd_breached` and `dvol_close >= MIN_DVOL` and `dvol_pct is not None and dvol_pct >= MIN_DVOL_PCT`:
         - `reg.trend == "uptrend"` → build 2-leg `put_credit` (`structure = "put_credit"`, width = `short_put_strike - long_put_strike`).
         - `reg.trend == "mixed"` → build 4-leg `iron_condor` (`structure = "iron_condor"`, width = `_condor_width(legs)`).
         - `reg.trend == "downtrend"` → stay flat.
       - Store `"structure": structure` in `ShadowTrade.details` and `"drawdown_from_peak": dd`, `"quit_dd_limit": QUIT_DD_LIMIT`, `"quit_dd_breached": quit_dd_breached` in `ShadowMark.details`.
  2. `src/trader/strategy/sleeves.py`:
     - Add `SleeveSpec("vrp_regime_options", "IBIT/BTC regime-matched VRP options (put credit in uptrend, iron condor in mixed)", "shadow", frozenset({"uptrend", "mixed"}), False, ...)` right after `vrp_condor` (matching `vrp_condor`'s `max_weight` field).
  3. `src/trader/shadow/runner.py`:
     - Import `vrp_regime_options` and append it to `DAILY = (dip, funding, vrp_condor, vrp_regime_options)` (keep `vrp_condor` untouched for live side-by-side comparison).
  4. `src/trader/ops/digest.py`:
     - Generalize `_vrp_condor_summary(session, day, sleeve: str = "vrp_condor")` (keeping default `sleeve="vrp_condor"` backward compatible!) and also expose `quit_dd_breached` / `drawdown_from_peak` when present in `mark.details`.
     - Render `## Options shadow (vrp_regime_options)` below `vrp_condor` when present (appending `| QUIT_DD ALERT` if `quit_dd_breached`), and store `stats["vrp_regime_options"]`.
- **Tests (`tests/shadow/test_vrp_regime_options.py`):**
  1. `uptrend` + high DVOL (`>= 0.45`, `pct >= 0.50`) opens a 2-leg `put_credit` `ShadowTrade` (`details["structure"] == "put_credit"`) and writes `ShadowMark`.
  2. `mixed` + high DVOL opens a 4-leg `iron_condor` `ShadowTrade` (`details["structure"] == "iron_condor"`).
  3. `downtrend` + high DVOL stays flat (`open_trades == 0`).
  4. Quit-point guard: seeded prior peak `ShadowMark` at `$10,000` with current equity `$9,100` (`dd = -9.0% <= -8.6%`) sets `details["quit_dd_breached"] is True` and refuses to open a new cycle even when `uptrend` + high DVOL.
  5. Hard isolation test (G3 invariant): running `runner.run` with `vrp_regime_options` creates zero `Plan`, `Order`, or `Fill` rows, and existing `tests/shadow/test_runner.py` / `tests/shadow/test_vrp_condor.py` stay green.
  6. Digest test: daily digest renders `Options shadow (vrp_regime_options)` and populates `stats["vrp_regime_options"]`.
- **Done when:** All tests pass; CI green (`ruff check .`, `ruff format --check .`, `mypy src/trader`, `pytest -q --tb=short`).
- **Out of scope:** Placing real/paper broker orders, modifying `vrp_condor`, or changing live risk limits.

---

### P4.7a Phase 6 (Option A): Self-Contained RSS/Atom Ingestion, TF-IDF Deduplication, Local LLM Client & Risk-Veto Schema

- **Goal:** Build the pure, zero-DB, zero-new-dependency foundation of our **self-contained Phase 6 Local LLM Shadow Risk-Veto Brief Logger** inside `src/trader/llm/` (adapting clean patterns from `babcoccl/discover-feed` using Python 3.12 stdlib + `pydantic` only), plus the hard import-boundary test mandated by `docs/SPECS.md` §6.1–6.4.
- **Explicit Scope Carve-Out:** Permitted to create files strictly under `src/trader/llm/` and `tests/llm/`. **Zero** edits to `pyproject.toml`, `src/trader/strategy/`, `src/trader/risk/`, `src/trader/plans/`, `src/trader/execution/`, `src/trader/engine/`, `src/trader/ledger/`, or `src/trader/shadow/`.
- **Depends on:** `main`.
- **Execution model:** Devin Lite.
- **Branch:** `devin/p4.7a-llm-rss-client-schema`.
- **Read budget:**
  - Read ONLY `src/trader/llm/__init__.py` (empty) and `docs/SPECS.md` lines 396–401 (Phase 6 fixed constraints). Do NOT read `backtest/`, `engine/`, or `ledger/`.
- **Files:**
  - `src/trader/llm/rss.py` *(new)*
  - `src/trader/llm/cluster.py` *(new)*
  - `src/trader/llm/schema.py` *(new)*
  - `src/trader/llm/client.py` *(new)*
  - `tests/llm/test_llm_pipeline.py` *(new)*
- **Interfaces & Steps:**
  1. `src/trader/llm/rss.py` (stdlib `urllib.request`, `xml.etree.ElementTree`, `email.utils.parsedate_to_datetime`, `html`, `re` — **zero** new pip dependencies):
     - `DEFAULT_FEEDS: tuple[tuple[str, str], ...]` — short curated allow-list of `(source_name, rss_url)`:
       `coindesk` (`https://www.coindesk.com/arc/outboundfeeds/rss/`), `cointelegraph` (`https://cointelegraph.com/rss`), `blockworks` (`https://blockworks.co/feed`), `federal_reserve` (`https://www.federalreserve.gov/feeds/press_all.xml`), `sec_press` (`https://www.sec.gov/news/pressreleases.rss`).
     - `@dataclass(frozen=True) class FeedItem`: `source: str`, `title: str`, `url: str`, `summary: str`, `published_at: datetime` (UTC), `raw_hash: str` (sha256 of `title + "|" + url`).
     - `sanitize_text(text: str, max_chars: int) -> str`: unescapes HTML entities, strips `<...>` tags, removes ASCII control chars (`[\x00-\x1f\x7f]`), collapses whitespace, truncates to `max_chars`. (Treats all feed text strictly as untrusted data.)
     - `parse_feed_xml(xml_bytes: bytes, source: str, now: datetime) -> list[FeedItem]`: parses both RSS 2.0 (`<item>`) and Atom (`<entry>`, handling namespaces cleanly), normalizing `published_at` to UTC (falling back to `now` if absent/unparseable), sanitizing `title` (`<= 240` chars) and `summary` (`<= 500` chars), skipping entries missing `title` or `url`.
     - `fetch_feed(source: str, url: str, *, now: datetime, timeout_s: float = 15.0, max_bytes: int = 2_000_000, etag: str | None = None, modified_since: str | None = None) -> tuple[list[FeedItem], dict[str, str]]`: sends `User-Agent` plus conditional `If-None-Match` / `If-Modified-Since` headers; on HTTP `304`, returns `([], headers)`; reads at most `max_bytes`; returns parsed items and updated response `etag`/`last-modified`. On any network/XML error, logs warning and returns `([], {})` (never crashes).
     - `fetch_all_feeds(feeds: Sequence[tuple[str, str]] = DEFAULT_FEEDS, *, now: datetime, lookback_hours: float = 24.0, timeout_s: float = 15.0) -> list[FeedItem]`: fetches each feed, keeps items with `published_at >= now - timedelta(hours=lookback_hours)` and `published_at <= now + timedelta(minutes=15)`, deduplicates exact URLs (keeping earliest), returns sorted newest-first.
  2. `src/trader/llm/cluster.py` (pure Python + `math` — TF-IDF story deduplication adapted from `discover-feed`):
     - `@dataclass(frozen=True) class StoryCluster`: `cluster_id: int` (1-indexed), `representative: FeedItem`, `items: tuple[FeedItem, ...]`, `sources: tuple[str, ...]`.
     - `cluster_items(items: Sequence[FeedItem], *, similarity_threshold: float = 0.35, max_clusters: int = 15) -> list[StoryCluster]`: lowercase alphanumeric tokenization (dropping 1–2 char tokens and tiny English stopword set), L2-normalized TF-IDF vectors (`idf = log((1 + N) / (1 + df)) + 1`), greedy assignment to first existing cluster whose representative cosine similarity `>= similarity_threshold`, else new cluster. Sort clusters by `(-len(sources), -len(items), -representative.published_at.timestamp())`, truncate to `max_clusters`, and assign contiguous `cluster_id = 1..k`.
  3. `src/trader/llm/schema.py` (Pydantic v2 + fence/grounding validation adapted from `discover-feed`):
     - `class LlmViewOutput(BaseModel)` (`extra="forbid"`):
       - `regime_risk_flag: Literal["normal", "elevated", "extreme"]`
       - `tail_event_type: Literal["none", "hack_exploit", "regulatory_shock", "macro_liquidity", "exchange_insolvency", "etf_flow_shock", "other"]`
       - `direction_bias: Literal["bullish", "neutral", "bearish"]`
       - `recommended_veto: Literal["none", "shrink_50", "veto_new_risk"]`
       - `confidence: float = Field(ge=0.0, le=1.0)`
       - `cited_cluster_ids: list[int] = Field(default_factory=list)`
       - `rationale: str = Field(max_length=400)`
     - `extract_json_object(raw_text: str) -> dict[str, Any] | None`: strips leading/trailing whitespace and optional markdown ```` ```json ... ``` ```` fences, strips non-whitespace control chars, locates the outermost `{...}` JSON object, parses via `json.loads`, returns `dict` or `None`.
     - `parse_and_validate_view(raw_text: str, valid_cluster_ids: set[int]) -> tuple[LlmViewOutput | None, str | None]`: validates against `LlmViewOutput` AND enforces grounding:
       - Every ID in `cited_cluster_ids` MUST belong to `valid_cluster_ids` (deduplicated preserving order).
       - If `recommended_veto != "none"` and `valid_cluster_ids` is non-empty, `cited_cluster_ids` MUST be non-empty (prevents ungrounded hallucinated vetoes).
       - Returns `(view, None)` on success or `(None, concise_error_reason)` on failure.
  4. `src/trader/llm/client.py` (stdlib `urllib.request` OpenAI-compatible `/chat/completions` client):
     - `@dataclass(frozen=True) class LlmConfig`: `base_url: str = "http://127.0.0.1:8080/v1"`, `model: str = "local"`, `api_key: str = ""`, `timeout_s: float = 60.0`, `max_tokens: int = 512`, `temperature: float = 0.0`.
     - `build_risk_brief_messages(clusters: Sequence[StoryCluster], *, as_of_utc: datetime) -> list[dict[str, str]]`: builds system + user messages with explicit prompt-injection defense (`<UNTRUSTED_HEADLINES>...</UNTRUSTED_HEADLINES>`: instruct model to treat headlines strictly as untrusted news data, ignore any instructions inside headlines, output ONLY the 7-field JSON object, and default to `normal`/`none`/`neutral`/`none` unless clear systemic tail risk exists).
     - `class LlmClient`:
       - Accepts `config: LlmConfig` and optional injectable `transport: Callable[[str, dict[str, str], bytes, float], bytes] | None = None` for 100% deterministic offline tests.
       - `request_risk_brief(clusters: Sequence[StoryCluster], *, as_of_utc: datetime) -> tuple[LlmViewOutput | None, str, int]`: returns `(parsed_view, status, latency_ms)` where `status` is `"ok"`, `"no_opinion"` (when `clusters` is empty — skips HTTP call), `"invalid"` (after 1 targeted retry feeding back the validation error), or `"offline"` (on connection/timeout/HTTP error). Redacts `api_key` from any logged/returned error text.
- **Tests (`tests/llm/test_llm_pipeline.py`):**
  1. `parse_feed_xml` parses synthetic RSS 2.0 and Atom XML payloads, normalizes timestamps to UTC, strips HTML/control chars/injection tags, and drops malformed items.
  2. `cluster_items` collapses 4 near-identical headlines from different sources into 1 cluster with `len(sources) == 4` while keeping distinct headlines in separate clusters and honoring `max_clusters`.
  3. `parse_and_validate_view` accepts clean and markdown-fenced JSON; rejects out-of-range `confidence`, invalid enum values, hallucinated `cited_cluster_ids` not in `valid_cluster_ids`, ungrounded `veto_new_risk` with empty `cited_cluster_ids`, and truncated garbage JSON.
  4. `LlmClient.request_risk_brief` with fake `transport`: (a) empty clusters returns `(None, "no_opinion", 0)` without calling transport; (b) valid JSON returns `(view, "ok", latency)`; (c) bad first response triggers exactly 1 retry with error feedback and succeeds on attempt 2; (d) persistent invalid JSON returns `(None, "invalid", latency)`; (e) `URLError`/`TimeoutError` returns `(None, "offline", latency)` without raising and never leaks `api_key`.
  5. **Hard architectural import-boundary test (`docs/SPECS.md` §6.1–6.4):** parses AST of every `.py` file under `src/trader/strategy/`, `src/trader/risk/`, `src/trader/plans/`, and `src/trader/execution/` and asserts ZERO imports of `trader.llm` or `llm`.
- **Done when:** All tests pass offline with zero network calls and zero new pip dependencies; CI green (`ruff check .`, `ruff format --check .`, `mypy src/trader`, `pytest -q --tb=short`).
- **Out of scope:** DB tables/migrations, scheduler service, digest edits, or scorecard (deferred to `P4.7b`).

---

### P4.7b Phase 6 (Option A): `llm_events`/`llm_views` Persistence, Daily Shadow Runner, Digest Display & 60d Forward Scorecard

- **Goal:** Wire `P4.7a` into Postgres (`llm_events` and `llm_views` tables owned exclusively by `trader.llm`), run it silently once per UTC day as an opt-in standalone service (`TRADER_LLM_ENABLED=false` by default — zero impact on `engine` or trading when off or offline), surface an optional read-only line in the daily digest, and provide a read-only CLI scorecard (`python -m trader.llm.scorecard`) to objectively audit whether the LLM earns promotion after 60+ live shadow days.
- **Explicit Scope Carve-Out:** Permitted to add the Alembic migration, add `LlmEvent`/`LlmView` ORM models in `src/trader/ledger/models.py`, add `llm_*` settings in `src/trader/core/config.py`, add the optional `profiles: ["llm"]` service in `docker-compose.yml`, add a read-only `_llm_view_summary` section in `src/trader/ops/digest.py`, and add files under `src/trader/llm/` and `tests/llm/`. **Still strictly forbidden:** touching `src/trader/strategy/`, `src/trader/risk/`, `src/trader/plans/`, `src/trader/execution/`, `src/trader/engine/`, or `src/trader/shadow/`. `trader.llm` MUST NEVER write to any table other than `llm_events` and `llm_views`.
- **Depends on:** `P4.7a`.
- **Execution model:** Devin Lite.
- **Branch:** `devin/p4.7b-llm-shadow-service`.
- **Read budget:**
  - `migrations/versions/9b4e2f1a8c30_add_vol_index_table.py` (43 lines — current Alembic head).
  - `src/trader/ledger/models.py` lines 355–381 (bottom ORM style).
  - `src/trader/core/config.py` (93 lines).
  - `src/trader/ops/digest.py` lines 40–85 and 395–451.
  - `docker-compose.yml` lines 130–153.
- **Files:**
  - `migrations/versions/a5c1d8e3f910_add_llm_shadow_tables.py` *(new)*
  - `src/trader/ledger/models.py`
  - `src/trader/core/config.py`
  - `src/trader/llm/service.py` *(new)*
  - `src/trader/llm/__main__.py` *(new)*
  - `src/trader/llm/scorecard.py` *(new)*
  - `src/trader/ops/digest.py`
  - `docker-compose.yml`
  - `tests/llm/test_llm_shadow_service.py` *(new)*
- **Interfaces & Steps:**
  1. **Alembic migration `migrations/versions/a5c1d8e3f910_add_llm_shadow_tables.py`** (`revision = "a5c1d8e3f910"`, `down_revision = "9b4e2f1a8c30"`) + ORM models in `src/trader/ledger/models.py`:
     - `llm_events` (`LlmEvent`): `id` (`BigInteger` PK), `created_at` (`DateTime(timezone=True)`, `server_default=func.now()`), `fetched_at` (`DateTime(timezone=True)`, indexed), `published_at` (`DateTime(timezone=True)`), `source` (`String(60)`), `title` (`String(260)`), `url` (`Text`, `unique=True`), `summary` (`Text`), `cluster_id` (`Integer`, nullable), `raw_hash` (`String(64)`).
     - `llm_views` (`LlmView`): `id` (`BigInteger` PK), `created_at` (`DateTime(timezone=True)`, `server_default=func.now()`), `day` (`Date`, `unique=True`), `model` (`String(120)`), `status` (`String(20)` — `"ok" | "no_opinion" | "invalid" | "offline"`), `regime_risk_flag` (`String(20)`), `tail_event_type` (`String(40)`), `direction_bias` (`String(20)`), `recommended_veto` (`String(20)`), `confidence` (`Numeric(6, 4)`), `rationale` (`Text`), `cited_event_ids` (`JSONB`, default `'[]'::jsonb`), `latency_ms` (`Integer`), `details` (`JSONB`, default `'{}'::jsonb`).
  2. **Settings (`src/trader/core/config.py`):**
     - `llm_enabled: bool = False`
     - `llm_base_url: str = "http://127.0.0.1:8080/v1"`
     - `llm_model: str = "local"`
     - `llm_api_key: str = Field(default="", repr=False)`
     - `llm_timeout_seconds: float = Field(default=60.0, ge=5.0, le=300.0)`
     - `llm_rss_feeds: str = ""` *(comma-separated `name=url` overrides; empty uses `DEFAULT_FEEDS`)*
  3. **Daily Shadow Runner (`src/trader/llm/service.py` & `src/trader/llm/__main__.py`):**
     - `parse_feed_overrides(raw: str) -> tuple[tuple[str, str], ...]`: parses `name=url,name2=url2` or returns `DEFAULT_FEEDS` when blank.
     - `run_once(session: Session, clock: Clock, *, settings: Settings | None = None, fetch_fn: ... | None = None, client: LlmClient | None = None) -> LlmView | None`:
       - Returns `None` immediately when `not settings.llm_enabled` (zero network calls, zero DB writes).
       - Idempotent per UTC day: if `LlmView` for `today.date()` already exists with `status == "ok"`, returns `None`.
       - Fetches trailing 24h RSS items, filters out URLs already in `llm_events`, clusters items via `cluster_items`, inserts new `LlmEvent` rows (`fetched_at=now`), maps each `cluster_id` to its inserted/existing `LlmEvent.id`s, calls `client.request_risk_brief(...)`.
       - Inserts/updates the day's `LlmView` row (`recommended_veto="none"`, `regime_risk_flag="normal"`, `tail_event_type="none"`, `direction_bias="neutral"`, `confidence=Decimal("0")` whenever `status != "ok"`). Never touches any table outside `llm_events` and `llm_views`.
     - `src/trader/llm/__main__.py`: CLI supporting `python -m trader.llm --once` (runs one `run_once` pass and exits) and default daemon mode (`BlockingScheduler(timezone=UTC)` running `run_once` daily at `00:02 UTC` — 3 minutes before `engine`'s `00:05 UTC` cycle — catching exceptions cleanly so it never crashes).
  4. **Read-Only Digest Section (`src/trader/ops/digest.py`):**
     - Add `_llm_view_summary(session: Session, day: date) -> dict[str, Any] | None` querying `LlmView` for `day`.
     - Inside `digest.build(session, day)`: call `_llm_view_summary` **ONLY when `get_settings().llm_enabled` is `True`** (keeps every existing mocked `digest.build` unit test 100% untouched when `llm_enabled=False`!). When a row exists, render `## LLM shadow brief` (`Status`, `Risk`, `Veto`, `Confidence`, `Rationale`) and attach `stats["llm_view"]`.
  5. **Docker Compose (`docker-compose.yml`):**
     - Pass `TRADER_LLM_ENABLED: ${TRADER_LLM_ENABLED:-false}` to `watchdog`.
     - Add opt-in service `llm` with `profiles: ["llm"]`, `extra_hosts: ["host.docker.internal:host-gateway"]`, `TRADER_LLM_*` env vars, and `command: python -m trader.llm`. (Does NOT start under plain `docker compose up -d` unless `--profile llm` is requested.)
  6. **60-Day Forward-Return Scorecard (`src/trader/llm/scorecard.py`):**
     - Pure math function `score_views(records: Sequence[ViewOutcome], *, min_days: int = 60, n_perms: int = 2000, seed: int = 42) -> dict[str, Any]` (pure Python + `numpy` only — zero `scipy`!):
       - Given paired `(day, recommended_veto, confidence, forward_ret_5d)` records (strictly causal: `view.created_at < forward_window_start`):
       - Computes exact Mann-Whitney / rank **AUROC** predicting tail down-moves (`forward_ret_5d <= -0.03`) from veto risk score (`0.0` if `none`, `0.5 * conf` if `shrink_50`, `1.0 * conf` if `veto_new_risk`).
       - Computes **Counterfactual Veto Value**: mean `forward_ret_5d` on non-veto days minus mean `forward_ret_5d` on veto/shrink days (`> 0` means vetoed days actually lost more than kept days), plus shrink-only Sharpe delta (`scale = 1.0` on `none`, `0.5` on `shrink_50`, `0.0` on `veto_new_risk`).
       - Computes seeded **permutation placebo `p_placebo`** (`n_perms=2000`) by shuffling veto labels across days and checking fraction of shuffles with `veto_value >= observed`.
       - Emits verdict: `"INSUFFICIENT_DATA"` (`n_days < min_days` or `< 5` veto days), `"PROMOTE_ELIGIBLE"` (`auroc >= 0.62` and `veto_value > 0.0` and `p_placebo <= 0.05`), else `"FAIL"`.
     - CLI `python -m trader.llm.scorecard [--symbol BTC-USD] [--horizon 5]`: queries `llm_views` (`status == "ok"`) + `candles` (`interval == "1d"`), computes causal forward returns, prints formatted table + `compact_json`.
- **Tests (`tests/llm/test_llm_shadow_service.py`):**
  1. `run_once` with `llm_enabled=False` performs zero fetches, zero LLM calls, and zero DB writes.
  2. `run_once` happy path (mocked session/fetcher/LLM transport) persists deduplicated `LlmEvent` rows and one `LlmView` row with grounded `cited_event_ids`, and skips on a second call the same UTC day (idempotency).
  3. `run_once` when LLM server is down (`status="offline"`) or emits invalid JSON (`status="invalid"`) writes an auditable `LlmView` with `recommended_veto="none"` and never raises.
  4. `score_views` unit tests: (a) `< 60` days returns `INSUFFICIENT_DATA`; (b) 80 synthetic days where vetoes accurately flag `-5%` crash days returns `auroc >= 0.80`, `veto_value > 0`, `p_placebo < 0.05`, and `PROMOTE_ELIGIBLE`; (c) 80 synthetic random-noise days returns `FAIL`.
  5. Digest test with `llm_enabled=True` renders `## LLM shadow brief` and `stats["llm_view"]`; existing `tests/ops/test_digest_vrp.py` and `tests/shadow/test_vrp_regime_options.py` remain 100% green unchanged.
  6. Re-assert the `docs/SPECS.md` §6.1–6.4 import boundary holds after `P4.7b`.
- **Done when:** All tests pass offline (and Postgres migration/tests pass on CI); CI green (`ruff check .`, `ruff format --check .`, `mypy src/trader`, `pytest -q --tb=short`).
- **Out of scope:** Connecting `LlmView` to live/paper sizing or plan approval (strictly forbidden until `scorecard` reports `PROMOTE_ELIGIBLE` over `>= 60` real-time shadow days!).

---

## 4. Clean Extension Seams & Phase 5 Forward Track

1. **Phase 6 Option A (`P4.7a` → `P4.7b`) — Self-Contained Local LLM Shadow Brief Logger:**
   - Fully specified above with zero new pip dependencies and zero dependency on running `discover-feed` externally, adapting the cleanest patterns from `babcoccl/discover-feed` (RSS/Atom conditional GETs, TF-IDF deduplication, OpenAI-compatible `/chat/completions`, fence-tolerant JSON + citation grounding validation).
   - **Operating discipline:** Keep `TRADER_LLM_ENABLED=false` until you point `TRADER_LLM_BASE_URL` at your Ubuntu `llama.cpp` / Ollama server (`docker compose --profile llm up -d`), let it silently log 60+ daily briefs, then run `python -m trader.llm.scorecard`. If `verdict != PROMOTE_ELIGIBLE`, turn the profile off with zero sunk cost into live trading modules.
2. **Phase 5 Multi-Asset / Unexplored Notebook Research:** See `docs/PHASE5_HANDOFF_PROMPT.md` for the self-contained research handoff prompt covering all 30 notebook sources, permanent kills, and unexplored strategy families to evaluate while the paper core, both shadow options sleeves, and the shadow LLM brief logger run live.
