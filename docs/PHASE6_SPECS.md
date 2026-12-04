# Phase 6: Local LLM & Historical News-Event Research — Per-Session Specifications

Written so that **Devin.ai (Lite model)** can execute **one small, atomic spec at a time** without making design choices, touching production code, or burning tokens scanning large files. Read `AGENTS.md`, `docs/SPECS.md` section A, and Section 0 below once, then **only** your assigned spec.

> **Gate-0-First Philosophy:** Before spending engineering or live-incubation cycles on Phase 6 production plumbing (`P4.7a` / `P4.7b` in `docs/PHASE4_SPECS.md`), **`P6.0`** builds a standalone, 100% leak-free historical news event-study script (`scripts/news_event_study.py`) that scores 5+ years of CoinDesk headlines (`2020–2025`) using **2019-vintage `ProsusAI/finbert`** (zero pretraining lookahead), **orthogonalizes** daily news scores against trailing BTC returns, `DVOL`, trend regime, and `P5.0` FOMC/CPI/NFP macro dates, and tests whether *pure unscheduled news surprise* predicts directional returns, forward volatility jumps, tail crashes, or conditional `vol_vrp_regime_options` cycle losses. Only if `P6.0` clears Gate 0 do we launch `P4.7a` → `P4.7b`.

---

## 0. Conventions, Zero-Regression Guardrails & Token-Saving Rules for Devin Sessions

Follow every rule in `AGENTS.md` and `docs/SPECS.md` section A, plus these Phase 6 Gate 0 rules:

1. **One spec, one branch, one PR:** Branch `devin/<spec-id>-<slug>` targeting `main` of `babcoccl/trader`. Stop after opening the PR; do not start the next spec.
2. **Hard live/shadow/core isolation (NEVER violate):**
   - For `P6.0`, **NEVER** edit any file under `src/trader/`, `migrations/`, `web/`, or `pyproject.toml`. Everything lives strictly in `scripts/news_event_study.py` and `tests/backtest/test_news_event_study.py`.
   - Never weaken live/paper approval requirements or the `35%` drawdown halt.
   - Never import `research/` from `src/`, never use real API keys, never place real orders, and never commit downloaded news CSVs or scored cache CSVs (`research/data/` is already gitignored).
3. **Zero new dependencies in `pyproject.toml`:**
   - Core script math & tests MUST run with **Python 3.12 stdlib + `numpy` + `pandas`** only (zero `scipy`, zero `statsmodels`, zero mandatory `torch`/`transformers`).
   - `torch` and `transformers` MUST be **lazy-imported only inside `score_headlines_finbert()`** when `--scorer finbert` is requested on the owner's GPU box, so CI (`pytest -q --tb=short`) and `--scorer lexicon` / `--scorer precomputed` run 100% offline without ML packages installed.
4. **Zero regressions:** `tests/backtest/test_baseline_regression.py` MUST stay 100% green unchanged.
5. **Files & Read budget rule:** Create or modify **only** the files listed under **Files** in your assigned spec. Respect each spec's **Read budget**.
6. **Token-efficiency discipline (for `caveman` / `ponytail` / `rtk`):**
   - Keep chat/status updates and PR prose terse (`caveman` style). **Never compress Python code, type annotations, formulas, docstrings, or test assertions.**
   - During development, iterate with targeted checks (`pytest tests/backtest/test_news_event_study.py -q --tb=short` + `ruff check scripts/news_event_study.py tests/backtest/test_news_event_study.py`), then run the full CI gate **once** before opening the PR.
   - If `rtk` (Rust Token Killer) is installed in the VM, prefix noisy shell checks with `rtk`.
7. **Full CI gate commands (document both forms in any docs/PRs):**
   - Linux / macOS: `ruff check . && ruff format --check . && mypy src/trader && pytest -q --tb=short`
   - Windows PowerShell: `ruff check .; ruff format --check .; mypy src/trader; pytest -q --tb=short`

---

## 1. Reusable One-Swap Devin Lite Session Prompt

Copy the block below into **Devin.ai (Lite model)** and replace **`P6.0`** in **one place** (`SPEC_ID`):

