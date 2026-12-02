# Backtesting & Research History (`babcoccl/trader`)

Concise permanent record of every strategy, factor, and execution study conducted across the history of this repository. Keep this updated whenever a new hypothesis passes or is killed so future sessions never re-test dead ideas or forget cumulative trial count (`N_trials`).

---

## 1. Current Production / Shadow Champions (Only Survivors)

| Sleeve | Status | Market / Venue | Core Thesis (Structural Edge) | OOS Performance (`2022–2026`) | Core Blend / Validation |
|---|---|---|---|---|---|
| **`regime_composite`** (`50_200`, `vol_target=0.40`, `band=0.20`, `mixed=dip`, `downtrend=cash`) | **Deployed (Paper, Unattended)** | `BTC-USD`, `ETH-USD` Spot (Bitstamp / Coinbase) | Long-only macro trend in uptrends, dip-buy in mixed, **cash in downtrends** (~76.5% flat OOS). | `21.2%` CAGR, `1.09` Sharpe, `-22.2%` MaxDD, `0.96` Calmar ex-yield (`25.0%` CAGR / `1.18` Calmar with `4%` idle-cash APY). | Locked baseline core. |
| **`vol_vrp_condor`** (`mixed`, `min_dvol=0.45`, `min_dvol_pct=0.50`, 7-DTE 20Δ/10Δ iron condor, 5% risk, 50% TP, 4% T-bill collateral) | **Deployed (Shadow Sleeve)** | `IBIT` Options (BTC-USD / Deribit DVOL signal) | Harvests structural Volatility Risk Premium (VRP) when implied vol is elevated and market is non-trending; stays flat in crashes. | `0.70` IS / `0.84` OOS Sharpe, `1.29` Sortino, **`+0.41` skew**, `+3.4%` ex-yield CAGR (`~7.4%` with T-bills), `-4.9%` MaxDD, `-0.04` core corr. | **Real `IBIT` OPRA check (249d, 58 always-on cycles):** real median half-spread `5.56%` (vs. `6.0%` model), `r = 0.9505`; gated 2/2 wins (`+1.03` Sharpe) while always-on lost `-6.26%` CAGR (`-0.97` Sharpe). |

*(Marginal secondary note: after patching the `P2.12c` stop-fill bug, close-trailed 4h `close_confirm` breakout on `ETH-only` (`all`) showed `+0.13` IS / `+0.96` OOS Sharpe (`+4.8%` CAGR, `-5.7%` DD, `+100 bps/trade`), but failed as a multi-asset basket (`ETH+SOL+XRP`: `-0.99` IS / `+0.53` OOS) — parked, not deployed.)*

---

## 2. Chronological Research Ledger

### Era 1 — Foundation Studies (`2026-11-20` to `2026-11-23`, `research/` & `docs/studies/`)
- **Studies 1 & 2 (`trend-feasibility-study.html`, `carry-and-drawdown-study.html`):**
  - Validated the 9-rule daily trend ensemble (SMA `50/100/200`, momentum `30/90/180`, breakout `20/55/100`), `40%` annual vol target, `20%` rebalance band, `35%` drawdown halt (raised from `15%` after Study 2).
  - **Rejected:** Alt-coin spot trend, shorts/perps for the trend sleeve, standalone funding carry, BTC/ETH rotation, sudden-drop limit bids (Sleeve E — failed Bitstamp `0.30–0.40%` fees).
- **Study 3 (`docs/studies/more-trades-study.md`):**
  - Tested faster rules (`20–100d`, `5–50d`, 15-rule mix), tighter rebalance bands (`5%`, `10%`), and higher vol targets (`60–80%`, uncapped).
  - **Result:** Every change added turnover and lowered OOS return (`11.4%` → `0.8%–9.1%`) or breached the `35%` drawdown halt (`-41%` to `-43%`). Kept `50–200d`, `20%` band, `40%` vol target.
- **Study 4 (`docs/studies/regime-study.md`):**
  - Partitioned returns by trend rule count (`uptrend` 7–9, `mixed` 3–6, `downtrend` 0–2) and ADX(14) sideways flag.
  - Confirmed trend sleeve earns all return in `uptrend` (`+17.6%/yr` OOS) and bleeds slightly in `mixed`/`downtrend`.
  - Tested dip-buying (`mixed`), negative-funding carry (`downtrend`), and 5m grid bots (`sideways`). None beat chance standalone; 5m grid lost after fees → placed in shadow-only tracking (`dip`, `funding`, `grid`).

