# Phase 2: Speculative & Alternative Alpha Lab — Per-Session Specifications

Written so that a session on **Devin Lite** can execute **one spec at a time** without making design choices. Read [docs/SPECS.md](SPECS.md) section A once, then only your assigned spec below.

---

## 0. Conventions & Guardrails for Every Phase 2 Session

Follow every rule in `AGENTS.md` and `docs/SPECS.md` section A, plus these Phase 2 rules:

1. **One spec, one branch, one PR:** Branch `devin/<spec-id>-<slug>` (e.g., `devin/p2.1-harness-plumbing`) targeting `main`. Do not start the next spec.
2. **Hard isolation of production live/paper code:** Never edit any file under `src/trader/strategy/`, `src/trader/engine/`, `src/trader/execution/`, `src/trader/risk/`, `src/trader/plans/`, `src/trader/ledger/`, or `src/trader/shadow/`. All Phase 2 work stays inside `src/trader/backtest/`, `scripts/fetch_backtest_data.py`, `src/trader/api/` (schemas/routes only when listed), and `tests/backtest/`.
3. **Preserve locked-in baseline invariants:** Existing `regime_composite` (`rule_set="50_200"`, `vol_target=0.40`, `rebalance_band=0.20`, `mixed_mode="dip"`, `downtrend_mode="cash"`) OOS metrics and all existing tests must remain green and unchanged.
4. **Files rule:** Create or modify only the files listed under **Files** in your spec. If another file is strictly required, explain why in the PR description.
5. **Compatibility invariants already enforced by existing tests:**
   - Every preset in `CANDIDATE_PRESETS` must return the exact 6 gate keys in `compact_summary["gates"]`: `G1_OOS_SHARPE`, `G2_NON_UPTREND`, `G3_DD_LIMIT`, `G4_ADV1_SURVIVAL`, `G5_CADENCE`, `G6_PLACEBO` (asserted by `tests/backtest/test_candidates.py::test_each_candidate_preset_runs`).
   - Every entry in `factors.FACTOR_SPECS` must define `"category"`, `"params"`, `"bounds"`, and `"fn"` (read by `src/trader/api/routes/backtest.py::factor_presets`).
   - No new third-party Python packages in `pyproject.toml` unless explicitly stated (options pricing uses stdlib `math` only).
6. **Checks (run both before opening the PR; document both forms when adding docs):**
   - Linux / macOS: `ruff check . && ruff format --check . && mypy src/trader && pytest`
   - Windows PowerShell: `ruff check .; ruff format --check .; mypy src/trader; pytest`

---

## 1. Execution Timeline & Research Gates

```text
Wave 1 — Clean Harness + Vol Data & Factor Gate
  P2.1 (Harness plumbing fixes + core-satellite blender)
    ├──▶ P2.2 (Deribit DVOL fetcher) ──▶ P2.3 (VRP Factor Board)
    │                                         │
    │                                 [STOP: RESEARCH GATE 1]
    │                                 (Does VRP + vol_term_ratio hold OOS?)
    │                                         │ YES
    │                                         ▼
    │      Wave 2 — Honest Options Simulator & Hypothesis V1
    │        P2.4 (BS pricing + frozen skew + OptionsCostModel)
    │          ──▶ P2.5 (Defined-risk US-hours options_engine.py)
    │          ──▶ P2.6 (vol_vrp_condor preset + options gates)
    │                   │
    │           [STOP: RESEARCH GATE 2]
    │           (Clears G1–G6? → Real 2yr IBIT chain check + Family B leg)
    │
    └──▶ Wave 3 — #2 Alternative Track (Parallelizable anytime after P2.1)
           P2.7 (Bidirectional CFM perp flush/squeeze MR) [KILLED: -1.88 OOS Sharpe]
           P2.8 (US session-flow / ETF-window CFM perp sleeve) [KILLED: -0.39..-1.54 OOS Sharpe]
           P2.9 (4h Volatility-expansion breakout CFM perp sleeve) [close_confirm p=0.005, ETH +44bps]

Wave 4 — High-ROI Follow-Ups (Sized for Gemini Hydrogen, 1 Small PR Per Phase)
  Phase A (Family B Long-Convexity Options — Free Data):
    P2.10a (Long-debit options structures in options_engine.py + B008 fix)
      ──▶ P2.10b (Family B presets: vol_funding_call_debit + vol_cheap_strangle)
          [STOP: RESEARCH GATE 3 — Do long-convexity legs complement BTC VRP?]

  Phase B (Real 2-Year IBIT Option Chain Reconciliation — Independent of Phase A):
    P2.11 (Real EOD option-chain replay & reconciliation validator)
          [STOP: PAPER-PROMOTION GATE — Does BTC vol_vrp_condor hold on real IBIT quotes?]

  Phase C (Multi-Asset Trailing-Stop Breakout — Independent of Phase A/B):
    P2.12a (Multi-asset 1h intraday fetcher: SOL-USD & XRP-USD CFM nano perps)
      ──▶ P2.12b (Trailing-stop & vol-targeted close_confirm breakout upgrade)
          [STOP: RESEARCH GATE 4 — Does ETH/SOL/XRP trailing breakout clear G1 >= 0.75?]
```

### Recommended Execution Specs & Scopes
| Spec | Branch Slug | Skills / Model | ~Scope |
|---|---|---|---|
| `P2.1`–`P2.9` | *(merged on `main`)* | Completed | Done |
| `P2.10a` | `devin/p2.10a-options-debit-engine` | Gemini Hydrogen | ~110 LOC + tests |
| `P2.10b` | `devin/p2.10b-family-b-presets` | Gemini Hydrogen | ~160 LOC + tests |
| `P2.11` | `devin/p2.11-ibit-chain-validator` | Gemini Hydrogen | ~200 LOC + tests |
| `P2.12a` | `devin/p2.12a-cfm-alt-intraday-data` | Gemini Hydrogen | ~100 LOC + CSV + tests |
| `P2.12b` | `devin/p2.12b-trailing-breakout-perp` | Gemini Hydrogen | ~150 LOC + tests |

---

## 2. Specifications

---

### P2.1 Backtest harness plumbing fixes and core-satellite blender

- **Goal:** Fix four harness bugs/gaps (3× daily funding cashflow scaling on held weights, gross exposure tracking for `idle_cash_apy`, intraday `G2_NON_UPTREND` & `G6_PLACEBO` reporting, and core-satellite blending against our locked-in `regime_composite` baseline) without altering `regime_composite` standalone results.
- **Depends on:** existing `main`.
- **Devin skills:** `caveman`, `caveman-compress`, `ponytail`.
- **Files:**
  - `src/trader/backtest/engine.py`
  - `src/trader/backtest/sleeves.py`
  - `src/trader/backtest/service.py`
  - `src/trader/backtest/__main__.py`
  - `src/trader/api/schemas.py`
  - `tests/backtest/test_harness_p2.py`
- **Interfaces:**
  - `engine.BacktestResult`: add optional field `gross_exposure: pd.Series | None = field(default=None, repr=False)`.
    - In `engine.run_weights()`, record `gross_exposure[day] = sum(abs(units[s] * c[s]) for s in symbols if not math.isnan(c[s])) / equity[day]` (or `np.nan` when `equity[day] == 0`). Leave `exposure` (net) unchanged.
    - In `engine.run_intraday_flush_mr()`, set `gross_exposure=exposure` (long-only).
  - `sleeves.FUNDING_INTERVALS_PER_DAY: float = 3.0`: document that `funding_daily.csv` stores the daily mean of Deribit's rolling 8-hour funding rate (`interest_8h`), so 24-hour funding cashflow is `3.0 * rate`.
  - `service._execute_candidate()`:
    - **Funding cashflow fix:** when `p.get("include_funding_pnl")` is true and `funding` is loaded for `trend_long_short_fut`, compute daily funding cashflow from `result.held_weights` (the post-band weights actually held on day `t`, NOT pre-band targets) multiplied by `FUNDING_INTERVALS_PER_DAY`:
      `cf[t] = sum(-held_short[t, s] * funding[t, s] * 3.0)` where `held_short = held_weights.clip(upper=0.0)` (for a short weight `-0.25` and positive 8h rate `+0.0001`, cashflow is `+0.25 * 0.0001 * 3.0 = +0.000075`). Keep `nav_equity` as the pre-funding series and fold `(1 + cf).cumprod()` into `result.equity`.
    - **Idle-cash yield fix:** when `float(p.get("idle_cash_apy", 0.0))` is non-zero, compute uninvested cash share from `gross = result.gross_exposure if result.gross_exposure is not None else result.exposure.abs()` via `(1.0 - gross).clip(lower=0.0)` so shorts/hedged collateral never earn fake idle-cash yield.
    - **Intraday `G2_NON_UPTREND` & `G6_PLACEBO` fix:** when `preset["kind"] == "intraday"`, still load daily closes (`_, dcloses = engine.load_fixture(str(FIXTURE))`) and pass `closes=dcloses[available or ["BTC-USD", "ETH-USD"]]` into `_wrap_result()` (keep `opens=None` to distinguish intraday from daily). Inside `_compact()`:
      - If `equity.index` is intraday (median step `< 1 day`), resample `equity` to daily closes (`daily_eq = equity.resample("1D").last().dropna()`) for `oos_regimes` attribution and align `result.trades` by `t["date"].normalize()` so `oos_regimes` and `G2_NON_UPTREND` populate accurately.
      - When `opens is None` (intraday) and `not result.weights.empty` and `len(oos_idx) > 30`: compute `placebo_p` using `placebo_pvalue()` on the intraday OOS bar returns (`bars_close.pct_change()` or daily-resampled held weights vs daily close returns — **use exact rule:** resample `result.weights` to daily mean `daily_w = result.weights.resample("1D").mean().reindex(oos_daily_idx).fillna(0.0)` against daily `closes[daily_w.columns].pct_change().reindex(oos_daily_idx)`, ensuring `len(oos_daily_idx) > 30`), setting `G6_PLACEBO = "PASS"` if `placebo_p <= 0.05` else `"FAIL"`.
  - `schemas.BacktestParams`: add `combine_core: bool = False` and `core_weight: float = Field(default=0.80, gt=0.0, lt=1.0)`. Keep `combine_trend` untouched.
  - `service.py` core-satellite combiner: when `params.combine_core` is true, run the locked-in paper baseline (`strategy_sleeve="regime_composite"`, `asset_universe=["BTC-USD", "ETH-USD"]`, `fee_tier="adv2_spot"`, `execution_mode="maker"`, `params={"rule_set": "50_200", "vol_target": 0.40, "rebalance_band": 0.20, "mixed_mode": "dip", "downtrend_mode": "cash", "idle_cash_apy": 0.04}`) over `[str(bench_idx[0].date()), str(bench_idx[-1].date())]`. Resample both curves to daily closes (`resample("1D").last().dropna()`), align on shared OOS dates (`>= 2022-01-01`), compute daily returns `r_core`, `r_alt`, and blended return `r_combo = w * r_core + (1.0 - w) * r_alt` (`combo_eq = (1.0 + r_combo).cumprod()`). Store `compact["combined_core"]` with:
    - `core_weight`: float
    - `oos_cagr`: float
    - `oos_max_dd`: float
    - `oos_calmar`: float
    - `core_oos_calmar`: float
    - `calmar_delta`: float (`oos_calmar - core_oos_calmar`)
    - `oos_corr`: float (Pearson correlation of `r_core` and `r_alt` on OOS; `0.0` if zero variance)
    Render a one-line `combined_core:` summary in `_report()` when present.
  - `src/trader/backtest/__main__.py`: add `--combine-core` (`action="store_true"`) and `--core-weight` (`type=float`, `default=0.80`) passed to `BacktestParams`.
- **Steps:**
  1. Add `gross_exposure` to `BacktestResult` and populate in `run_weights()` and `run_intraday_flush_mr()`.
  2. Update `idle_cash_apy` and `include_funding_pnl` (held weights × `3.0`) in `service.py` and export `FUNDING_INTERVALS_PER_DAY` from `sleeves.py`.
  3. Fix intraday `oos_regimes` + `G2_NON_UPTREND` + `G6_PLACEBO` in `service.py`.
  4. Add `combine_core` / `core_weight` to `schemas.py`, `service.py`, and `__main__.py`.
  5. Add unit tests in `tests/backtest/test_harness_p2.py` and verify all existing tests stay green.
