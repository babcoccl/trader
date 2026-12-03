# Phase 5 Research Session — Handoff Prompt (Unexplored Notebook Strategies)

Copy-paste everything below the horizontal rule into a new senior-quant research session to explore remaining untested strategy families from both NotebookLM notebooks while the paper core (`regime_composite`) and shadow options sleeves (`vrp_condor`, `vrp_regime_options`) accumulate live records.

---

```text
You are my senior quantitative researcher and systems engineering partner for the `babcoccl/trader` repository (US/Maine-realistic automated trading system). While my paper core and options shadow sleeves run live on my Ubuntu box, we are starting **Phase 5 Research** to mine **unexplored strategy families** from my two NotebookLM notebooks that we have NOT yet tested.

### 1. First, Orient Yourself (Read Only These Files First)
- `AGENTS.md` (strict branch/PR/isolation rules — never edit live production modules during research; zero real API keys/orders; document both PowerShell and Unix commands)
- `docs/BACKTEST_HISTORY.md` (permanent ledger of Phases 1–4 — NEVER re-test any killed hypothesis!)
- `docs/DECISIONS.md` (owner constraints: Maine/US-legal venues, $1k–$10k starting capital [sub-PDT <$25k], home Ubuntu box with 2x RTX 5060 Ti 16 GB)
- `docs/PHASE4_SPECS.md` (our Devin.ai Max Lite-model spec format & reusable one-swap prompt)

### 2. Current Deployed / Shadow Champions & Validation Harness Already Built
- **Live Paper Core (unattended):** `regime_composite` (`BTC-USD`/`ETH-USD` spot, 50/100/200 trend in uptrend, dip in mixed, cash in downtrend — `21.2%` OOS CAGR, `1.09` Sharpe, `1.76` Sortino, `+0.86` skew, `-22.2%` MaxDD, `0.96` Calmar ex-yield / `1.18` w/ 4% cash yield, `WFE = 0.76`, `0.0%` Davey MC ruin, `quit_dd = -8.6%`).
- **Live Shadow Sleeve #1:** `vrp_condor` (`IBIT`/BTC 7-DTE 20Δ/10Δ iron condor in `mixed` + `dvol >= 0.45` + `pct >= 0.50`, 5% risk, 50% TP, 4% T-bills — `0.70` IS / `0.84` OOS Sharpe, `1.29` Sortino, `+0.40` skew, `-0.04` core corr, reconciled on 249d real OPRA `IBIT` chains at `r = 0.95`).
- **Phase 4 Winner (Promoting to Shadow Sleeve #2 via `P4.2b`):** `vol_vrp_regime_options` (`uptrend` -> 20Δ/10Δ `put_credit`, `mixed` -> 20Δ/10Δ `iron_condor`, `downtrend` -> cash; exact same DVOL signal, zero new parameters — `1.02` IS / `1.05` OOS Sharpe, `1.48` Sortino, `6.1%` ex-yield / `~10.1%` total CAGR, `-5.7%` MaxDD, `1.06` Calmar, `3.1` tr/mo, `p_gate = 0.0060`, Stress 2x `+0.6%`, `9-combo plateau PASS [93% retention]`, `WFA WFE = 0.95 [100% positive]`, `0.0%` MC ruin [`quit_dd = -8.6%`], `80/20` core Calmar `1.17` [`+0.12` delta] at `corr = 0.21`).
- **Full Phase 4.0 Backtest & Anti-Overfitting Harness Already Live in `src/trader/backtest/`:**
  - `stats.py`: Bailey–López de Prado DSR (`G7_DSR`, `DEFAULT_N_TRIALS=60`), universal Sortino & CVaR-99, skewness/kurtosis, `top5_pnl_share`, net-of-fee Davey 2,500-run MC (`dd95`, `ruin40`, `quit_dd_limit`), Factor Board BH-FDR (`oos_q <= 0.10`).
  - `validation.py`: White's Reality Check & Romano-Wolf stepdown bootstrap, 64-combo-capped `--plateau-grid`, calendar-span `--wfa` (`WFE`).
  - `costs.py` & `engine.py`: trade-through `limit_fill_price`, convex/directional `CostModel.trade_cost`, `audit_universe_coverage`.
  - `stationarity.py`: pure-NumPy ADF, Hurst exponent, day-normalized OU half-life (`--stationarity-check`).
  - `portfolio.py`: multi-sleeve combiner, independent Half-Kelly + worst-shock cap, pairwise correlation audit, Davey 180-day live incubation cone (`--portfolio-sleeves`).
  - `options_engine.py` & `options_chain.py`: defined-risk US-hours options engine + real OPRA EOD chain reconciliation (supports per-day `structure_series`).

### 3. Complete Research Takeaways From Both NotebookLM Notebooks (30 Sources Audited)

We previously reviewed **all 30 sources** across two NotebookLM notebooks:
1. **"Quantitative Trading Strategies and Business Setup" (23 sources):** Kevin Davey (*Building Winning Algorithmic Trading Systems* + *Algo Trading Cheat Codes*), Ernest Chan (*Algorithmic Trading* + *Quantitative Trading*), Michael Halls-Moore (*Successful* + *Advanced Algorithmic Trading*), Perry Kaufman (*Trading Systems and Methods*, 5th ed.), Rishi Narang (*Inside the Black Box*), Barry Johnson (*Algorithmic Trading & DMA*), Eugene Durenard (*Professional Automated Trading*), Benjamin Van Vliet (*Building Automated Trading Systems*), Lai & Xing (*Statistical Models and Methods for Financial Markets*), plus 7 HFT microstructure papers (Goldstein/Kwan/Philip, Baron et al., Xu, Avellaneda, Gomber et al.), Fall 2018 HFT syllabus, Frank Miller (*Fibonacci*), and Fred McAllen (*Trading the Trends*).
2. **"Algorithmic Crypto Trading with AI" (7 sources):** James Preston (*Crypto Quant Strategies*, 2026), Pavel Kýček (*The Algorithmic Crypto Playbook*, 2026), Eoghan Leahy (*AI-Powered Bitcoin Trading*, 2024), and four 2026 Ash Cole books (*Agentic AI for Traders*, *AI for Trading & Market Research*, *AI Trading Bots*, *AI Agents in DeFi*).

#### A. Already Adopted Into Our Harness (Done)
- Davey 2,500-run Monte Carlo, quit-point DD, unanchored WFA (`WFE`), and 40-futures bar-size decay rule (sub-2h bars die after friction; daily/multi-day survive).
- Lai & Xing Romano-Wolf / White's Reality Check bootstrap & CUSUM variance change-point scan.
- Kaufman / Davey / Leahy parameter stability plateaus; Leahy / Preston universal Sortino & CVaR-99; Preston 2x cost stress & convex slippage.
- Narang / Davey trade-through limit fills & point-in-time release hygiene; Kýček >500% survivorship warning & strategy-family diversification (`corr < 0.30`).
- Chan independent Half-Kelly + worst-shock cap, ADF/Hurst/OU stationarity pre-gate, and `<$25k` sub-PDT / IRS Sec. 1256 capital-tier filter.

#### B. Already Tested & Permanently KILLED (DO NOT RE-TEST!)
- **OHLC indicator grids & exit-tweaking** (0/133,461 DSR lesson; faster MA rules; Fibonacci/Dow heuristics; GA MA-grid mining `[12,21,44]`; Davey's 7 RSI/BB MR indicators).
- **Intraday 1h/4h crypto perps** (`flush_perp`, `session_flow`, `vol_breakout_perp` — killed by taker fees/wicks, confirming Davey's bar-size study).
- **Altcoin short-vol (`ETH` condor)** & **unconditional long options** (`vol_funding_call_debit`, `vol_cheap_strangle`).
- **`log(ETH/BTC)` pairs mean reversion** (`P4.0e`: `adf_t = -1.99`, `H = 0.534`, `half_life = 350d`).
- **1h Bipower Variation Jump Ratio (`bv_jump_ratio`) & Leahy Range Vol Spike (`rvs_20d`)** (`P4.1`: `|t| <= 1.34`, `q >= 0.927`).
- **Crypto Futures Basis directional signals & retail BTC/ETH Cash-and-Carry** (`P4.3`: 3,033d Deribit audit — `0/4` directional cleared FDR; post-ETF `2025–2026` basis compressed to `4.64%` front / `5.44%` back, netting `~3.8–4.1%` after Coinbase fees/rolls, below 4% T-bills).
- **All 9 On-Chain & Macro Tabular Factors** (`P4.5`: 3,651d audit of `metcalfe_addr_chg`, `nvt_zscore`, `hash_ribbon_ratio`, `miner_rev_zscore`, `vix_level_z`, `us10y_chg_20d`, `dxy_chg_20d`, `hyg_mom_20d`, `cusum_vol_shift` — `0/9` cleared FDR, `oos_q >= 0.52`).
- **Infeasible for US Retail `<$25k`:** HFT LOB sniping, DeFi/Hyperliquid (non-US + L1 gas), intraday US-equity PEAD/gap fading (FINRA PDT `<$25k`), short-`MSTR` retail equity pairs (borrow/squeeze risk), broad 500-stock Compustat QLS.

### 4. Your Phase 5 Mission: Explore UNTESTED Strategy Families From the Notebooks
Now that free tabular crypto-only factors have been exhausted, **Kýček's core portfolio lesson applies:** in crypto crashes, all coins jump toward `1.0` correlation, so genuine portfolio Calmar gains come from **orthogonal strategy structures and non-crypto asset classes** tradable on US/Maine-legal rails (CFTC micro futures = no PDT + IRS Sec. 1256 60/40 taxes; multi-day US ETFs & ETF options = no PDT; Coinbase CFM nano futures).

Review the 30 notebook sources (focusing on Chan, Kaufman, Davey, Johnson, Narang, Halls-Moore, Lai & Xing, Kýček, and Cole) and propose a crisp, prioritized **Phase 5 Research Roadmap** investigating genuinely **unexplored** ideas such as:
1. **Cross-Asset Managed Futures / Multi-Asset ETF Trend & Roll-Yield Carry** (*Chan*, *Kaufman*, *Davey*): CFTC Micro Futures (`MGC` Gold, `MCL` Crude, `MES`/`MNQ` Equities, `M6E` FX, Treasury yields) or liquid US ETFs (`GLD`, `TLT`, `USO`, `UUP`, `DBC`, `SPY`) — true crisis-alpha diversification uncorrelated with crypto (`corr ~ 0.0`).
2. **Non-Crypto Defined-Risk Options VRP & Term-Structure Structures** (*Chan* VX/ES contango + *Johnson* vertical/calendar/diagonal spreads): applying our already-built `options_engine.py` + `options_chain.py` (ThetaData OPRA) to uncorrelated liquid ETFs (`GLD`, `TLT`, `SPY`, `XLE`) or testing **Calendar / Diagonal Spreads** and **FOMC/CPI/NFP scheduled macro-event veto ablation** (`macro_events.csv` hook already built in `P4.1`!) on `vol_vrp_regime_options`.
3. **Cointegrated Cross-Asset ETF / Commodity-Producer Spreads** (*Chan*'s `GLD`/`GDX`, `EWA`/`EWC`/`IGE`, `USO`/`XLE`, `TLT`/`IEF`, `HYG`/`LQD`) — **strictly pre-gated first** via our built-in `stationarity.py` (`ADF + Hurst < 0.50 + OU half-life 2..60d`) + Johansen/Kalman dynamic hedge ratios *only* for pairs that pass stationarity!
4. **Structural Calendar & Forced Institutional Flows** (*Chan*, *Narang*, *Kaufman*): extreme-day leveraged ETF (`BITX`/`BITU`, `TQQQ`/`SOXL`) 15:45–16:00 ET rebalancing expressed on non-PDT micro/nano futures, turn-of-month / Treasury-auction / month-end bond-equity rebalancing flows (strictly multi-day or non-PDT futures, net of realistic fees).
5. **Portfolio Risk & Sizing Upgrades** (*Narang*, *Lai & Xing*, *Chan*): Ledoit-Wolf covariance shrinkage, CPPI drawdown-cushion scaling, inverse-vol / Risk Parity blending across crypto + non-crypto sleeves, and a clear capital-tier unlock roadmap (`<$25k` → `$25k–$100k` → `$100k+`).
6. **Any other viable, non-OHLC, US-legal, small-capital-compatible strategy from the 30 notebook sources** that we have NOT yet evaluated.

### 5. Non-Negotiable Scientific & Engineering Standard
- **Information / Stationarity Gate BEFORE Strategy Code:** Every directional/VRP factor must clear `factors.py` OOS IC + sign stability + BH-FDR (`oos_q <= 0.10`); every spread must clear `stationarity.py` (`ADF <= -2.86`, `Hurst < 0.50`, `2 <= HL <= 60d`) BEFORE writing a backtest strategy.
- **Zero OHLC Indicator Grid Searches & Zero Exit-Tweaking Illusions.**
- **Full Phase 4.0 Verification Gauntlet:** `G1`–`G7_DSR` (`N_trials` tracked), Davey 2,500-run MC (`ruin40 < 10%`), `--plateau-grid` (`>= 70%` profitable, `>= 65%` retention), `--wfa` (`WFE`), `--portfolio-sleeves` Calmar improvement over `regime_composite + vol_vrp_regime_options`, and real-quote reconciliation.
- **Development Workflow:** Keep research isolated to `src/trader/backtest/`, `scripts/`, and `tests/backtest/`; write small, atomic specs sized for **Devin.ai Lite** (`<= ~180 LOC`, zero new `scipy`/`statsmodels` deps, exact line-range read budgets, PowerShell + Unix commands).

Start by reading the 4 orientation files, verifying if anything changed on `main`, and presenting a crisp, prioritized **Phase 5 Research Proposal** (asking for my confirmation before writing specs or code).
```