### Era 2 — Wave 1 Multi-Asset, Composite & Fee-Tier Studies (`2026-11-24` to `2026-11-26`)
- **`regime_composite` (Check 1 Winner):** Combining trend (`uptrend`), dip (`mixed`), and cash (`downtrend`) on `BTC-USD`/`ETH-USD` at Coinbase `adv2_spot` maker fees outperformed pure trend (`21.2%` vs. `11.4%` CAGR, `1.09` OOS Sharpe, `-22.2%` MaxDD).
- **Cross-Sectional Momentum (8-asset spot):** Implemented in backtest/live library (`SOL/XRP/DOGE/ADA/AVAX/LINK`), kept optional; core stayed `BTC-USD`/`ETH-USD` `regime_composite`.
- **External Factors & Coinbase Premium (`factors.py`):** Built daily Factor Board (`cb_btc_close`, `stablecoin_mcap_usd`, `btc/eth_etf_flow_musd`, funding). Standalone Coinbase premium / funding carry sleeves did not beat `regime_composite`.
- **Ping-Pong Fee-Tier Subsidy Study (`docs/studies/ping-pong-regime-study.md`):** 5m Coinbase study (74d) designing a capped maker-only `PingPongWorker` with 4h ADX gate to hold Coinbase fee tiers at minimal net cost (cost-reduction utility, not an alpha sleeve).

### Era 3 — Phase 2: Speculative & Alternative Alpha Lab (`P2.1`–`P2.12c`, `2026-11-27` to `2026-12-01`)
Built an honest, US-realistic research lab (Coinbase CFM nano perps + US spot ETF options `IBIT`/`ETHA`) with 6 hard acceptance gates (`G1` OOS Sharpe `>= 0.75`, `G2` non-uptrend profit, `G3` MaxDD limit, `G4` `adv1` / 2× spread stress survival, `G5` cadence, `G6` 500-run circular-shift placebo `p <= 0.05`) plus `80/20` core-satellite Calmar check (`--combine-core`).

#### Research Gate 1 — Volatility Risk Premium Factor Board (`P2.2`–`P2.3`): **CONDITIONAL PASS**
- Pulled 2,078 days of Deribit DVOL (`2021-03-24..2026-11-30`).
- **Finding:** `mixed` regime exhibits persistent OOS VRP (`2024–2026`: BTC 7d mean `+10.12` / median `+11.43` vol pts, `82%` positive; ETH `+10.06` mean). `downtrend` OOS VRP collapses under crash tails (`+2.00` BTC / `+1.27` ETH).
- **Predictor:** `dvol_level` predicted VRP both IS and OOS (`BTC 7d IS IC +0.245 → OOS IC +0.289`, `+12.0` vol pts Q5–Q1; `14d OOS IC +0.388`). `vol_term_ratio` and `dvol_rv_spread` **failed**.

#### Research Gate 2 — Short-Vol Defined-Risk Options (`P2.4`–`P2.6`): **PASS (BTC ONLY)**
- Built zero-dependency Black-Scholes + frozen skew engine (`options_pricing.py`, `options_engine.py`, US weekday `20:00 UTC` marks, weekend gaps, `|delta|>=0.85` early assignment, `OptionsCostModel(spread_pct=0.06)`).
- **BTC `vol_vrp_condor`** (`mixed`, `min_dvol=0.45`, `min_dvol_pct=0.50`): **PASSED** (`0.70` IS / `0.85` OOS Sharpe, `+0.39` skew, beats always-on short vol `-0.29` Calmar, improves 80/20 core Calmar by `+0.03` ex-yield at 5% risk). Dropping `min_dvol_pct=0.50` collapsed Sharpe to `-1.10` IS / `0.19` OOS (`-5.75` skew).
- **ETH `vol_vrp_condor`:** **KILLED** (`-0.26` OOS Sharpe, `-5.55` skew — altcoin fat tails destroy short-vol).

#### Research Gate 3 — Family B Long-Convexity Options (`P2.10a`–`P2.10b`): **DECISIVE FAIL (KILLED)**
- `vol_funding_call_debit` (`ETH` `downtrend`): `-0.96` IS / `+0.05` OOS Sharpe, Stress 2× `-0.1%`, `p = 0.138`, 80/20 ΔCalmar `-0.07`. 7-DTE theta + 2-leg spread erased short-horizon funding bounce edge.
- `vol_cheap_strangle` (`mixed`, `dvol_pct <= 0.25`): BTC `-0.47` OOS Sharpe (`-10.9%` DD), ETH `+0.02` OOS Sharpe (`-11.3%` DD). Unconditional long options face structural theta/spread drag (`-0.26` to `-0.42` Calmar).