```text
SPEC_ID = P6.0

Implement ONLY spec `SPEC_ID` from `docs/PHASE6_SPECS.md` on branch `devin/<spec-id>-<slug>` (exact slug in `docs/PHASE6_SPECS.md` section 2) and open one PR to `main`.

Token-efficiency, zero-regression & model rules:
- Use terse `caveman` style for chat narration and PR summary ONLY. Never compress Python code, type hints, formulas, docstrings, or tests.
- Read ONLY `AGENTS.md`, `docs/PHASE6_SPECS.md` section 0, and your assigned `SPEC_ID` section — do NOT read other specs or unrelated modules.
- Obey the spec's "Read budget" line ranges (do not dump full 2,200-line files).
- Touch ONLY the files listed under "Files" in your spec. Never edit `pyproject.toml`, `src/trader/`, or committed data CSVs.
- Zero new pip dependencies (`torch`/`transformers` must be lazy-imported ONLY inside `score_headlines_finbert`).
- Zero regressions: `tests/backtest/test_baseline_regression.py` must stay 100% green unchanged.
- Iterate with targeted checks (`pytest tests/backtest/test_news_event_study.py -q --tb=short`), then run the full gate ONCE before opening the PR:
  - Linux/macOS: `ruff check . && ruff format --check . && mypy src/trader && pytest -q --tb=short`
  - PowerShell:  `ruff check .; ruff format --check .; mypy src/trader; pytest -q --tb=short`
- PR summary must include: what was built, how each "Done when" line was checked, and what is not done.
- If anything contradicts the codebase or is ambiguous, stop and ask instead of guessing.
```

---

## 2. Execution Sequence

```text
P6.0 (Phase 6 Gate 0: Leak-Free Residualized Historical News Event Study — scripts/news_event_study.py) [NEXT]
  │
  ├──► [IF P6.0 PASSES Gate 0] Proceed to P4.7a -> P4.7b in docs/PHASE4_SPECS.md (Self-Contained Local LLM Shadow Logger)
  │
  └──► [IF P6.0 FAILS Gate 0] Log permanent kill in docs/BACKTEST_HISTORY.md & skip Phase 6 engineering
```

| Spec | Branch Slug | Target Model | ~Scope | Depends On | Status |
|---|---|---|---|---|---|
| `P6.0` | `devin/p6.0-news-event-study-gate0` | Devin Lite | ~260 LOC script + ~180 LOC tests | `main` (`P5.0`) | Merged — **`FAIL_SKIP_PHASE6`** (229k headlines) |
| `P4.7a` | `devin/p4.7a-llm-rss-client-schema` | Devin Lite | See `docs/PHASE4_SPECS.md` | `P6.0` PASS | **Cancelled** (`P6.0` Gate 0 FAIL) |
| `P4.7b` | `devin/p4.7b-llm-shadow-service` | Devin Lite | See `docs/PHASE4_SPECS.md` | `P4.7a` | **Cancelled** (`P6.0` Gate 0 FAIL) |

---

## 3. Specifications

---

### P6.0 Phase 6 Gate 0: Leak-Free Residualized Historical News Event Study (`scripts/news_event_study.py`)

- **Goal:** Build a self-contained, reproducible offline research script `scripts/news_event_study.py` that ingests a timestamped historical crypto news CSV (default target: CoinDesk 2020–2025 `coindesk-crypto-news-2020-2025.csv`), scores headlines via 2019-vintage **`ProsusAI/finbert`** (lazy GPU/CPU import with disk cache) or a zero-dependency built-in lexicon fallback, **causally orthogonalizes** daily news features against trailing BTC returns, `DVOL`, trend regime, and `P5.0` scheduled FOMC/CPI/NFP macro dates, and runs three statistical tests (Directional IC + BH-FDR, Tail-Vol / Crash AUROC + permutation p-value, and Conditional `vol_vrp_regime_options` & `regime_composite` Veto Attribution + permutation p-value) to emit an objective `PASS_PROCEED_TO_P4.7A` vs `FAIL_SKIP_PHASE6` Gate 0 verdict.
- **Depends on:** `main` (`P5.0`).
- **Execution model:** Devin Lite.
- **Branch:** `devin/p6.0-news-event-study-gate0`.
- **Read budget (strict — do NOT read full `service.py` or `factors.py`):**
  - `src/trader/backtest/stats.py`: lines 1–50 and lines 200–225 (`benjamini_hochberg_fdr`).
  - `src/trader/backtest/service.py`: lines 44–76 (`FIXTURE`, `_load_fixture_ohlc`) and lines 288–355 (`load_vol_index`, `load_macro_events`).
  - `src/trader/backtest/sleeves.py`: lines 20–40 (`rules_on`, `regime_anchor`) and lines 272–322 (`vol_vrp_entry_signal`, `vol_vrp_regime_structure`).
  - `src/trader/backtest/surface_factors.py`: lines 160–185 (`macro_event_flag`).
  - `src/trader/backtest/options_engine.py`: lines 228–275 (`run_defined_risk_options` signature and `trades` return structure).