- **Tests (`tests/backtest/test_harness_p2.py`):**
  - Synthetic hedged book (`+0.5 BTC`, `-0.5 ETH`): `exposure ≈ 0.0`, `gross_exposure ≈ 1.0`, `idle_cash_apy=0.04` adds `0.0` yield.
  - Synthetic 10-day short with constant `funding_daily = 0.001`: realized daily funding cashflow equals `abs(held_short) * 0.001 * 3.0` within `1e-9`, and respects rebalance bands (only applies to held short weights).
  - `execute_backtest` on `intraday_flush_mr` (`2022-01-01..2026-11-19`) reports `sum(r["days_pct"] for r in oos_regimes.values()) == pytest.approx(1.0, abs=0.02)` and `G6_PLACEBO in ("PASS", "FAIL")`.
  - `combine_core=True` populates `compact_summary["combined_core"]` with finite `oos_corr` in `[-1.0, 1.0]` and `calmar_delta == pytest.approx(oos_calmar - core_oos_calmar)`.
  - Regression test: `regime_composite` (`mixed_mode="dip"`, `downtrend_mode="cash"`, `idle_cash_apy=0.0`) matches pre-PR OOS CAGR/Sharpe/MaxDD.
- **Done when:** All checks pass (`ruff check .`, `ruff format --check .`, `mypy src/trader`, `pytest`); PR pastes CLI output of `python -m trader.backtest --strategy intraday_flush_mr --start 2020-01-01 --end 2026-11-19 --combine-core`.
- **Out of scope:** Changing `funding_daily.csv` values, modifying `combine_trend`, or touching any live strategy/execution code.

---

### P2.2 Deribit DVOL historical fetcher and loader (`--vol`)

- **Goal:** Fetch free daily Deribit Volatility Index (DVOL, 30-day implied vol) for BTC and ETH (`2021-03-24..yesterday`) into `src/trader/backtest/data/vol_index_daily.csv`, add `service.load_vol_index()`, and expose status in `service.data_availability()`.
- **Depends on:** nothing (parallelizable with `P2.1`).
- **Devin skills:** `caveman`.
- **Files:**
  - `scripts/fetch_backtest_data.py`
  - `src/trader/backtest/service.py`
  - `src/trader/backtest/data/vol_index_daily.csv` (generated)
  - `tests/backtest/test_vol_data.py`
- **Interfaces:**
  - `scripts/fetch_backtest_data.py`:
    - `DVOL_API = "https://www.deribit.com/api/v2/public/get_volatility_index_data"`
    - `DVOL_CURRENCIES: dict[str, str] = {"BTC": "BTC-USD", "ETH": "ETH-USD"}`
    - `VOL_START = datetime(2021, 3, 24, tzinfo=UTC)`
    - `VOL_CHUNK_MS = 180 * 86_400_000`
    - `VOL_OUT = OUT.parent / "vol_index_daily.csv"`
    - `fetch_dvol(currency: str, clock: Clock | None = None) -> dict[str, tuple[float, float, float, float]]`:
      - Calls `{DVOL_API}?currency={currency}&start_timestamp={start_ms}&end_timestamp={chunk_end_ms}&resolution=86400` in chunks from `VOL_START` until `today_ms - 1` (closed UTC days only: skip any row where `int(row[0]) >= today_ms`).
      - Parses `payload["result"]["data"]` where each entry is `[ts_ms, open, high, low, close]` in **percent**; converts each value to **decimal annualized vol** (`float(v) / 100.0`).
      - Uses `time.sleep(0.2)` between requests; terminates cleanly if `data` is empty or `next_start >= today_ms`.
    - `write_vol_index(clock: Clock | None = None) -> None`: writes CSV header `date,BTC-USD_dvol_open,BTC-USD_dvol_high,BTC-USD_dvol_low,BTC-USD_dvol_close,ETH-USD_dvol_open,ETH-USD_dvol_high,ETH-USD_dvol_low,ETH-USD_dvol_close`. Missing cells stay empty `""` (never forward-filled).
    - Add `--vol` CLI flag in `main()` (same pattern as `--funding` / `--factors`).
  - `src/trader/backtest/service.py`:
    - `VOL_INDEX_CSV = DATA_DIR / "vol_index_daily.csv"`
    - `load_vol_index(path: Path = VOL_INDEX_CSV) -> pd.DataFrame | None`: returns `pd.read_csv(path, parse_dates=["date"]).set_index("date")` or `None` if absent.
    - Add `("vol_index", VOL_INDEX_CSV)` to `data_availability()`.
- **Steps:**
  1. Implement `fetch_dvol`, `write_vol_index`, and `--vol` in `scripts/fetch_backtest_data.py`.
  2. Add `VOL_INDEX_CSV`, `load_vol_index()`, and `data_availability()` entry in `src/trader/backtest/service.py`.
  3. Run `python scripts/fetch_backtest_data.py --vol` and commit `src/trader/backtest/data/vol_index_daily.csv`.
  4. Write unit tests in `tests/backtest/test_vol_data.py`.
- **Tests (`tests/backtest/test_vol_data.py`):**
  - Mock `_get` with recorded Deribit JSON (`{"result": {"data": [[ts_ms, 65.0, 68.0, 62.0, 64.5]]}}`) and a `FrozenClock`: confirms percent→decimal conversion (`0.65`, `0.645`), pagination stops at `today_ms`, and still-open UTC day is excluded.
  - `load_vol_index(tmp_path / "missing.csv")` returns `None`.
  - Bundled `vol_index_daily.csv` loads via `load_vol_index()`, starts on/near `2021-03-24`, has finite decimal values in `(0.10, 3.00)`, and `data_availability()["vol_index"]["status"] == "ok"`.
- **Done when:** Checks pass (`ruff`, `mypy --strict`, `pytest`); PR quotes row count, date span, and min/median/max DVOL for BTC and ETH.
- **Out of scope:** Hourly DVOL, options pricing, or Factor Board changes.

---

### P2.3 Volatility Factor Board (`VRP_7d` / `VRP_14d` forward target)

- **Goal:** Enable **Research Gate 1** by extending `factors.py` and the CLI with `--target vrp` to score causal factors against forward Variance Risk Premium (`DVOL - forward realized vol`) on explicit Vol-Lab splits (`IS: 2021-04-01..2023-12-31`, `OOS: 2024-01-01..present`), plus an unconditional regime VRP table.
- **Depends on:** `P2.2`.
- **Devin skills:** `caveman`, `caveman-compress`.
- **Files:**
  - `src/trader/backtest/factors.py`
  - `src/trader/backtest/__main__.py`
  - `tests/backtest/test_vol_factors.py`