#### Track #2 — Intraday CFM Perpetuals (`P2.7`–`P2.9`, `P2.12a`–`P2.12c`): **ALL KILLED / PARKED**
| Sleeve | Hypothesis | Result (Honest Fills) | Verdict |
|---|---|---|---|
| `intraday_flush_perp` (`P2.7`) | 4h ±ATR flush/squeeze mean reversion | `-1.88` OOS Sharpe | **KILLED** (trend cascades run over MR) |
| `intraday_session_flow` (`P2.8`) | US 13:00–21:00 UTC session / ETF-window flow | `-0.39` to `-1.54` OOS Sharpe (`14–18%/yr` taker turnover) | **KILLED** (taker fees overwhelm session drift) |
| `intraday_vol_breakout_perp` (`intrabar_stop`, `P2.9`) | 4h intrabar stop-entry breakout | `-7.93` OOS Sharpe (`0%` win rate) | **KILLED** (same-bar wick stop-outs) |
| `intraday_vol_breakout_perp` (`close_confirm` + `fixed_tp`, `P2.9`) | 4h close-confirmed breakout (BTC+ETH) | `0.18` OOS Sharpe (`p = 0.005`; ETH `non_uptrend` `0.43` OOS, `+44 bps`) | Below `G1 >= 0.75` |
| `intraday_vol_breakout_perp` (`trailing_stop`, `P2.12a–c`) | ETH/SOL/XRP 4h close-confirm + trailing stop | Initial `1.35` OOS Sharpe was **66.9% phantom** from a gap-through wick stop-fill bug (`P2.12c` fixed). Honest `high/low`: `0.38–0.42` OOS (`IS -0.58..-1.44`). Honest `close`-trail: `ETH+SOL+XRP` `0.53` OOS (`IS -0.99`, XRP hurt); `ETH`-only `all` `+0.13` IS / `+0.96` OOS. | **GATE 4 FAILED** (Track #2 closed; `ETH`-only parked) |

#### Paper Promotion Gate — Real `IBIT` OPRA Chain Reconciliation (`P2.11`): **PASS**
- Sourced 179,992 real OPRA EOD `IBIT` option quotes (`250` trading days, `2025-12-02..2026-11-30`) via ThetaData Free + local Black-Scholes IV/delta enrichment (`scripts/normalize_ibit_chain.py`).
- **Large-N calibration (58 always-on weekly condors):** Real median half-spread **`5.56%`** (tighter than `6.0%` model), `0` skipped cycles for missing quotes, real-vs-model cycle correlation **`0.9505`**, confirming `options_engine.py` realism.
- **Gated `vol_vrp_condor`:** `2/2` wins (`+0.62%` CAGR / `1.03` Sharpe at full bid/ask cross; `+1.83%` CAGR / `1.18` Sharpe at 5% risk + `0.25` combo fill), while always-on short `IBIT` vol lost `-6.26%` CAGR (`-0.97` Sharpe). Promoted to Phase 3 shadow sleeve (`P3.2`–`P3.4`).

---

## 3. Permanent Lessons & Anti-Overfitting Rules for Future Research

Synthesized from our own Phase 1–2 empirical failures and external large-scale testing evidence (e.g., 133,461-backtest / 63-strategy DSR studies showing `0 / 133,461` technical configurations clearing 95% Deflated Sharpe Ratio even when raw OOS Sharpe hit `3.63`):

1. **Trade management is NOT a predictive edge:** Stop-losses, trailing stops, and complex exits reshape drawdown/tail risk (`30% → 21%` DD) but do not create alpha if the entry signal has no predictive information. Never iterate exits to rescue a weak signal.
2. **Complexity ≠ Edge:** Every regime filter, dynamic timeframe, or parameter increases degrees of freedom and selection bias. Always ablate each added layer OOS.
3. **Account for multiple testing (DSR + `N_trials`):** A high raw OOS Sharpe means nothing without adjusting for total strategies/variants tried, skewness, and kurtosis (Bailey & López de Prado **Deflated Sharpe Ratio**). Pair `G6_PLACEBO` with DSR and keep hypothesis families small and pre-registered.
4. **Seek *information* edges, not OHLC indicator permutations:** Our only two durable survivors (`regime_composite` and `vol_vrp_condor`) harvest structural market premia (macro adoption trends + volatility insurance risk premium). Future exploration should prioritize **non-OHLC information sources** (derivatives term structure/basis/skew, cross-venue liquidity/flows, ETF creation/redemption & options positioning, on-chain/stablecoin supply velocity, cross-asset macro/rates regimes) over technical-indicator grid searches.
5. **Audit every "too good to be true" backtest forensically:** Always check trade-level concentration (top-5 share), fill prices vs. bar open/high/low (as caught in `P2.12c`), realistic venue fees/slippage, and real market quote reconciliation (as done in `P2.11`) before promoting any sleeve.