- **Files:**
  - `scripts/news_event_study.py` *(new)*
  - `tests/backtest/test_news_event_study.py` *(new)*
- **Interfaces & Exact Math (`scripts/news_event_study.py`):**
  1. **CSV Loading & Timestamp Hygiene (`load_news_csv`):**
     ```python
     def load_news_csv(
         path: Path,
         *,
         time_col: str | None = None,
         text_col: str | None = None,
     ) -> tuple[pd.DataFrame, bool]:
         """Return ``(df[published_at, text], is_date_only)`` sorted ascending UTC."""
     ```
     - Auto-detect `time_col` if `None` by case-insensitive match in order: `("published_at", "published_on", "date_time", "datetime", "timestamp", "time_unix", "date", "created_at")`.
     - Auto-detect `text_col` if `None` by case-insensitive match in order: `("title", "headline", "text", "summary", "content", "body")`. (If both `title` and `subtitle`/`summary` exist and `text_col is None`, prefer `title` so FinBERT stays well inside its 512-token limit and captures headline shock cleanly.)
     - Parse timestamps to UTC (`unit="s"` if numeric UNIX seconds `> 1e9`, `unit="ms"` if `> 1e12`, else `pd.to_datetime(..., utc=True, errors="coerce")`); drop rows with NaT or empty text; deduplicate exact `(published_at, text)`.
     - Detect `is_date_only`: `True` if `>= 98%` of timestamps have `hour == 0 and minute == 0 and second == 0`.
  2. **Headline Scoring (`score_headlines_lexicon`, `score_headlines_finbert`, caching):**
     - Each scorer takes `texts: Sequence[str]` and returns `pd.DataFrame` with columns `["sentiment", "prob_neg", "prob_pos"]` where `sentiment = prob_pos - prob_neg` in `[-1.0, 1.0]`.
     - `score_headlines_lexicon(texts)`: pure Python zero-dependency scorer using compact curated bearish/tail-risk (`hack`, `exploit`, `insolvency`, `bankrupt`, `halt`, `sec`, `sue`, `lawsuit`, `crash`, `plunge`, `collapse`, `depeg`, `fraud`, `liquidation`, `freeze`, `ban`, `crackdown`, `outflow`, `fomc`, `hawkish`) and bullish (`approve`, `approval`, `inflow`, `rally`, `surge`, `etf`, `adoption`, `breakout`, `bullish`, `record`, `launch`, `partnership`, `dovish`, `cut`) word sets: `neg_hits`, `pos_hits`, smooth `prob_neg = (neg_hits + 0.2) / (neg_hits + pos_hits + 1.0)`, `prob_pos = (pos_hits + 0.2) / (neg_hits + pos_hits + 1.0)`, `sentiment = prob_pos - prob_neg`.
     - `score_headlines_finbert(texts, *, model_name: str = "ProsusAI/finbert", batch_size: int = 256, device: str | None = None)`: **lazy-imports `torch` and `transformers`** inside the function (raises a clear `RuntimeError` with install instructions if missing). Auto-selects `"cuda"` if `torch.cuda.is_available()` else `"cpu"`, uses `torch.inference_mode()` + `fp16` autocast on CUDA, maps model `id2label` case-insensitively to `positive` and `negative` probabilities (`softmax`), returns `sentiment = prob_pos - prob_neg`, `prob_neg`, `prob_pos`.
     - Cache support: if `--cache-csv` exists and `--scorer precomputed` (or `--cache-csv` exists and `--force-rescore` is False), load cached `(published_at, sentiment, prob_neg, prob_pos)` directly without re-running the model; otherwise score and write `--cache-csv`.
  3. **Strict Point-in-Time Daily Aggregation (`aggregate_daily_news`):**
     ```python
     def aggregate_daily_news(
         scored_df: pd.DataFrame,
         *,
         cutoff_hour_utc: int = 23,
         cutoff_minute_utc: int = 55,
         is_date_only: bool = False,
     ) -> pd.DataFrame:
         """Aggregate article scores into decision-day features with zero lookahead."""
     ```
     - For each article timestamp `ts` (UTC):
       - If `is_date_only`: assign `decision_day = ts.normalize() + pd.Timedelta(days=1)` (conservative +1d lag so same-day post-crash news can never leak!).
       - Else: if `(ts.hour, ts.minute) <= (cutoff_hour_utc, cutoff_minute_utc)`, assign `decision_day = ts.normalize()`; else `decision_day = ts.normalize() + pd.Timedelta(days=1)`.
     - Group by `decision_day` (reindexed to full daily UTC calendar from min to max day) to produce **4 raw features** (indexed by `decision_day`; downstream tests apply `.shift(1)` so decision day `D` trades on day `D + 1`!):
       - `news_sent_mean`: mean `sentiment` (days with 0 articles = `NaN` for sentiment features).
       - `news_neg_share`: mean `(prob_neg >= 0.50)`.
       - `news_tail_neg_p10`: `10th` percentile of `sentiment` (most negative tail of the day's headlines).
       - `news_vol_shock_z`: `log_cnt = np.log1p(article_count.fillna(0.0))`; rolling 30d z-score `(log_cnt - roll_mean) / roll_std` (`min_periods=14`, zero-std → `NaN`).
  4. **Causal Market-State Orthogonalization (`causal_residualize`):**
     ```python
     def causal_residualize(
         feature: pd.Series,
         controls: pd.DataFrame,
         *,
         window: int = 252,
         min_periods: int = 90,
         ridge: float = 1e-6,
     ) -> tuple[pd.Series, float]:
         """Strictly causal rolling OLS residualization via NumPy ridge solve.

         At day ``t``, fits beta ONLY on trailing finite rows ``[max(0, t-window) : t]``
         (strictly excluding ``t``), then returns ``(resid_series, r_squared)``.
         """
     ```
     - Controls built strictly from day-`t` known state (BTC-USD closes via `_, _, _, closes = service._load_fixture_ohlc(str(service.FIXTURE))`, BTC DVOL via `service.load_vol_index()`, BTC trend regime via `sleeves.rules_on(sleeves.regime_anchor(closes)).map(regime.trend)` where `regime` is imported from `trader.strategy`, optional `macro_events.csv` via `surface_factors.macro_event_flag(..., pre_days=1, post_days=0)`):
       - `r_1d = np.log(close / close.shift(1))`
       - `r_5d = np.log(close / close.shift(5))`
       - `r_20d = np.log(close / close.shift(20))`
       - `dvol_close` (forward-filled up to 3d if needed, fallback dropped if missing)
       - `dvol_pct` (trailing 252d percentile rank, `min_periods=60`)
       - `is_uptrend = (regime == "uptrend").astype(float)`
       - `is_downtrend = (regime == "downtrend").astype(float)`
       - `is_macro_event` (`0.0`/`1.0`, included if `macro_events.csv` exists)
     - For each day `t`, add intercept column `1.0` to `X_win`, solve `(X_win.T @ X_win + ridge * I) beta = X_win.T @ y_win` with `np.linalg.solve`, compute `y_hat_t = float(x_t @ beta)` and `resid_t = y_t - y_hat_t`. Compute out-of-sample `r_squared = 1.0 - var(resid) / var(y)` over valid residual days (clipped to `[-1.0, 1.0]`).
     - Notice: for `news_neg_share` and `news_vol_shock_z`, higher = MORE risk; for `news_sent_mean` and `news_tail_neg_p10`, lower = MORE risk. Define canonical **risk-oriented residuals** (`risk_resid`) so positive always means **unexpectedly bearish/stressful news**:
       - `resid_neg_sent = -causal_residualize(news_sent_mean)`
       - `resid_neg_share = +causal_residualize(news_neg_share)`
       - `resid_tail_neg = -causal_residualize(news_tail_neg_p10)`
       - `resid_vol_shock = +causal_residualize(news_vol_shock_z)`
  5. **Statistical Tests & Evaluation (`evaluate_news_study` — Pure NumPy, Zero `scipy`):**
     - Split dates: **IS = `< oos_start`** (default `oos_start = "2024-01-01"`), **OOS = `>= oos_start`**. All residual signals are shifted by **+1 day** (`sig = risk_resid.shift(1)`) before comparing to day-`D` forward outcomes!
     - **Helper `spearman_ic_neff(x, y, horizon)`:** pure-NumPy rank correlation (`pd.Series.rank()`), `n_eff = n / max(1, horizon)`, `t_eff = ic * sqrt((n_eff - 2) / max(1e-12, 1 - ic**2))` (if `n_eff > 2`), two-sided normal `p = 2 * (1 - NormalDist().cdf(abs(t_eff)))`. Apply `stats.benjamini_hochberg_fdr` across all rows within each test family!
     - **Helper `auroc_and_perm_p(scores, binary_labels, *, n_perms=2000, seed=42)`:** exact Mann-Whitney rank AUROC (`(sum_pos_ranks - n_pos*(n_pos+1)/2) / (n_pos * n_neg)`), plus seeded permutation `p_perm = (1 + count(perm_auroc >= obs_auroc)) / (1 + n_perms)`.
     - **Test A — Directional Forward Return (`h in (1, 3, 5, 10)`):** `fwd_ret_h = close.shift(-h) / close - 1.0`. Score all 4 `risk_resid` features in IS and OOS (`oos_ic`, `oos_t_eff`, `oos_p`, `oos_q`, `same_sign`).
     - **Test B — Forward Volatility Jump & Left-Tail Crash (`h in (5, 7)`):**
       - `fwd_rv_jump_h`: forward `h`-day annualized realized vol minus trailing `h`-day realized vol → Spearman IC, `t_eff`, `oos_q`.
       - `tail_crash_5d`: `(fwd_ret_5d <= -0.05)` and `tail_crash_7d`: `(fwd_ret_7d <= -0.07)` → IS & OOS `auroc` + `p_perm` (`n_perms=2000`).
     - **Test C — Conditional Strategy Veto Attribution (The Real Money Test!):**
       - Re-run `vol_vrp_regime_options` (via `options_engine.run_defined_risk_options` using `sleeves.vol_vrp_entry_signal` + `sleeves.vol_vrp_regime_structure`, matching `P4.2` defaults) to get each trade's `entry_date` and `pnl_pct = pnl / entry_equity`.
       - For each `risk_resid` feature, compute its **strictly causal trailing z-score** (`z_t = (r_t - roll252_mean) / roll252_std`, lagged 1 day) and flag `veto = (z_lag >= z_thresh)` (default `z_thresh = 1.5`).
       - On OOS (and IS) option cycles overlapping the news range, compute:
         - `n_cycles`, `n_vetoed`
         - `mean_kept_bps`, `mean_vetoed_bps`, `veto_value_bps = mean_kept_bps - mean_vetoed_bps` (positive = vetoed cycles performed worse than kept cycles!)
         - Seeded 2,000-shuffle permutation `p_veto` shuffling the `veto` boolean across cycles (`(1 + count(perm_val >= obs_val)) / (1 + n_perms)`).
       - Also run the same conditional veto check on `regime_composite` active-long days (`uptrend` or `mixed`, forward 5d BTC return, `veto_value_bps` + `p_veto`).
  6. **Gate 0 Automated Verdict & CLI Output:**
     - Emit `"PASS_PROCEED_TO_P4.7A"` if ANY of the 4 residualized features passes at least ONE of:
       1. Test A (Directional) or Test B (Vol-Jump): `same_sign is True` and `oos_q <= 0.10`.
       2. Test B (Tail-Crash AUROC): `is_auroc > 0.52` and `oos_auroc >= 0.62` and `oos_p_perm <= 0.05`.
       3. Test C (Conditional VRP Options Veto): `is_veto_value_bps > 0` and `oos_veto_value_bps > 0` and `oos_n_vetoed >= 5` and `oos_p_veto <= 0.05`.
     - Otherwise emit `"FAIL_SKIP_PHASE6"`.
     - Print clean Markdown summary tables (Data Coverage & Control `R^2`, Test A, Test B, Test C, Final Gate 0 Verdict) plus `compact_json: {...}` (`json.dumps(..., allow_nan=False)`-safe).
     - CLI args: `--news-csv <path>` (required unless `--cache-csv` with `--scorer precomputed`), `--scorer {finbert,lexicon,precomputed}` (default `finbert`), `--cache-csv <path>` (optional), `--force-rescore`, `--time-col`, `--text-col`, `--model ProsusAI/finbert`, `--batch-size 256`, `--oos-start 2024-01-01`, `--z-thresh 1.5`, `--macro-events-csv <path>`, `--out-json <path>`.
- **Tests (`tests/backtest/test_news_event_study.py` — 100% offline, zero `torch`/`transformers`, zero network):**
  1. **Point-in-time cutoff & date-only safety test:** Verify an article at `2024-06-05 23:50 UTC` maps to `decision_day = 2024-06-05`, whereas `2024-06-05 23:58 UTC` rolls forward to `2024-06-06`; verify date-only CSV (`2024-06-05 00:00 UTC`) triggers `is_date_only == True` and maps conservatively to `decision_day = 2024-06-06`.
  2. **Causal residualization test (zero lookahead + orthogonalization):** Construct synthetic `S_t = 2.0 * r_1d_t + eps_t` where `eps_t` is independent noise; assert (a) `causal_residualize` recovers `r_squared > 0.50` and residual correlation with `r_1d` drops near `0.0`, and (b) mutating `S_t` and `controls` on day `T` has **zero** effect on `resid` for any day `< T` (and mutating day `T+1` has zero effect on day `T`).
  3. **AUROC & permutation placebo math test:** On synthetic perfect separation (`scores = [0.1]*50 + [0.9]*20`, `labels = [0]*50 + [1]*20`), assert `auroc == pytest.approx(1.0)` and `p_perm < 0.01`; on pure seeded noise, assert `0.35 <= auroc <= 0.65` and `p_perm > 0.05`.
  4. **End-to-end offline smoke test (`--scorer lexicon`):** Generate a synthetic 500-day news CSV in `tmp_path` overlapping bundled `btc_eth_daily.csv` + `vol_index_daily.csv` (`2023-06..2024-11`), run `evaluate_news_study` end-to-end, assert `verdict in ("PASS_PROCEED_TO_P4.7A", "FAIL_SKIP_PHASE6")`, all JSON outputs serialize cleanly with `allow_nan=False`, and cache round-trip (`--cache-csv` + `--scorer precomputed`) matches bit-for-bit.
  5. **Signal-recovery sanity test:** On synthetic data where an injected news spike strictly precedes `-8%` drops (unexplained by prior returns/vol), assert Test B tail-crash AUROC `>= 0.80` (`p_perm <= 0.05`) and verdict == `"PASS_PROCEED_TO_P4.7A"`.
  6. Confirm `tests/backtest/test_baseline_regression.py` stays 100% green unchanged.
- **Done when:** All tests pass offline without `torch`/`transformers` installed and without modifying `src/trader/` or `pyproject.toml`; CI gate green (both Unix & PowerShell).
- **Out of scope:** Installing `torch`/`transformers` into `pyproject.toml`, calling live Hugging Face endpoints during `pytest`, or implementing `P4.7a`/`P4.7b` (conditional on Gate 0 verdict).

---

## 4. How to Run `P6.0` (Phase 6 Gate 0) After PR Merge

### Step 1 — Ensure `macro_events.csv` Exists Locally (Optional but Recommended)
So the regression also controls for scheduled FOMC/CPI/NFP dates (`P5.0`):

- **Ubuntu Linux / macOS (`bash`):**
  ```bash
  python scripts/generate_macro_events.py
  ```
- **Windows PowerShell:**
  ```powershell
  python scripts/generate_macro_events.py
  ```

### Step 2 — Download Historical CoinDesk 2020–2025 Headlines (~240 MB, Gitignored)
Save into `research/data/` (already in `.gitignore` so it is never committed):

- **Ubuntu Linux / macOS (`bash`):**
  ```bash
  mkdir -p research/data
  curl -L -o research/data/coindesk_news_2020_2025.csv \
    "https://huggingface.co/datasets/maryamfakhari/crypto-news-coindesk-2020-2025/resolve/main/coindesk-crypto-news-2020-2025.csv"
  ```
- **Windows PowerShell:**
  ```powershell
  New-Item -ItemType Directory -Force -Path research\data | Out-Null
  Invoke-WebRequest -Uri "https://huggingface.co/datasets/maryamfakhari/crypto-news-coindesk-2020-2025/resolve/main/coindesk-crypto-news-2020-2025.csv" `
    -OutFile "research\data\coindesk_news_2020_2025.csv"
  ```

*(Alternative fallback dataset if desired: `edaschau/bitcoin_news` on Hugging Face exported to CSV and passed via `--news-csv`.)*

### Step 3 — Run Gate 0 With 2019-Vintage `ProsusAI/finbert` on Your Ubuntu 2× RTX 5060 Ti Box
Use a separate throwaway virtualenv (`.venv-nlp`) so `trader`'s production dependencies stay untouched:

- **Ubuntu Linux (`bash`, GPU-accelerated — ~1–2 minutes total):**
  ```bash
  python3 -m venv .venv-nlp
  source .venv-nlp/bin/activate
  pip install --upgrade pip
  pip install -e .
  pip install torch transformers safetensors

  # First run: GPU-scores all headlines once and caches scores to research/data/
  python scripts/news_event_study.py \
    --news-csv research/data/coindesk_news_2020_2025.csv \
    --scorer finbert \
    --model ProsusAI/finbert \
    --batch-size 256 \
    --cache-csv research/data/coindesk_finbert_scored.csv \
    --macro-events-csv src/trader/backtest/data/macro_events.csv \
    --out-json research/results_p6_gate0.json

  # Subsequent instant reruns (e.g. checking z-thresh sensitivity in <2 seconds):
  python scripts/news_event_study.py \
    --scorer precomputed \
    --cache-csv research/data/coindesk_finbert_scored.csv \
    --macro-events-csv src/trader/backtest/data/macro_events.csv \
    --z-thresh 1.25
  ```

- **Windows PowerShell (quick zero-GPU lexicon smoke test OR local GPU venv):**
  ```powershell
  # Instant zero-ML smoke test (validates CSV columns, timestamps, and control R^2):
  $env:PYTHONPATH = "src"
  python scripts/news_event_study.py `
    --news-csv research\data\coindesk_news_2020_2025.csv `
    --scorer lexicon `
    --macro-events-csv src\trader\backtest\data\macro_events.csv `
    --out-json research\results_p6_gate0_lexicon.json
  ```

### Step 4 — Interpret the Gate 0 Verdict
1. **Check `control_r_squared` first:** Tells you what fraction of daily crypto news sentiment is purely lagging price/DVOL (expect `15%–45%` — proving why orthogonalization was essential!).
2. **Check `verdict`:**
   - **`PASS_PROCEED_TO_P4.7A`:** Pure unscheduled news surprise cleared our strict out-of-sample BH-FDR or tail-vol/VRP veto permutation gate (`p <= 0.05` with matching IS sign). Proceed to launch **`P4.7a` → `P4.7b`** (in `docs/PHASE4_SPECS.md`) on Devin Lite so your local LLM starts logging live shadow briefs.
   - **`FAIL_SKIP_PHASE6`:** Five years of leak-free CoinDesk headlines carry zero incremental daily/weekly edge beyond price, DVOL, regime, and scheduled macro dates. Log the permanent kill in `docs/BACKTEST_HISTORY.md`, skip `P4.7a`/`P4.7b`, and let your paper core + `vrp_condor` + `vrp_regime_options` finish their 8-week live incubation undisturbed.