- **Interfaces:**
  - Constants in `factors.py`:
    - `VOL_IS_START = "2021-04-01"`
    - `VOL_IS_END = "2024-01-01"`
    - `VRP_HORIZONS: tuple[int, ...] = (7, 14)`
  - Add two factor specs to `FACTOR_SPECS` (both must include `"category"`, `"params"`, `"bounds"`, `"fn"` so `routes/backtest.py::factor_presets` stays valid):
    - `"dvol_level"`: `{"category": "vol_index", "vol_col": "{A}-USD_dvol_close", "params": {}, "bounds": {}, "fn": _dvol_level}` where `_dvol_level(dvol: pd.Series) -> pd.Series` returns `dvol.astype(float)`.
    - `"dvol_rv_spread"`: `{"category": "vol_index", "vol_col": "{A}-USD_dvol_close", "needs_close": True, "params": {"rv_window": 14}, "bounds": {"rv_window": [7, 60]}, "fn": _dvol_rv_spread}` where `_dvol_rv_spread(dvol: pd.Series, close: pd.Series, rv_window: int = 14) -> pd.Series` returns `dvol - _vol(close, rv_window)`.
  - `forward_vrp(dvol_close: pd.Series, close: pd.Series, horizon: int) -> pd.Series`:
    - Log daily return `lr = np.log(close / close.shift(1))`.
    - For each date `D`, `rv_fwd[D]` is the sample std (`ddof=1`) of `lr[D+1 .. D+horizon]` multiplied by `sqrt(365.0)` (`lr.rolling(horizon, min_periods=horizon).std().shift(-horizon) * np.sqrt(365.0)`).
    - Entry IV on day `D` is causally `dvol_close.shift(1)[D]` (data `<= D-1`).
    - Return `dvol_close.shift(1) - rv_fwd` (annualized decimal vol points; positive = IV > RV = short-vol win).
  - `run_board(..., target: Literal["return", "vrp"] = "return") -> list[dict[str, Any]]`:
    - Load `vol_index = service.load_vol_index(service.VOL_INDEX_CSV)`. Pass it into `compute_asset_factors(..., vol_index=vol_index)`. Mark `vol_index` factors `"missing"` if absent or `"insufficient"` if `< MIN_OBS` non-NaN in the scored window.
    - When `target == "return"`: behavior 100% unchanged for all existing factors; new `vol_index` factors score cleanly (returning `"insufficient"` on pre-2021 cutoffs like `end="2020-06-30"`).
    - When `target == "vrp"`:
      - Score against `forward_vrp(dvol_col, closes[col], h)` instead of `forward_returns()`.
      - Use `VOL_IS_START` (`2021-04-01`) and `VOL_IS_END` (`2024-01-01`) for the IS/OOS masks (still preventing forward-window leakage past `VOL_IS_END` and `end`).
      - Convert `q5 - q1` into annualized vol percentage points (`(q5 - q1) * 100.0`) stored in `oos_q5_q1_bps` (for verdict threshold when `target == "vrp"`, PASS requires `abs(oos_t_eff) >= 2.0` and `abs(oos_spread_vol_pts) >= 2.0` vol points).
  - `vrp_regime_summary(assets: tuple[str, ...] = ("BTC", "ETH"), horizons: tuple[int, ...] = VRP_HORIZONS, end: str | None = None) -> list[dict[str, Any]]`:
    - Computes unconditional `forward_vrp` stats (`n_obs`, `mean_vol_pts`, `median_vol_pts`, `pos_rate`) grouped by `(asset, horizon, split in {"is_2021_2023", "oos_2024_plus"}, regime in {"uptrend", "mixed", "downtrend"})`.
  - `render_compact(rows, regime_filter, top=40, *, target: Literal["return", "vrp"] = "return", vrp_summary: list[dict[str, Any]] | None = None) -> str`:
    - When `target == "vrp"`, labels the spread column `oos_q5-q1(vol_pts)` and appends a compact Markdown table for `vrp_summary` above `compact_json:`.
  - CLI ([__main__.py](file:///c:/Users/chris/Documents/Code/trader/src/trader/backtest/__main__.py)): add `--target` (`choices=["return", "vrp"]`, `default="return"`) and `--vol-csv` override for `--factor-board`.
- **Steps:**
  1. Add `_dvol_level`, `_dvol_rv_spread`, `forward_vrp`, and `vrp_regime_summary` to `factors.py`.
  2. Wire `vol_index` loading and `target="vrp"` into `compute_asset_factors()`, `run_board()`, and `render_compact()`.
  3. Add `--target` and `--vol-csv` flags to `__main__.py`.
  4. Write unit tests in `tests/backtest/test_vol_factors.py`.
- **Tests (`tests/backtest/test_vol_factors.py`):**
  - Constant price series (`rv_fwd == 0.0`) yields `forward_vrp[D] == dvol_close[D-1]` within `1e-12`.
  - Causality test: mutating `closes` and `vol_index` after `cutoff = "2023-06-30"` leaves `run_board(target="vrp", end=cutoff, horizons=(7, 14))` identical.
  - Missing `vol_index` CSV sets `dvol_level` / `dvol_rv_spread` `data_status == "missing"` without raising.
  - `run_board(target="vrp", horizons=(7, 14))` and `vrp_regime_summary()` produce finite strict-JSON output (`allow_nan=False`) on bundled `vol_index_daily.csv`.
  - Existing `tests/backtest/test_factors.py` passes without modification.
- **Done when:** Checks pass (`ruff`, `mypy --strict`, `pytest`); PR pastes CLI outputs for:
  - PowerShell: `python -m trader.backtest --factor-board --target vrp --horizons 7,14 --regime mixed; python -m trader.backtest --factor-board --target vrp --horizons 7,14 --regime downtrend`
  - Unix: `python -m trader.backtest --factor-board --target vrp --horizons 7,14 --regime mixed && python -m trader.backtest --factor-board --target vrp --horizons 7,14 --regime downtrend`
- **Out of scope:** Options pricing, options simulator, or web UI updates.

> **✅ RESEARCH GATE 1 RESULT (Passed Conditionally on 2026-12-01):** `P2.3` confirmed a strong OOS VRP edge in **`mixed`** (BTC 7d OOS: `+10.12` mean / `+11.43` median vol pts, `82%` positive rate; ETH 7d OOS: `+10.06` mean / `+15.88` median, `72%` positive) while `downtrend` suffered severe crash-tail skew (BTC 7d OOS mean collapsed to `+2.00` vol pts; ETH `+1.27`). On the Factor Board, **`vol_term_ratio` and `dvol_rv_spread` failed**, whereas **`dvol_level` held consistently IS and OOS** in `mixed` (BTC 7d `is_ic=+0.245 -> oos_ic=+0.289`, `t_eff=1.98`, `+12.0` vol pts Q5–Q1; BTC 14d `is_ic=+0.434 -> oos_ic=+0.388`, `+14.8` vol pts; ETH 7d `oos_ic=+0.254`, `+15.7` vol pts). **Decision:** Proceed to Wave 2 (`P2.4`–`P2.6`) with `P2.6` refined to default to `allowed_regimes="mixed"` and `dvol_level` gating (`min_dvol=0.45`, `min_dvol_pct=0.50`, `max_vol_term_ratio=None`), and run `P2.7` in parallel to target `downtrend`.

---

### P2.4 Options Black-Scholes pricing, frozen skew surface & options cost model

- **Goal:** Create a pure, zero-dependency options pricing module (`options_pricing.py`) with an explicit frozen empirical skew/term-structure surface (never flat constant-vol Black-Scholes) and add `OptionsCostModel` to `costs.py`.
- **Depends on:** `P2.3` (Research Gate 1 passed).
- **Devin skills:** `caveman`.
- **Files:**
  - `src/trader/backtest/options_pricing.py`
  - `src/trader/backtest/costs.py`
  - `tests/backtest/test_options_pricing.py`
- **Interfaces:**
  - `costs.OptionsCostModel` (frozen dataclass in `src/trader/backtest/costs.py`):
    - `spread_pct: float = 0.06` (half-spread per leg as fraction of option mid)
    - `min_half_spread_pct_spot: float = 0.0005` (tick floor: 5 bps of spot, equivalent to `$0.05` on a `$100` ETF)
    - `commission_pct_spot: float = 0.0001` (1 bp of spot, equivalent to `$0.65`/contract on `IBIT` ~`$65`)
    - `spread_multiplier: float = 1.0` (`2.0` for 2× spread stress test)
    - `leg_cost(self, mid: float, spot: float) -> float`:
      `max(max(mid, 0.0) * self.spread_pct, spot * self.min_half_spread_pct_spot) * self.spread_multiplier + spot * self.commission_pct_spot`
  - `src/trader/backtest/options_pricing.py` (stdlib `math` only — **no `scipy`**):
    - `OptionSide = Literal["call", "put"]`
    - `SkewSurface` (frozen dataclass):
      - `term_mult_7d: float = 1.05`
      - `term_mult_14d: float = 1.02`
      - `put_skew_slope: float = 0.12`
      - `call_skew_slope: float = 0.04`
      - `min_iv: float = 0.15`
      - `max_iv: float = 3.00`
    - `norm_cdf(x: float) -> float`: `0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))`.
    - `bs_price(spot: float, strike: float, t_years: float, iv: float, side: OptionSide, r: float = 0.0) -> float`: exact Black-Scholes formula; if `t_years <= 0.0` or `iv <= 0.0`, return exact intrinsic `max(spot - strike, 0.0)` (call) or `max(strike - spot, 0.0)` (put). Raise `ValueError` if `spot <= 0` or `strike <= 0`.
    - `bs_delta(spot: float, strike: float, t_years: float, iv: float, side: OptionSide, r: float = 0.0) -> float`: `norm_cdf(d1)` for call, `norm_cdf(d1) - 1.0` for put; at `t_years <= 0.0` or `iv <= 0.0`, return `1.0`/`0.0` (call) or `-1.0`/`0.0` (put) based on ITM/OTM (`0.5`/`-0.5` if `spot == strike`).
    - `strike_iv(dvol: float, spot: float, strike: float, dte_days: float, surface: SkewSurface = SkewSurface()) -> float`:
      - Piecewise-linear term multiplier `m(dte)`: `term_mult_7d` for `dte <= 7`, linear to `term_mult_14d` on `(7, 14]`, linear to `1.0` on `(14, 30]`, `1.0` for `dte > 30`.
      - Base ATM IV `atm = dvol * m(dte_days)`.
      - Standardized moneyness `z = math.log(strike / spot) / (max(atm, 0.05) * math.sqrt(max(dte_days, 1.0) / 365.0))`.
      - If `z < 0` (OTM put wing): `iv = atm * (1.0 + surface.put_skew_slope * (-z))`.
      - Else (OTM call wing): `iv = atm * (1.0 + surface.call_skew_slope * z)`.
      - Clamp to `[surface.min_iv, surface.max_iv]`.
    - `strike_for_delta(spot: float, t_years: float, dvol: float, target_abs_delta: float, side: OptionSide, surface: SkewSurface = SkewSurface(), r: float = 0.0) -> float`:
      - Validate `0.01 < target_abs_delta < 0.99`, `spot > 0`, `t_years > 0`, `dvol > 0`.
      - Bracket `lo = spot * 0.10`, `hi = spot * 5.0` (or narrow cleanly with 60 bisection steps), solving `abs(bs_delta(spot, K, t_years, strike_iv(dvol, spot, K, t_years * 365.0, surface), side, r)) == target_abs_delta` (monotonic in `K`: call delta decreases in `K`; `abs(put_delta)` increases in `K`).
- **Steps:**
  1. Add `OptionsCostModel` to `costs.py`.
  2. Implement `options_pricing.py` using stdlib `math` only.
  3. Add unit tests in `tests/backtest/test_options_pricing.py`.
- **Tests (`tests/backtest/test_options_pricing.py`):**
  - Put-call parity (`C - P == S - K * exp(-r*T)`) within `1e-10` across grid of `S, K, T, iv, r`.
  - Finite-difference derivative `(bs_price(S+e) - bs_price(S-e)) / (2*e)` equals `bs_delta` within `1e-6`.
  - `strike_for_delta` round-trips back to `target_abs_delta` within `1e-4` for `0.10, 0.20, 0.25, 0.50` puts and calls; verifies `K_put_10d < K_put_20d < spot < K_call_20d < K_call_10d`.
  - `strike_iv` increases on OTM puts faster than OTM calls (`put_skew_slope > call_skew_slope`) and stays inside `[min_iv, max_iv]`.
  - `t_years == 0.0` returns exact intrinsic without raising; `OptionsCostModel.leg_cost` doubles spread component when `spread_multiplier=2.0`.
- **Done when:** Checks pass (`ruff`, `mypy --strict`, `pytest`); zero changes to `pyproject.toml`.
- **Out of scope:** Backtest loop, `options_engine.py`, or `service.py` integration.

---

### P2.5 Defined-risk US-hours options backtest engine (`options_engine.py`)

- **Goal:** Build an isolated, strictly causal defined-risk vertical-spread / iron-condor simulator that executes only on US equity session weekdays (`Mon–Fri` `20:00 UTC` mapped onto `btc_eth_intraday_1h.csv`), models weekend gap settlement, American early-assignment, and hard `max_loss_pct` collateral sizing, and returns `engine.BacktestResult`.
- **Depends on:** `P2.1`, `P2.2`, `P2.4`.
- **Devin skills:** `caveman`, `ponytail`.
- **Files:**
  - `src/trader/backtest/options_engine.py`
  - `tests/backtest/test_options_engine.py`
- **Interfaces:**
  - `Structure = Literal["iron_condor", "put_credit", "call_credit"]`
  - `OptionsRunMeta` (dataclass):
    - `result: engine.BacktestResult`
    - `entry_mask: pd.Series` (bool Series indexed by US trading dates: `True` on days a new cycle opened)
    - `cycle_returns: pd.Series` (realized return per opened cycle, indexed by entry date)
    - `assignments: int` (count of early-assignment forced closes)
  - `us_session_close_prices(intraday_1h: pd.DataFrame, daily_close: pd.Series) -> pd.Series`:
    - Filters `intraday_1h` to weekdays (`day_of_week < 5`) at hour `20:00 UTC` (`index.hour == 20`), normalizes index to midnight UTC date (`ts.normalize()`), and fills any missing weekday only from `daily_close` (never adds Saturday/Sunday rows).
  - `run_defined_risk_options(...) -> OptionsRunMeta`:
    - Signature:
      ```python
      def run_defined_risk_options(
          spot_us: pd.Series,
          dvol_daily: pd.Series,
          entry_signal: pd.Series,
          *,
          symbol: str = "BTC-USD",
          structure: Structure = "iron_condor",
          dte_days: int = 7,
          short_delta: float = 0.20,
          wing_delta: float = 0.10,
          max_loss_pct: float = 0.02,
          take_profit_pct: float = 0.50,
          early_assign_delta: float = 0.85,
          cost: OptionsCostModel = OptionsCostModel(),
          surface: SkewSurface = SkewSurface(),
          collateral_apy: float = 0.0,
          start: str = "2021-04-01",
          end: str = "2026-11-30",
      ) -> OptionsRunMeta:
      ```
    - **Exact bar-by-bar rules:**
      1. Slice `idx = spot_us.loc[start:end].index` (weekdays only). Align causal signals `sig = entry_signal.shift(1).reindex(idx).fillna(False).astype(bool)` and causal entry IV `iv_entry = dvol_daily.shift(1).reindex(idx)`. Mark-to-market IV on day `t` uses `dvol_daily.reindex(idx).ffill(limit=3)` (current day `t` DVOL; never future).
      2. **At most one active position at a time** (non-overlapping cycles). Start with `nav = 1.0`, `cash = 1.0`.
      3. **Exit check first on weekday `t` (when a position is open):**
         - Remaining `rem_days = max(0, (pos.expiry - t).days)`, `t_years = rem_days / 365.0`.
         - Price each leg at `spot = spot_us[t]`, `iv = strike_iv(dvol_mtm[t], spot, leg.strike, rem_days, surface)`.
         - `close_debit_per_unit = sum(short_mids) - sum(long_mids)` (cost to buy back shorts minus sell longs).
         - Determine exit reason (priority order):
           a. `expiry` if `t >= pos.expiry`: settle at intrinsic (`t_years = 0.0`); pay `0.0` exit cost on OTM legs (`intrinsic == 0.0`), pay `cost.leg_cost(intrinsic, spot)` on ITM legs.
           b. `early_assign` if `rem_days <= 2` and any short leg has `abs(bs_delta(...)) >= early_assign_delta`: close all legs at mid + full `cost.leg_cost(mid, spot)`; increment `assignments += 1`.
           c. `take_profit` if `take_profit_pct > 0.0` and `(pos.credit_per_unit - close_debit_per_unit - full_exit_cost_per_unit) >= take_profit_pct * pos.credit_per_unit`: close all legs at mid + full `cost.leg_cost(mid, spot)`.
         - On exit: `realized_pnl = pos.units * (pos.credit_per_unit - close_debit_per_unit) - pos.entry_fee - exit_fee`; update `cash += pos.units * (-close_debit_per_unit) - exit_fee` (so `cash` equals pre-entry equity + `realized_pnl`); record `TradeFill(date=t, symbol=symbol, side="SELL", size=pos.units, price=spot, pnl=realized_pnl, fee=exit_fee)` and `cycle_returns[pos.entry_date] = realized_pnl / pos.entry_equity`.
      4. **Entry check on weekday `t` (when flat, `sig[t]` is True, and `iv_entry[t]` is finite):**
         - Target expiry: first date in `idx` with `(d - t).days >= dte_days` (skip entry if none remains in `idx`).
         - Build legs via `strike_for_delta(spot, actual_dte / 365.0, iv_entry[t], ...)`:
           - `"put_credit"`: short put `short_delta`, long put `wing_delta`.
           - `"call_credit"`: short call `short_delta`, long call `wing_delta`.
           - `"iron_condor"`: both put credit and call credit legs.
         - Compute `credit_per_unit = sum(short_mids) - sum(long_mids)` and `entry_cost_per_unit = sum(cost.leg_cost(mid, spot))`. Skip entry if `credit_per_unit <= entry_cost_per_unit`.
         - `width = max` spread width across active sides (`put_short - put_long`, `call_long - call_short`).
         - `max_loss_per_unit = max(width - (credit_per_unit - entry_cost_per_unit), 1e-9)`.
         - `units = min((max_loss_pct * nav) / max_loss_per_unit, nav / max(width, 1e-9))`.
         - Deduct `entry_fee = units * entry_cost_per_unit`; add `units * credit_per_unit - entry_fee` to `cash`; record `entry_mask[t] = True`; emit `TradeFill(date=t, symbol=symbol, side="BUY", size=units, price=spot, pnl=0.0, fee=entry_fee)` (standardized so `service._split_stats` computes win rate on closing `"SELL"` fills and fee drag on all fills!).
      5. **End-of-day mark-to-market:**
         - `nav_equity[t] = cash - (pos.units * current_close_debit_per_unit if pos else 0.0)`.
         - `exposure[t] = (pos.units * pos.width) / nav_equity[t]` if `pos` and `nav_equity[t] > 0` else `0.0`.
         - `gross_exposure[t] = exposure[t]`.
         - `turnover[t] = (traded_notional_width) / nav_equity[t]`.
         - After loop: if `collateral_apy > 0.0`, `equity = nav_equity * (1.0 + collateral_apy / 252.0) ** np.arange(len(idx))` else `equity = nav_equity.copy()`.
      6. Return `OptionsRunMeta(result=BacktestResult(equity=equity, weights=pd.DataFrame({symbol: exposure}, index=idx), turnover=turnover, exposure=exposure, gross_exposure=gross_exposure, trades=trades, nav_equity=nav_equity, held_weights=pd.DataFrame({symbol: exposure}, index=idx)), entry_mask=entry_mask, cycle_returns=cycle_returns, assignments=assignments)`.
- **Steps:**
  1. Implement `us_session_close_prices` and `run_defined_risk_options` in `src/trader/backtest/options_engine.py`.
  2. Write deterministic tests in `tests/backtest/test_options_engine.py`.
- **Tests (`tests/backtest/test_options_engine.py`):**
  - Flat spot (`\$100` every weekday) + constant DVOL (`0.60`): iron condor finishes with `nav_equity.iloc[-1] > 1.0` and `100%` win rate.
  - Violent weekend gap crash (`-40%` between Friday and Monday while iron condor is open): cycle realized loss is strictly bounded by `-(max_loss_pct * entry_equity + exit_fee) - 1e-6` (never loses more than defined risk!).
  - Causality test: mutating `spot_us`, `dvol_daily`, and `entry_signal` after day `t` produces identical `nav_equity[:t]` and trades `<= t`.
  - Early-assignment test: spot drops deep ITM on `dte == 1` → `meta.assignments >= 1` and closes before expiry.
  - All-False `entry_signal` → `0` trades, `nav_equity == 1.0`, and `collateral_apy=0.04` compounds `equity` at ~4%/yr while `nav_equity` stays `1.0`.
- **Done when:** Checks pass (`ruff`, `mypy --strict`, `pytest`); zero changes to `engine.py` or live strategy modules.
- **Out of scope:** Preset registration, placebo permutation, or `service.py` wiring (handled in `P2.6`).

---

### P2.6 Hypothesis V1 preset (`vol_vrp_condor`), adapted options gates & CLI wiring

- **Goal:** Register **Hypothesis V1** (`vol_vrp_condor`) in `CANDIDATE_PRESETS` and `service.py` with options-specific validation (`G4` = 2× spread stress, `G6` = 500-run circular-shift gate placebo `p_gate <= 0.05` + beats always-on unconditional VRP on Calmar, plus Sortino/skew/CVaR and `--combine-core` portfolio impact) so we can execute **Research Gate 2** in one CLI command.
- **Depends on:** `P2.1`, `P2.2`, `P2.5`.
- **Devin skills:** `caveman`, `caveman-compress`, `ponytail`.
- **Files:**
  - `src/trader/backtest/sleeves.py`
  - `src/trader/backtest/service.py`
  - `src/trader/api/routes/backtest.py`
  - `tests/backtest/test_vol_vrp_preset.py`
- **Interfaces:**
  - `sleeves.vol_vrp_entry_signal(closes: pd.DataFrame, dvol: pd.DataFrame, *, symbol: str = "BTC-USD", allowed_regimes: tuple[str, ...] = ("mixed",), min_dvol: float = 0.45, min_dvol_pct: float | None = 0.50, dvol_pct_lookback: int = 252, max_vol_term_ratio: float | None = None, rv_short: int = 14, rv_long: int = 60) -> pd.Series`:
    - Pure causal daily boolean Series on `closes.index` (decided at day `D` close; `options_engine` shifts 1 day before entry):
      1. BTC regime (`rules_on(regime_anchor(closes)).map(regime.trend)`) in `allowed_regimes`.
      2. `dvol_col = dvol[f"{symbol}_dvol_close"].reindex(closes.index)` satisfies `dvol_col >= min_dvol`.
      3. When `min_dvol_pct is not None`: trailing percentile rank `dvol_col.rolling(dvol_pct_lookback, min_periods=30).rank(pct=True) >= min_dvol_pct` (informed by Research Gate 1: elevated `dvol_level` in `mixed` adds +12 to +21 vol pts of VRP).
      4. When `max_vol_term_ratio is not None`: optional ablation filter `rv(rv_short) / rv(rv_long) < max_vol_term_ratio` (where `rv(w) = close.pct_change().rolling(w).std() * sqrt(365)`). Disabled (`None`) by default.
  - Preset `"vol_vrp_condor"` in `CANDIDATE_PRESETS` (`src/trader/backtest/sleeves.py`):
    ```python
    "vol_vrp_condor": {
        "label": "Regime-gated VRP iron condor (options)",
        "kind": "options",
        "requires": ["intraday", "vol_index"],
        "defaults": {
            "structure": "iron_condor",
            "dte_days": 7,
            "short_delta": 0.20,
            "wing_delta": 0.10,
            "max_loss_pct": 0.02,
            "take_profit_pct": 0.50,
            "allowed_regimes": "mixed",
            "min_dvol": 0.45,
            "min_dvol_pct": 0.50,
            "dvol_pct_lookback": 252,
            "max_vol_term_ratio": None,
            "spread_pct": 0.06,
            "collateral_apy": 0.0,
        },
        "bounds": {
            "structure": ["iron_condor", "put_credit", "call_credit"],
            "dte_days": [7, 14],
            "short_delta": [0.15, 0.30],
            "wing_delta": [0.05, 0.15],
            "max_loss_pct": [0.01, 0.05],
            "min_dvol": [0.25, 0.70],
            "min_dvol_pct": [0.0, 0.90],
            "dvol_pct_lookback": [60, 504],
            "max_vol_term_ratio": [0.90, 1.50],
            "collateral_apy": [0.0, 0.05],
        },
    }
    ```
  - `service.options_gate_placebo(cycle_table: pd.Series, entry_mask: pd.Series, hold_days_step: int, n_runs: int = 500, seed: int = 42) -> float`:
    - `cycle_table` is a precomputed Series indexed by OOS weekdays (`2024-01-01..end`) holding the realized net return of opening one cycle on weekday `d` (computed once by simulating standalone single cycles per OOS weekday, or `0.0` if skipped).
    - Scores `entry_mask` by stepping through triggered entries respecting non-overlap (`next_allowed = i + hold_days_step`) and computing mean realized return per active cycle (or annualized Sharpe across triggered cycles; **exact metric:** mean cycle return × sqrt(n_cycles) / std(cycle_returns), returning `0.0` if `< 2` cycles).
    - Circularly shifts `entry_mask` by `n_runs=500` offsets (or exact enumeration if `len(entry_mask) - 1 <= n_runs`); returns `(1 + beats) / (len(offsets) + 1)`.
  - `service._execute_candidate()` / `_compact()` for `preset["kind"] == "options"`:
    - Missing data check: if `load_vol_index()` or `load_intraday()` is `None`, return `_missing_data_result()`.
    - Run primary asset (`available[0]`, default `"BTC-USD"`) through `options_engine.run_defined_risk_options()` starting at `max(start_date, "2021-04-01")`.
    - Run two lightweight reference runs on the same window:
      1. **2× Spread Stress:** same params with `spread_multiplier=2.0`, `collateral_apy=0.0` → `stress_2x_oos_cagr`.
      2. **Always-On Unconditional VRP:** `entry_signal = all True`, `collateral_apy=0.0` → `unconditional_oos_calmar`, `unconditional_oos_max_dd`.
    - **Splits:** populate `splits["is_2021_2023"]` (`2021-04-01..2023-12-31`), `splits["oos_2024_plus"]` (`2024-01-01..end`), `splits["full"]`, AND alias `splits["oos_2022_plus"] = splits["oos_2024_plus"]` and `splits["is_2018_2021"] = splits["is_2021_2023"]` so all existing sweep/API consumers keep working cleanly! In `_report()`, print the true labels (`is_2021_2023`, `oos_2024_plus`, `full`) when `options_metrics` is present.
    - **Exact 6 gate keys preserved** (required by `test_each_candidate_preset_runs`), evaluated on OOS `2024+` **ex-collateral yield** (`nav_equity`):
      - `G1_OOS_SHARPE`: `PASS` if OOS nav Sharpe `>= 0.75`.
      - `G2_NON_UPTREND`: `PASS` if OOS `mixed + downtrend` net P&L `> 0`.
      - `G3_DD_LIMIT`: `PASS` if OOS MaxDD `>= -0.25` (and when `combine_core=True`, `combined_core["calmar_delta"] > 0` and `combined_core["oos_corr"] < 0.30`).
      - `G4_ADV1_SURVIVAL`: `PASS` if `stress_2x_oos_cagr > 0`.
      - `G5_CADENCE`: `PASS` if OOS `trades_per_mo >= 2` else `INFO`.
      - `G6_PLACEBO`: `PASS` if `p_gate <= 0.05` AND gated OOS Calmar `> unconditional_oos_calmar`.
    - Store `compact["options_metrics"]`: `sortino`, `skewness`, `cvar_99`, `assignments`, `stress_2x_oos_cagr`, `unconditional_oos_calmar`, `unconditional_oos_max_dd`, `p_gate`.
  - `src/trader/api/routes/backtest.py::_run_sweep()`: if `preset.get("kind") == "options"` and `params.fee_tiers is None`, sweep a single tier `["adv2_spot"]` instead of repeating 3 identical spot tiers.
- **Steps:**
  1. Add `vol_vrp_entry_signal()` and `"vol_vrp_condor"` to `sleeves.py`.
  2. Implement `options_gate_placebo()` and `kind == "options"` dispatch + reporting in `service.py`.
  3. Update `_run_sweep()` in `routes/backtest.py` for single-tier options sweeps.
  4. Add unit tests in `tests/backtest/test_vol_vrp_preset.py`.
- **Tests (`tests/backtest/test_vol_vrp_preset.py`):**
  - `vol_vrp_entry_signal()` causality test: mutating `dvol` or `closes` after day `D` never changes `signal.loc[:D]`; `max_vol_term_ratio=None` disables the `vol_term_ratio` filter while `min_dvol_pct=0.50` gates strictly on trailing percentile rank.
  - `execute_backtest(strategy_sleeve="vol_vrp_condor", start_date="2021-04-01", end_date="2026-11-28", combine_core=True)` succeeds, returns all 6 standard gate keys, `options_metrics`, and `combined_core`.
  - `options_gate_placebo()` returns `p_gate <= 0.05` when `entry_mask` skips synthetic `-5%` crash cycles and `p_gate > 0.20` on a random mask.
  - `stress_2x_oos_cagr <= base_oos_cagr`.
  - Missing `vol_index` CSV returns `data_status == "missing"` gracefully.
  - Existing `tests/backtest/test_candidates.py` (including `test_each_candidate_preset_runs`) passes without modification.
- **Done when:** Checks pass (`ruff`, `mypy --strict`, `pytest`); PR pastes full CLI output of:
  - PowerShell & Unix: `python -m trader.backtest --strategy vol_vrp_condor --start 2021-04-01 --end 2026-11-28 --combine-core`
- **Out of scope:** Parameter grid search, real `IBIT` option-chain ingestion (separate spec after Gate 2), or Family B call spreads.

> **🛑 RESEARCH GATE 2 (Owner Decision):** Evaluate `P2.6`'s zero-grid-search CLI output.
> - **If PASS:** Draft `P2.6b` (real 2-year `IBIT` option chain CSV cross-check + Family B ETH extreme-funding call-spread leg).
> - **If FAIL:** Kill V1 immediately without curve-fitting and run Wave 3 (`P2.7`–`P2.8`).

---

### P2.7 Bidirectional intraday flush/squeeze CFM perp sleeve (`intraday_flush_perp`)

- **Goal:** Test Track #2 (Part 1): bidirectional (long liquidation-flush + short squeeze-fade) maker limits on CFM perp fees (`adv2_fut`: 5.5 bps maker / 7.0 bps taker) with conservative worst-case intrabar stop-before-TP rules, funding accrual, and optional daily regime/`vol_term_ratio` gating — using the 60,540 hourly bars already on disk.
- **Depends on:** `P2.1` (can run in parallel with Wave 2).
- **Devin skills:** `caveman`, `ponytail`.
- **Files:**
  - `src/trader/backtest/engine.py`
  - `src/trader/backtest/sleeves.py`
  - `src/trader/backtest/service.py`
  - `tests/backtest/test_intraday_perp.py`
- **Interfaces:**
  - `engine.run_intraday_flush_perp(...) -> BacktestResult` (new function; do **not** modify `run_intraday_flush_mr`):
    ```python
    def run_intraday_flush_perp(
        bars: dict[str, pd.DataFrame],
        cost: CostModel,
        funding_daily: pd.DataFrame | None = None,
        *,
        allow_short: bool = True,
        atr_period: int = 14,
        entry_atr_mult: float = 2.5,
        target_atr_mult: float = 1.0,
        stop_atr_mult: float = 2.0,
        max_hold_bars: int = 6,
        crash_veto_24h: float = -0.12,
        pump_veto_24h: float = 0.12,
        max_weight: float = 0.25,
        trade_through_bps: float = 5.0,
        bars_per_day: int = 6,
        daily_gate: pd.Series | None = None,
    ) -> BacktestResult:
    ```
    - **Exact bar-by-bar rules:**
      1. Causal `T-1` signals: resting long limit at `prev_close - entry_atr_mult * atr_prev` (blocked if `ret_24h < crash_veto_24h`); resting short limit at `prev_close + entry_atr_mult * atr_prev` when `allow_short=True` (blocked if `ret_24h > pump_veto_24h`). If `daily_gate` is provided, allow entries only when `daily_gate` on `(ts.normalize() - 1 day)` is True.
      2. **Conservative intrabar fill & exit rules:**
         - If both long and short entry limits are touched inside the same bar, skip entry (ambiguous intrabar spike).
         - On an open position, check exits in strict **worst-case priority**: (1) Stop-loss (`low <= stop` for long, `high >= stop` for short; taker fee + slippage), (2) Maker take-profit (`high >= tp * (1+tt)` for long, `low <= tp * (1-tt)` for short; maker fee, **disallowed on entry bar `held == 0`**), (3) `held >= max_hold_bars` close at bar `close` (taker fee + slippage). Stop-loss *is* checked on the entry bar (`held == 0`) against the adverse extreme.
      3. **Funding accrual:** on each bar while a position is open, accrue `cf = -signed_notional * (rate_8h * 3.0 / bars_per_day)` into `cash` (where `signed_notional > 0` for long, `< 0` for short; positive funding pays shorts and charges longs).
      4. Populate `exposure` (net), `gross_exposure` (sum of `abs(signed_notional) / equity`), `weights` (signed weights), `held_weights = weights`, and `nav_equity`.
  - Preset `"intraday_flush_perp"` in `CANDIDATE_PRESETS` (`kind: "intraday"`, `requires: ["intraday", "funding"]`, `default_fee_tier: "adv2_fut"`, defaults matching the signature above + `bar_tf="4h"`, `max_hold_hours=24`, `regime_filter="all"` supporting `"all"`, `"non_uptrend"`, `"mixed"`, `"downtrend"`).
- **Steps:**
  1. Implement `run_intraday_flush_perp()` in `engine.py`.
  2. Register `"intraday_flush_perp"` in `sleeves.py` and wire dispatch + optional `daily_gate` in `service._execute_candidate()`.
  3. Add unit tests in `tests/backtest/test_intraday_perp.py`.
- **Tests (`tests/backtest/test_intraday_perp.py`):**
  - Worst-case intrabar test: bar touching both stop and TP exits at **stop** with taker fee + slippage.
  - Short squeeze fill + TP profit test verifies positive realized PnL and positive funding credit when `funding_daily > 0`.
  - Causality test: mutating bars after `t` leaves `equity[:t]` and trades `<= t` identical.
  - End-to-end `execute_backtest("intraday_flush_perp", fee_tier="adv2_fut", execution_mode="mixed", combine_core=True)` passes all structural checks and returns all 6 gates + `combined_core`.
- **Done when:** Checks pass (`ruff`, `mypy --strict`, `pytest`); PR pastes CLI output at `adv2_fut` (`maker` and `mixed` modes) with `--combine-core`.
- **Out of scope:** Fetching 15m data or SOL/XRP intraday bars.

---

### P2.8 US session-flow & ETF-window CFM perp sleeve (`intraday_session_flow`)

- **Goal:** Test Track #2 (Part 2): intraday US session / spot-ETF settlement window flows (`13:00–21:00 UTC`, `Mon–Fri`) on CFM perps (`adv2_fut`) with mandatory flat overnight close, conditioned causally on prior-day `coinbase_premium_z` or `etf_flow_streak_5d`.
- **Depends on:** `P2.1`.
- **Devin skills:** `caveman`, `ponytail`.
- **Files:**
  - `src/trader/backtest/engine.py`
  - `src/trader/backtest/sleeves.py`
  - `src/trader/backtest/service.py`
  - `tests/backtest/test_session_flow.py`
- **Interfaces:**
  - `sleeves.session_flow_signal(closes: pd.DataFrame, external: pd.DataFrame, *, mode: Literal["unconditional_long", "premium_cond", "etf_flow_cond"] = "premium_cond", z_threshold: float = 0.5, allow_short: bool = True, regime_filter: str = "all") -> pd.DataFrame`:
    - Pure causal daily signed target weights in `{-1.0, 0.0, +1.0}` per symbol (computed from data `<= D`; engine applies `shift(1)` to day `D`'s US session so day `D` reads strictly `<= D-1`).
    - `"unconditional_long"`: `+1.0` on every regime-eligible day.
    - `"premium_cond"`: `+1.0` when `coinbase_premium_z >= z_threshold`, `-1.0` when `allow_short` and `coinbase_premium_z <= -z_threshold`, else `0.0`.
    - `"etf_flow_cond"`: `+1.0` when `etf_flow_streak_5d >= z_threshold`, `-1.0` when `allow_short` and `etf_flow_streak_5d <= -z_threshold`, else `0.0` (`NaN` pre-ETF dates stay `0.0`).
    - Respects `regime_filter in ("all", "uptrend", "mixed", "downtrend", "non_uptrend")`.
  - `engine.run_intraday_session_flow(bars: dict[str, pd.DataFrame], daily_signal: pd.DataFrame, cost: CostModel, *, entry_hour_utc: int = 13, exit_hour_utc: int = 21, max_weight: float = 0.50, weekdays_only: bool = True) -> BacktestResult`:
    - Operates on 1h bars (`bars`). Shift `daily_signal` by 1 calendar day (`shift(1)`) so day `D` session reads only `<= D-1`.
    - On each eligible UTC date (`day_of_week < 5` if `weekdays_only`):
      - Open at `open` of bar `hour == entry_hour_utc` with per-symbol signed weight `(sig[s] / n_active) * max_weight`, paying `cost.taker_fee + cost.slippage`, emitting `TradeFill(..., closing=False)`.
      - Close flat at `close` of bar `hour == exit_hour_utc - 1` (the `20:00..21:00 UTC` bar close), paying `cost.taker_fee + cost.slippage`, emitting `TradeFill(..., closing=True)`.
      - Outside `[entry_hour_utc, exit_hour_utc)` and on weekends, position is strictly `0.0` (`exposure == 0.0`, `gross_exposure == 0.0`).
  - Preset `"intraday_session_flow"` in `CANDIDATE_PRESETS` (`kind: "intraday"`, `requires: ["intraday", "external_factors"]`, `default_fee_tier: "adv2_fut"`, defaults: `mode="premium_cond"`, `z_threshold=0.5`, `allow_short=True`, `regime_filter="all"`, `entry_hour_utc=13`, `exit_hour_utc=21`, `max_weight=0.50`, `weekdays_only=True`). Parse `allow_short` and `weekdays_only` via `_as_bool()` in `service.py`.
- **Steps:**
  1. Implement `session_flow_signal()` in `sleeves.py` and `run_intraday_session_flow()` in `engine.py` (using `closing=False/True` on `TradeFill` so `_closing_fills` scores short covers accurately).
  2. Wire `"intraday_session_flow"` in `service._execute_candidate()` (always using 1h bars, no 4h resample).
  3. Add unit tests in `tests/backtest/test_session_flow.py`.
- **Tests (`tests/backtest/test_session_flow.py`):**
  - Zero overnight and weekend exposure: `gross_exposure == 0.0` for all bars with `hour < entry_hour_utc`, `hour >= exit_hour_utc`, or `day_of_week >= 5`.
  - Exact P&L arithmetic on a 5-day synthetic 1h fixture with known `taker_fee + slippage` (including a profitable short session confirming `win_rate == 1.0` and `avg_trade_bps > 0`).
  - Positive-control string-bool test: synthetic negative-premium fixture opens a short with `allow_short="true"` and opens zero shorts with `allow_short="false"`.
  - Causality test: mutating `external_factors` on day `D` does not change day `D`'s US session trades (only `D+1`).
  - End-to-end `execute_backtest("intraday_session_flow", fee_tier="adv2_fut", execution_mode="taker", combine_core=True)` returns all 6 gates + `combined_core`.
- **Done when:** Checks pass (`ruff`, `mypy --strict`, `pytest`); PR pastes CLI output for both `mode="unconditional_long"` and `mode="premium_cond"` at `adv2_fut` (`--exec-mode taker`) with `--combine-core`.
- **Out of scope:** Sub-hour bars, live scheduling, or order execution.

---

### P2.9 4h volatility-expansion breakout CFM perp sleeve (`intraday_vol_breakout_perp`)

- **Goal:** Directly test the falsifiable momentum-continuation hypothesis revealed by `P2.7`'s `-1.88` OOS Sharpe (`~-30 bps/trade` gross across 863 trades, `-0.03` correlation to `regime_composite`): when BTC/ETH bursts through `prev_close ± entry_atr_mult * ATR` on a 4h bar, does trading **with** the breakout impulse survive honest taker stop-entry slippage, conservative worst-case intrabar stops, and `G6_PLACEBO`?
- **Depends on:** `P2.7` (reuses `TradeFill.closing`, `_closing_fills()`, and `_as_bool()`).
- **Devin skills:** `caveman`, `ponytail`.
- **Files:**
  - `src/trader/backtest/engine.py`
  - `src/trader/backtest/sleeves.py`
  - `src/trader/backtest/service.py`
  - `tests/backtest/test_intraday_breakout.py`
- **Interfaces:**
  - `engine.run_intraday_vol_breakout_perp(...) -> BacktestResult` (new function in `engine.py`; do **not** modify `run_intraday_flush_mr` or `run_intraday_flush_perp`):
    ```python
    def run_intraday_vol_breakout_perp(
        bars: dict[str, pd.DataFrame],
        cost: CostModel,
        funding_daily: pd.DataFrame | None = None,
        *,
        entry_mode: Literal["intrabar_stop", "close_confirm"] = "intrabar_stop",
        allow_short: bool = True,
        atr_period: int = 14,
        entry_atr_mult: float = 2.5,
        target_atr_mult: float = 2.0,
        stop_atr_mult: float = 1.0,
        max_hold_bars: int = 6,
        max_weight: float = 0.25,
        entry_slippage_bps: float = 5.0,
        bars_per_day: int = 6,
        daily_gate: pd.Series | None = None,
    ) -> BacktestResult:
    ```
    - **Exact conservative bar-by-bar rules (zero fantasy fills):**
      1. Causal `T-1` triggers: `long_trigger = prev_close + entry_atr_mult * atr_prev`; `short_trigger = prev_close - entry_atr_mult * atr_prev`. If `daily_gate` is provided, allow entries only when `daily_gate` on `(ts.normalize() - 1 day)` is True. Never re-enter a symbol on the same bar it just exited.
      2. **Eligibility before touch check:** `long_eligible = True`, `short_eligible = allow_short`.
         - If `entry_mode == "intrabar_stop"`: `long_touched = long_eligible and bool(bar["high"] >= long_trigger)` and `short_touched = short_eligible and bool(bar["low"] <= short_trigger)`. Skip if both eligible triggers touch in the same bar (`if long_touched and short_touched: continue`). Entry fill price is adverse-slipped stop price: `fill = long_trigger * (1 + slip)` (long) or `short_trigger * (1 - slip)` (short), capped inside `[bar["low"], bar["high"]]`? **Exact rule:** `min(bar["high"], long_trigger * (1 + slip))` if `bar["open"] < long_trigger` else `bar["open"] * (1 + slip)` (handles gap-open through trigger honestly!), symmetric for shorts (`max(bar["low"], short_trigger * (1 - slip))` if `bar["open"] > short_trigger` else `bar["open"] * (1 - slip)`), where `slip = entry_slippage_bps / 10_000`. Charge **`cost.taker_fee + cost.slippage`** on entry!
         - If `entry_mode == "close_confirm"` (zero intrabar ambiguity check!): `long_touched = long_eligible and bool(bar["close"] >= long_trigger)`, `short_touched = short_eligible and bool(bar["close"] <= short_trigger)`. Fill at `bar["close"]` paying `cost.taker_fee + cost.slippage` + adverse `entry_slippage_bps` (`bar["close"] * (1 + side * slip)`).
      3. **Worst-case exit ordering:**
         - `stop = fill - side * stop_atr_mult * atr_prev`, `tp = fill + side * target_atr_mult * atr_prev`.
         - On the entry bar (`held == 0`): **take-profit is NEVER allowed**; for `"intrabar_stop"`, **stop-loss IS checked** against the bar's adverse extreme (`bar["low"] <= stop` for long, `bar["high"] >= stop` for short, exiting at `stop` with taker fee + slippage). For `"close_confirm"`, position opens at bar `close`, so exits begin on bar `i + 1`.
         - On subsequent bars (`held >= 1`): check in strict priority: (1) **stop-loss first** (`taker_fee + slippage`), (2) **take-profit** (`maker_fee` resting TP limit with `5 bps` trade-through, or `taker_fee + slippage` — **use conservative `cost.maker_fee` with `5 bps` trade-through** since TP is a resting limit placed *after* entry!), (3) `held >= max_hold_bars` close at `bar["close"]` (`taker_fee + slippage`).
      4. **Funding & ledger:** identical signed-units ledger, `TradeFill(..., closing=False/True)`, `rate_8h * 3.0 / bars_per_day` funding accrual, and `exposure` / `gross_exposure` / `weights` / `held_weights` as `run_intraday_flush_perp()`.
  - Preset `"intraday_vol_breakout_perp"` in `CANDIDATE_PRESETS` (`kind: "intraday"`, `requires: ["intraday", "funding"]`, `default_fee_tier: "adv2_fut"`, defaults: `bar_tf="4h"`, `entry_mode="intrabar_stop"`, `allow_short=True`, `atr_period=14`, `entry_atr_mult=2.5`, `target_atr_mult=2.0`, `stop_atr_mult=1.0`, `max_hold_hours=24`, `max_weight=0.25`, `entry_slippage_bps=5.0`, `regime_filter="all"`). Parse `allow_short` via `_as_bool()`.
- **Steps:**
  1. Implement `run_intraday_vol_breakout_perp()` in `engine.py`.
  2. Register `"intraday_vol_breakout_perp"` in `sleeves.py` and dispatch in `service._execute_candidate()`.
  3. Add unit tests in `tests/backtest/test_intraday_breakout.py`.
- **Tests (`tests/backtest/test_intraday_breakout.py`):**
  - Worst-case intrabar test: on entry bar (`intrabar_stop`) touching trigger AND stop AND TP, position exits at **stop** (never TP); on a subsequent bar touching both stop and TP, **stop wins**.
  - `"close_confirm"` mode: bar whose `high` pierces trigger but `close < trigger` does NOT enter; bar closing `>= trigger` enters at `close` and never exits on the entry bar.
  - Short breakout + profitable cover reports `win_rate == 1.0` and `avg_trade_bps > 0`; positive-control synthetic test verifies `allow_short="true"` opens a short and `allow_short="false"` opens zero shorts.
  - Causality test: mutating bars after `t` leaves `equity[:t]` and trades `<= t` identical.
  - End-to-end `execute_backtest("intraday_vol_breakout_perp", fee_tier="adv2_fut", execution_mode="taker", combine_core=True)` returns all 6 gates + `combined_core`.
- **Done when:** Checks pass (`ruff`, `mypy --strict`, `pytest`); PR pastes CLI reports at `adv2_fut` (`--exec-mode taker`) with `--combine-core` for **both** `entry_mode="intrabar_stop"` and `entry_mode="close_confirm"`.
- **Out of scope:** Parameter grid search, trailing stops, or SOL/XRP intraday data.

---

## 3. Wave 4 Specifications (Sized for Gemini Hydrogen)

---

### P2.10a Long-debit option structures in `options_engine.py` + `B008` cleanup

- **Goal:** Extend `options_engine.py` to support defined-risk **long debit structures** (`call_debit`, `put_debit`, `long_strangle`) inside the same unified US-hours simulator without changing any existing credit-spread results, and fix the 2 Ruff `B008` warnings in `options_pricing.py`.
- **Depends on:** existing `main` (`P2.4`–`P2.6`).
- **Execution model:** Gemini Hydrogen.
- **Files:**
  - `src/trader/backtest/options_pricing.py`
  - `src/trader/backtest/options_engine.py`
  - `tests/backtest/test_options_debit.py`
- **Interfaces:**
  - `src/trader/backtest/options_pricing.py`:
    - Add module-level singleton `DEFAULT_SURFACE = SkewSurface()` right below `class SkewSurface`.
    - Replace `surface: SkewSurface = SkewSurface()` in `strike_iv()` and `strike_for_delta()` with `surface: SkewSurface = DEFAULT_SURFACE` so `ruff check .` has zero `B008` errors across the whole repo.
  - `src/trader/backtest/options_engine.py`:
    - Expand `Structure = Literal["iron_condor", "put_credit", "call_credit", "call_debit", "put_debit", "long_strangle"]`.
    - Add helper `is_debit_structure(structure: Structure) -> bool`: returns `structure in ("call_debit", "put_debit", "long_strangle")`.
    - Extend `_structure_legs(...)`:
      - `"call_debit"`: **long** call at `short_delta` (primary/inner leg, e.g. `0.35Δ`, `is_short=False`), **short** call at `wing_delta` (further OTM cap, e.g. `0.15Δ`, `is_short=True`). Validate `short_delta > wing_delta` for vertical debit spreads.
      - `"put_debit"`: **long** put at `short_delta` (`is_short=False`), **short** put at `wing_delta` (`is_short=True`).
      - `"long_strangle"`: **long** put at `short_delta` (`is_short=False`) AND **long** call at `short_delta` (`is_short=False`) — zero short legs (`wing_delta` unused).
    - **Exact unified debit accounting inside `run_defined_risk_options()` (keep credit paths 100% bit-for-bit identical!):**
      - Recall `_close_debit(legs, mids) = sum(short_mids) - sum(long_mids)`.
      - For debit structures, `credit_per_unit = _close_debit(legs, mids)` is **negative**, so `debit_per_unit = -credit_per_unit > 0.0`.
      - **Entry eligibility:** for credit structures keep `credit_per_unit > entry_cost_per_unit`; for debit structures require `debit_per_unit > 0.0`.
      - **Max-loss sizing:** for debit structures, 100% of premium paid + entry fee is the exact max loss:
        - `max_loss_per_unit = debit_per_unit + entry_cost_per_unit`
        - `collateral_per_unit = debit_per_unit` (store in `pos.width` or a dedicated `pos.risk_notional_per_unit` so `exposure[t] = pos.units * pos.risk_notional_per_unit / nav_equity[t]` and `turnover[t]` stay well-defined even for `long_strangle` where `_width(legs)` has no spread pair!)
        - `units = (max_loss_pct * nav) / max_loss_per_unit` (capped at `nav / max_loss_per_unit`).
      - **Entry cash & MTM & Exit PnL:** `cash += units * credit_per_unit - entry_fee` subtracts `units * debit_per_unit + entry_fee`; `nav_equity[t] = cash - pos.units * pos.close_debit_per_unit` adds current liquidation value (`-close_debit_per_unit`); `realized_pnl = pos.units * (pos.credit_per_unit - pos.close_debit_per_unit) - pos.entry_fee - exit_fee` equals `units * (exit_value - debit_per_unit) - entry_fee - exit_fee`!
      - **Take-profit condition:**
        - Credit (`pos.credit_per_unit > 0.0`): keep exact existing `pos.credit_per_unit - pos.close_debit_per_unit - full_exit_cost >= take_profit_pct * pos.credit_per_unit`.
        - Debit (`pos.credit_per_unit < 0.0`): `debit = -pos.credit_per_unit`; trigger TP when `(-pos.close_debit_per_unit - debit - full_exit_cost) >= take_profit_pct * debit` (e.g., `take_profit_pct=1.0` takes profit at +100% net gain = 2× premium paid).
      - **Expiry & early-assignment:** identical! For `long_strangle` (zero short legs), `deep_short` is naturally `False` (`assignments == 0`). At expiry, ITM legs pay `cost.leg_cost(m, spot)`, OTM legs expire worthless with `0.0` exit fee.
- **Steps:**
  1. Fix `B008` in `options_pricing.py` with `DEFAULT_SURFACE`.
  2. Extend `Structure`, `_structure_legs()`, and `run_defined_risk_options()` in `options_engine.py`.
  3. Write unit tests in `tests/backtest/test_options_debit.py` and confirm all existing `test_options_engine.py` and `test_vol_vrp_preset.py` tests pass identically.
- **Tests (`tests/backtest/test_options_debit.py`):**
  - `long_strangle` on flat spot expires worthless with realized loss strictly bounded by `-(max_loss_pct * entry_equity) - 1e-6` and `assignments == 0`.
  - `long_strangle` on a `+30%` jump finishes with large positive realized PnL (`> 2 * max_loss_pct * entry_equity`), and hits early TP when `take_profit_pct=1.0`.
  - `call_debit` on a `+25%` rally caps payout at `(K_short - K_long) * units`, and on a `-30%` crash loses at most `max_loss_pct * entry_equity`.
  - `put_debit` profits on a `-25%` drop and caps loss on a `+30%` rally.
  - Strict causality test on `long_strangle`: mutating `spot_us` and `dvol` after day `t` leaves `nav_equity[:t]` and trades `<= t` identical.
- **Done when:** `ruff check .` (0 errors repo-wide!), `ruff format --check .`, `mypy src/trader` (on CI), and `pytest tests/backtest/test_options_debit.py tests/backtest/test_options_engine.py tests/backtest/test_vol_vrp_preset.py` all pass.
- **Out of scope:** New candidate presets or `service.py` changes (handled in `P2.10b`).

---

### P2.10b Family B long-convexity presets (`vol_funding_call_debit` & `vol_cheap_strangle`)

- **Goal:** Run **Research Gate 3** by registering two zero-grid-search Family B long-convexity presets backed by our Factor Board & Gate 2 diagnostics:
  1. **`vol_funding_call_debit` (Hypothesis B1):** ETH `downtrend` + extreme negative funding (`funding_zscore <= -1.5`) → 7-DTE call debit spread (`35Δ / 15Δ`) to capture violent short squeezes with capped downside.
  2. **`vol_cheap_strangle` (Hypothesis B2):** `mixed` + cheap implied vol (`dvol_pct <= 0.25`, `max_dvol=0.60`) → 14-DTE `25Δ` long strangle (the exact complement of `vol_vrp_condor`'s `dvol_pct >= 0.50`).
- **Depends on:** `P2.10a`.
- **Execution model:** Gemini Hydrogen.
- **Files:**
  - `src/trader/backtest/sleeves.py`
  - `src/trader/backtest/service.py`
  - `src/trader/backtest/__main__.py`
  - `tests/backtest/test_family_b_presets.py`
- **Interfaces:**
  - `sleeves.vol_funding_call_debit_signal(closes: pd.DataFrame, funding: pd.DataFrame, *, symbol: str = "ETH-USD", allowed_regimes: tuple[str, ...] = ("downtrend",), funding_short: int = 3, funding_lookback: int = 30, max_funding_z: float = -1.5) -> pd.Series`:
    - Pure causal daily boolean Series on `closes.index`:
      1. BTC-anchored regime (`rules_on(regime_anchor(closes)).map(regime.trend)`) in `allowed_regimes`.
      2. `f = funding[symbol].reindex(closes.index).astype(float)`; `z = (f.rolling(funding_short, min_periods=1).mean() - f.rolling(funding_lookback, min_periods=funding_short).mean()) / f.rolling(funding_lookback, min_periods=2).std()`; require `z <= max_funding_z` (matches `factors._funding_zscore`!).
  - `sleeves.vol_cheap_strangle_signal(closes: pd.DataFrame, dvol: pd.DataFrame, *, symbol: str = "BTC-USD", allowed_regimes: tuple[str, ...] = ("mixed",), max_dvol: float = 0.60, max_dvol_pct: float = 0.25, dvol_pct_lookback: int = 252) -> pd.Series`:
    - Pure causal daily boolean Series on `closes.index`:
      1. BTC-anchored regime in `allowed_regimes`.
      2. `dvol_col = dvol[f"{symbol}_dvol_close"].reindex(closes.index).astype(float)`; require `dvol_col <= max_dvol` AND `dvol_col.rolling(dvol_pct_lookback, min_periods=30).rank(pct=True) <= max_dvol_pct`.
  - Register both presets in `CANDIDATE_PRESETS` (`sleeves.py`):
    - `"vol_funding_call_debit"`: `kind="options"`, `requires=["intraday", "vol_index", "funding"]`, defaults: `structure="call_debit"`, `dte_days=7`, `short_delta=0.35`, `wing_delta=0.15`, `max_loss_pct=0.02`, `take_profit_pct=1.0`, `allowed_regimes="downtrend"`, `funding_short=3`, `funding_lookback=30`, `max_funding_z=-1.5`, `spread_pct=0.06`, `collateral_apy=0.0`.
    - `"vol_cheap_strangle"`: `kind="options"`, `requires=["intraday", "vol_index"]`, defaults: `structure="long_strangle"`, `dte_days=14`, `short_delta=0.25`, `wing_delta=0.10`, `max_loss_pct=0.02`, `take_profit_pct=1.0`, `allowed_regimes="mixed"`, `max_dvol=0.60`, `max_dvol_pct=0.25`, `dvol_pct_lookback=252`, `spread_pct=0.06`, `collateral_apy=0.0`.
  - Dispatch in `service._execute_options_candidate()`:
    - Branch on `params.strategy_sleeve` (`"vol_vrp_condor"`, `"vol_funding_call_debit"`, `"vol_cheap_strangle"`) to construct `signal` cleanly (pass `funding_df` into `_execute_options_candidate`).
    - **Portfolio blend accuracy fix:** In `_compact()`, pass `result` (not `metric_result`) into `_combine_core(params, result, ...)` when `options_payload is not None` so `collateral_apy=0.04` accurately reflects `IBIT + SGOV` in `combined_core`, while keeping `splits`, `oos_regimes`, `options_metrics`, and all `G1–G6` gates strictly on `metric_result` (`nav_equity`, ex-yield!).
    - Keep the exact 6 gate keys required by `test_each_candidate_preset_runs`.
- **Steps:**
  1. Add both signal functions and presets to `sleeves.py`.
  2. Update `_execute_options_candidate()` and `_compact()` in `service.py`.
  3. Add tests in `tests/backtest/test_family_b_presets.py`.
- **Tests (`tests/backtest/test_family_b_presets.py`):**
  - Causality test on both `vol_funding_call_debit_signal()` and `vol_cheap_strangle_signal()`: mutating inputs after day `D` leaves `signal.loc[:D]` identical.
  - End-to-end `execute_backtest()` for both presets (`combine_core=True`) returns `data_status="ok"`, all 6 standard gate keys, `options_metrics`, and `combined_core`.
  - Verify `collateral_apy=0.04` increases `combined_core["oos_cagr"]` while leaving `splits["oos_2024_plus"]["cagr"]` (ex-yield `nav_equity`) unchanged.
  - Existing `test_candidates.py` and `test_vol_vrp_preset.py` pass without modification.
- **Done when:** Checks pass (`ruff`, `mypy --strict`, `pytest`); PR pastes CLI outputs for:
  - PowerShell:
    - `python -m trader.backtest --strategy vol_funding_call_debit --assets ETH --start 2021-04-01 --end 2026-11-28 --combine-core` *(note: verify `--assets` passes `asset_universe=["ETH-USD"]` or wire `--assets` into single-strategy CLI if not yet wired!)*
    - `python -m trader.backtest --strategy vol_cheap_strangle --start 2021-04-01 --end 2026-11-28 --combine-core`
    *(Check `__main__.py`: if `--assets` is only used by `--factor-board` today, wire `--assets` into `BacktestParams(asset_universe=[f"{a}-USD" ...])` when explicitly passed on single-strategy CLI runs—defaulting to `["BTC-USD", "ETH-USD"]` so existing CLI behavior is unchanged!)*
- **Out of scope:** Multi-asset combined volatility switcher portfolio (only build if Gate 3 passes).

> **🛑 RESEARCH GATE 3 (Owner Decision):** Review `P2.10b` CLI outputs. Do either `vol_funding_call_debit` (ETH `downtrend`) or `vol_cheap_strangle` (`mixed` low-DVOL) produce positive OOS Sharpe, positive skew, and `p_gate <= 0.05`?

---

### P2.11 Real 2-year `IBIT`/`ETHA` option chain replay & reconciliation validator (`options_chain.py`)

- **Goal:** Build a vendor-agnostic **real EOD option chain replay & reconciliation harness** so we can drop in real historical `IBIT` (or `ETHA`) EOD bid/ask option chains (`2024-11-19..2026-11-30`) from Polygon/Massive, ThetaData, CBOE, or IBKR and verify whether `vol_vrp_condor`'s `0.85` OOS Sharpe holds on **actual quoted bid/ask prices** vs. our parametric DVOL+skew model.
- **Depends on:** `P2.6` (independent of `P2.10` and `P2.12`).
- **Execution model:** Gemini Hydrogen.
- **Files:**
  - `src/trader/backtest/options_chain.py`
  - `scripts/normalize_ibit_chain.py`
  - `tests/backtest/test_options_chain.py`
- **Interfaces:**
  - Canonical normalized EOD chain CSV schema (`src/trader/backtest/data/ibit_options_eod.csv`, optional/uncommitted when sourced from paid feeds):
    - Required columns: `date,expiry,side,strike,bid,ask,delta,iv,spot`
    - Conventions: `date` and `expiry` ISO `YYYY-MM-DD`; `side` in `{"call", "put"}`; `bid`, `ask`, `strike`, `spot` float USD; `delta` signed float (`[-1, 0]` put, `[0, 1]` call); `iv` decimal annualized vol.
  - `options_chain.load_chain(path: Path) -> pd.DataFrame`: validates required columns, parses dates, drops rows with `ask < bid` or `ask <= 0` or non-finite `strike`/`spot`, sorts by `(date, expiry, side, strike)`.
  - `options_chain.select_chain_legs(day_chain: pd.DataFrame, *, structure: Structure, dte_days: int, short_delta: float, wing_delta: float, dte_tolerance: int = 3) -> tuple[pd.Timestamp, list[pd.Series]] | None`:
    - Picks the expiry closest to `date + dte_days` within `[dte_days - dte_tolerance, dte_days + dte_tolerance]` (or nearest `>= dte_days`).
    - Picks each leg by minimizing `abs(abs(row["delta"]) - target_delta)` on the chosen expiry & `side` (skipping quotes with `bid <= 0` for short legs unless no better strike exists). Returns `None` if any required leg is missing or strikes collapse (`put_long >= put_short` or `call_short >= call_long`).
  - `options_chain.run_real_chain_options(chain: pd.DataFrame, entry_signal: pd.Series, *, symbol: str = "IBIT", structure: Structure = "iron_condor", dte_days: int = 7, short_delta: float = 0.20, wing_delta: float = 0.10, max_loss_pct: float = 0.02, take_profit_pct: float = 0.50, fill_slippage_frac: float = 0.50, commission_per_contract: float = 0.65, early_assign_delta: float = 0.85, start: str | None = None, end: str | None = None) -> tuple[OptionsRunMeta, dict[str, float]]`:
    - `fill_slippage_frac`: `0.50` = cross full half-spread (sell at `bid`, buy at `ask`); `0.25` = limit fill halfway between mid and touch; `0.0` = mid-price upper bound.
    - Exact fill pricing: short leg opens at `mid - fill_slippage_frac * (ask - bid)`, long leg opens at `mid + fill_slippage_frac * (ask - bid)`; opposite on close; at expiry, settles at exact intrinsic value `max(spot - K, 0)` / `max(K - spot, 0)` with `$0` exit spread on OTM legs and `commission_per_contract` on ITM assignments.
    - Returns `(OptionsRunMeta, chain_diagnostics)` where `chain_diagnostics` reports:
      - `cycles_opened`, `cycles_skipped_missing_quote`, `median_credit_pct_spot`, `median_effective_half_spread_pct_mid` (actual `(ask - bid) / (2 * mid)` across traded legs — direct check against our `0.06` assumption in `OptionsCostModel`!), `assignments`.
  - `options_chain.reconcile_model_vs_chain(chain_meta: OptionsRunMeta, model_meta: OptionsRunMeta, chain_diag: dict[str, float]) -> dict[str, float]`:
    - Aligns both equity curves and cycle returns on the overlapping date range (`max(start_a, start_b)..min(end_a, end_b)`), returning: `overlap_days`, `model_cagr`, `chain_cagr`, `model_sharpe`, `chain_sharpe`, `model_max_dd`, `chain_max_dd`, `cycle_return_corr`, `median_credit_pct_spot`, `median_effective_half_spread_pct_mid`.
  - `scripts/normalize_ibit_chain.py`: CLI tool (`--input <csv> --format polygon|thetadata|generic --output src/trader/backtest/data/ibit_options_eod.csv` plus `--reconcile` flag to print the side-by-side Markdown reconciliation table against `vol_vrp_condor`). Zero API keys hardcoded; operates purely on local CSV files.
- **Steps:**
  1. Implement `options_chain.py` (`load_chain`, `select_chain_legs`, `run_real_chain_options`, `reconcile_model_vs_chain`).
  2. Implement `scripts/normalize_ibit_chain.py` (with `--reconcile` Markdown report).
  3. Write deterministic synthetic-chain unit tests in `tests/backtest/test_options_chain.py` (CI must pass with zero external CSVs!).
- **Tests (`tests/backtest/test_options_chain.py`):**
  - Generate a synthetic 40-day EOD option chain from `options_pricing.bs_price` + known 6% half-spread and run BOTH `run_real_chain_options(fill_slippage_frac=0.50)` and `options_engine.run_defined_risk_options()`: verify `cycle_return_corr > 0.95` and `median_effective_half_spread_pct_mid == pytest.approx(0.06, abs=0.005)`.
  - `fill_slippage_frac=0.50` produces strictly lower final NAV than `fill_slippage_frac=0.0`.
  - Missing quotes / crossed markets (`ask < bid`) are cleanly dropped and skipped without crashing.
  - Defined-risk bound: `-40%` overnight crash never loses more than `max_loss_pct * entry_equity` (plus commission).
  - Causality test: mutating chain quotes and `entry_signal` after day `t` leaves `nav_equity[:t]` identical.
- **Done when:** Checks pass (`ruff`, `mypy --strict`, `pytest`); PR includes PowerShell and Unix usage commands for `scripts/normalize_ibit_chain.py --reconcile`.
- **Out of scope:** Committing paid vendor CSVs to Git or adding paid API clients.

---

### P2.12a Multi-asset 1h intraday fetcher (`SOL-USD`, `XRP-USD` CFM nano perps)

- **Goal:** Fetch free Binance 1h OHLC bars for `SOL-USD` and `XRP-USD` (`2020-08-11..present`, matching Coinbase CFM's `nano BTC/ETH/SOL/XRP` perpetuals) into a separate file `src/trader/backtest/data/cfm_alt_intraday_1h.csv` (leaving `btc_eth_intraday_1h.csv` 100% untouched) and merge it transparently in `service.load_intraday()` when present.
- **Depends on:** existing `main` (independent of `P2.10` and `P2.11`).
- **Execution model:** Gemini Hydrogen.
- **Files:**
  - `scripts/fetch_backtest_data.py`
  - `src/trader/backtest/service.py`
  - `src/trader/backtest/data/cfm_alt_intraday_1h.csv` (generated)
  - `tests/backtest/test_cfm_alt_intraday.py`
- **Interfaces:**
  - `scripts/fetch_backtest_data.py`:
    - `ALT_INTRADAY_PAIRS = {"SOLUSDT": "SOL-USD", "XRPUSDT": "XRP-USD"}`
    - `ALT_INTRADAY_OUT = OUT.parent / "cfm_alt_intraday_1h.csv"`
    - `write_intraday_alts(clock: Clock | None = None) -> None`: reuses `fetch_intraday()` (same `timestamp, <SYM>_{open,high,low,close}` format, closed 1h UTC bars only, no forward-filling).
    - Add `--intraday-alts` CLI flag in `main()`.
  - `src/trader/backtest/service.py`:
    - `ALT_INTRADAY_CSV = DATA_DIR / "cfm_alt_intraday_1h.csv"`
    - In `load_intraday(path: Path = INTRADAY_CSV) -> dict[str, pd.DataFrame] | None`: when `path == INTRADAY_CSV` and `ALT_INTRADAY_CSV.exists()`, also load `ALT_INTRADAY_CSV` and merge any symbols not already in `out` (when a caller passes a custom `path`, read ONLY that `path` so existing monkeypatched tests stay isolated!).
    - In `_execute_candidate()` (`service.py` line ~1012): replace the hardcoded `if s in [f"{a}-USD" for a in ("BTC", "ETH")]` filter for `intraday_flush_perp`, `intraday_vol_breakout_perp`, and `intraday_session_flow` with `if s in set(params.asset_universe)` (keeping `intraday_flush_mr` on `BTC`/`ETH` if unchanged, or using `params.asset_universe` cleanly).
    - Add `("intraday_alts", ALT_INTRADAY_CSV)` to `data_availability()`.
- **Steps:**
  1. Add `ALT_INTRADAY_PAIRS`, `write_intraday_alts()`, and `--intraday-alts` to `scripts/fetch_backtest_data.py`.
  2. Update `load_intraday()`, `data_availability()`, and the intraday asset filter in `service.py`.
  3. Run `python scripts/fetch_backtest_data.py --intraday-alts` to generate `cfm_alt_intraday_1h.csv`.
  4. Write unit tests in `tests/backtest/test_cfm_alt_intraday.py`.
- **Tests (`tests/backtest/test_cfm_alt_intraday.py`):**
  - Mocked `write_intraday_alts()` writes valid `SOL-USD` and `XRP-USD` OHLC columns with no still-open bar.
  - `load_intraday()` returns `{"BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD"}` when both CSVs exist, and returns only custom-file symbols when a custom `path` is passed.
  - `execute_backtest(strategy_sleeve="intraday_vol_breakout_perp", asset_universe=["SOL-USD"], ...)` runs cleanly without returning `"missing"`.
  - Existing `test_candidates.py`, `test_intraday_perp.py`, and `test_intraday_breakout.py` pass unchanged.
- **Done when:** Checks pass (`ruff`, `mypy --strict`, `pytest`); PR quotes row count and date span of `SOL-USD` and `XRP-USD` in `cfm_alt_intraday_1h.csv`.
- **Out of scope:** Breakout exit-mode changes (handled in `P2.12b`).

---

### P2.12b Trailing-stop & vol-targeted `close_confirm` breakout upgrade

- **Goal:** Run **Research Gate 4** by testing one clean structural upgrade to `P2.9`'s `close_confirm` breakout (`p = 0.005`, `+44 bps/trade` on ETH `non_uptrend`): replacing the capped `2.0 ATR` take-profit with a causal **ATR trailing stop** (letting fat-tail ETH/SOL/XRP breakout waves run) plus optional inverse-ATR risk sizing.
- **Depends on:** `P2.12a`.
- **Execution model:** Gemini Hydrogen.
- **Files:**
  - `src/trader/backtest/engine.py`
  - `src/trader/backtest/sleeves.py`
  - `src/trader/backtest/service.py`
  - `tests/backtest/test_trailing_breakout.py`
- **Interfaces:**
  - Extend `engine.run_intraday_vol_breakout_perp()` with strictly backward-compatible keyword arguments (defaults keep every existing `P2.9` run bit-for-bit identical!):
    - `exit_mode: Literal["fixed_tp", "trailing_stop"] = "fixed_tp"`
    - `trail_atr_mult: float = 1.5` (used only when `exit_mode == "trailing_stop"`)
    - `risk_per_trade: float | None = None` (when set, e.g. `0.01` = 1% equity risk to initial stop, compute `stop_dist_pct = (stop_atr_mult * float(atr_prev)) / fill`; `notional = min(max_weight * e_prev, (risk_per_trade * e_prev) / max(stop_dist_pct, 1e-6))`, still capped at `cash` for longs!)
  - **Exact causal trailing-stop mechanics (zero intrabar lookahead!):**
    - Validate `exit_mode in ("fixed_tp", "trailing_stop")` (raise `ValueError` otherwise).
    - When `exit_mode == "trailing_stop"`:
      - Do **not** check fixed `tp_hit` on subsequent bars; check only (1) `stop_hit` (`bar["low"] <= pos["stop"]` for long, `bar["high"] >= pos["stop"]` for short; exit at `pos["stop"]` with `taker_rate`), (2) `held >= max_hold_bars` (exit at `bar["close"]` with `taker_rate`).
      - **After** the exit check on each bar `i` where a position remains open (including end of entry bar `close_confirm`), ratchet `pos["stop"]` using the **just-closed bar `i`** for use starting on bar `i + 1`:
        - Long: `pos["stop"] = max(pos["stop"], float(bar["high"]) - trail_atr_mult * float(atr_now))` (fallback to `atr_prev` if `atr_now` is NaN).
        - Short: `pos["stop"] = min(pos["stop"], float(bar["low"]) + trail_atr_mult * float(atr_now))`.
      - Because the ratchet happens *after* bar `i`'s exit check, bar `i`'s high never retroactively stops out bar `i`'s own low (100% causal!).
  - Update `"intraday_vol_breakout_perp"` defaults & bounds in `sleeves.py`:
    - Add `"exit_mode": "fixed_tp"`, `"trail_atr_mult": 1.5`, `"risk_per_trade": None` to `defaults` (so existing default calls stay 100% unchanged!) and add bounds `"exit_mode": ["fixed_tp", "trailing_stop"]`, `"trail_atr_mult": [0.5, 4.0]`, `"max_hold_hours": [24, 72]`.
  - Wire `exit_mode`, `trail_atr_mult`, and `risk_per_trade` in `service._execute_candidate()`.
  - **Fix multi-asset index alignment in `run_intraday_vol_breakout_perp()`:** Since `SOL-USD` starts `2020-08-11` while `BTC-USD`/`ETH-USD` start `2020-01-01`, build `idx` as the sorted union of indices across `bars` (`pd.DatetimeIndex(sorted({ts for f in bars.values() for ts in f.index}))`), and guard `if ts not in bars[s].index: continue` inside exit/entry/funding/mark loops (keeping last seen mark price if a bar is missing, just like `run_intraday_session_flow()`!).
- **Steps:**
  1. Add `exit_mode`, `trail_atr_mult`, `risk_per_trade`, and multi-asset union-index handling to `run_intraday_vol_breakout_perp()` in `engine.py`.
  2. Add new optional params to `sleeves.py` and `service.py`.
  3. Add unit tests in `tests/backtest/test_trailing_breakout.py`.
- **Tests (`tests/backtest/test_trailing_breakout.py`):**
  - Trailing-stop captures a 4-bar +8 ATR rally far past `target_atr_mult=2.0`, ratchets stop monotonically upward on each closed bar, and exits on the reversal bar at the exact trailed stop price.
  - Trailing-stop never ratchets backward (stop only moves in favorable direction) and never triggers retroactively on the same bar that set the new high.
  - `risk_per_trade=0.01` scales notional down inversely with ATR (higher-ATR synthetic series opens smaller notional than lower-ATR series, bounded by `max_weight`).
  - Mixed-listing-date multi-asset test (`ETH-USD` starting Jan 2020 + `SOL-USD` starting Aug 2020) runs cleanly with zero `KeyError` and zero pre-listing trades in `SOL-USD`.
  - Existing `tests/backtest/test_intraday_breakout.py` passes identically.
- **Done when:** Checks pass (`ruff`, `mypy --strict`, `pytest`); PR pastes CLI reports at `adv2_fut` (`--exec-mode taker`, `--combine-core`) for:
  - ETH-only `non_uptrend`: `{"entry_mode":"close_confirm","exit_mode":"trailing_stop","max_hold_hours":72,"regime_filter":"non_uptrend"}`
  - ETH+SOL+XRP `non_uptrend`: same params with `--assets ETH,SOL,XRP` (or `asset_universe=["ETH-USD","SOL-USD","XRP-USD"]`)
  - ETH+SOL+XRP `all` regimes: same params with `"regime_filter":"all"`
- **Out of scope:** Grid search over ATR multipliers or live CFM order execution.

> **🛑 RESEARCH GATE 4 (Owner Decision):** If ETH/SOL/XRP trailing `close_confirm` breakout clears `G1_OOS_SHARPE >= 0.75`, `G6_PLACEBO <= 0.05`, and improves 80/20 core Calmar, advance it alongside `vol_vrp_condor`; otherwise close out Track #2 (intraday perps) cleanly and focus all Phase 3 live/paper engineering on the Options Volatility Sleeve (`vol_vrp_condor` + any Gate 3 survivor).

---

### P2.12c Hotfix: Gap-aware stop fills & causal close-trailed stop in `run_intraday_vol_breakout_perp`

- **Goal:** Eliminate the phantom gap-through stop-fill bug discovered during the Research Gate 4 forensic audit (where ratcheting off `bar["high"]`/`bar["low"]` on a reversal wick — including the `close_confirm` entry bar — placed `pos["stop"]` past `bar["close"]`, and the next bar's `stop_hit` filled at the phantom `pos["stop"]` price rather than `bar["open"]`).
- **Depends on:** `P2.12b` (merged on `main`).
- **Execution model:** Gemini Hydrogen.
- **Files:**
  - `src/trader/backtest/engine.py`
  - `tests/backtest/test_trailing_breakout.py`
- **Interfaces:**
  - In `engine.run_intraday_vol_breakout_perp()`:
    1. **Honest gap-aware stop exit price:** On every subsequent bar where `stop_hit` is True (both `fixed_tp` and `trailing_stop` modes), fill at the worse of `bar["open"]` and `pos["stop"]`:
       - Long (`pos["side"] > 0`): `stop_px = min(float(bar["open"]), pos["stop"])`
       - Short (`pos["side"] < 0`): `stop_px = max(float(bar["open"]), pos["stop"])`
       Pass `stop_px` to `_close(ts, s, pos, stop_px, taker_rate)`.
    2. **No pre-entry wick ratchet on `close_confirm`:** Only call `_ratchet_stop()` at the end of the entry bar when `entry_mode == "intrabar_stop"` (when `entry_mode == "close_confirm"`, entry occurs at `bar["close"]`, so that bar's intrabar wick predates entry).
    3. **Close-referenced trailing stop:** In `_ratchet_stop()`, reference `float(bar["close"])` instead of `bar["high"]`/`bar["low"]`:
       - Long: `pos["stop"] = max(pos["stop"], float(bar["close"]) - trail_atr_mult * atr_val)`
       - Short: `pos["stop"] = min(pos["stop"], float(bar["close"]) + trail_atr_mult * atr_val)`
       This guarantees a newly ratcheted stop never leaps past the bar's closing price on a reversal wick.
- **Steps:**
  1. Update `stop_hit` exit pricing, entry-bar ratchet guard, and `_ratchet_stop()` in `src/trader/backtest/engine.py`.
  2. Update `tests/backtest/test_trailing_breakout.py` for close-referenced trailing stop math and add a dedicated regression test (`test_stop_fill_never_beats_bar_open_on_gap_through`) verifying that when `bar["open"]` gaps past `pos["stop"]`, the exit fills at `bar["open"]` (never better).
  3. Confirm existing `tests/backtest/test_intraday_breakout.py` and `tests/backtest/test_candidates.py` pass unchanged.
- **Tests (`tests/backtest/test_trailing_breakout.py`):**
  - Existing rally-capture, monotonic-ratchet, `risk_per_trade`, union-index, and invalid-mode tests pass (updated for close-trailed stop formula).
  - New gap-through regression test: long position with `stop = 105.0`, next bar opens at `100.0` (`low = 99.0`) -> exit fills at `100.0`, NOT `105.0`; mirror check for short position gapping up past stop -> fills at `bar["open"]`.
  - New `close_confirm` entry-bar test: bar 20 has a huge wick (`low = 80.0`, `close = 95.0`) -> entry stop stays at `fill + stop_atr_mult * atr_prev` (never ratcheted below `close` by pre-entry wick).
- **Done when:** `ruff check .`, `ruff format --check .`, `mypy src/trader` (CI), and `pytest tests/backtest/test_trailing_breakout.py tests/backtest/test_intraday_breakout.py tests/backtest/test_candidates.py` all pass.
- **Out of scope:** Changing `fixed_tp` default behavior on non-gapping bars or editing live modules.

