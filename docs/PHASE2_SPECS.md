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
           P2.8 (US session-flow / ETF-window CFM perp sleeve)
           P2.9 (4h Volatility-expansion breakout CFM perp sleeve)
```

### Recommended Devin Skills per Spec
| Spec | Branch Slug | Skills | ~Scope |
|---|---|---|---|
| `P2.1` | `devin/p2.1-harness-plumbing` | `caveman`, `caveman-compress`, `ponytail` | ~150 LOC + tests |
| `P2.2` | `devin/p2.2-deribit-dvol-fetcher` | `caveman` | ~120 LOC + CSV + tests |
| `P2.3` | `devin/p2.3-vrp-factor-board` | `caveman`, `caveman-compress` | ~140 LOC + tests |
| `P2.4` | `devin/p2.4-options-pricing-costs` | `caveman` | ~180 LOC + tests |
| `P2.5` | `devin/p2.5-options-engine` | `caveman`, `ponytail` | ~220 LOC + tests |
| `P2.6` | `devin/p2.6-vol-vrp-condor` | `caveman`, `caveman-compress`, `ponytail` | ~190 LOC + tests |
| `P2.7` | `devin/p2.7-intraday-flush-perp` | `caveman`, `ponytail` | ~180 LOC + tests |
| `P2.8` | `devin/p2.8-intraday-session-flow` | `caveman`, `ponytail` | ~160 LOC + tests |
| `P2.9` | `devin/p2.9-intraday-vol-breakout` | `caveman`, `ponytail` | ~180 LOC + tests |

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
