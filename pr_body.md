## Summary

Implements the spec "UI-Executable Candidate Backtests, Coinbase Fee Tiers & Concise LLM Report": all four candidate strategies (`funding_downtrend`, `regime_composite`, `intraday_flush_mr`, `trend_long_short_fut`) are configurable and runnable from the Backtest UI and CLI, with Coinbase fee tiers, maker/taker/mixed execution, a compact LLM-readable scorecard + report, and a one-click sweep. Second commit range adds the 5 flagged backtest fixes.

**Backtest core**
- `costs.py`: `FEE_TIERS` (legacy_45, intro/adv1-3 spot, adv2/3 fut), `tier_cost_model(fee_tier, execution_mode, slippage_bps)` — maker pays maker fee with no slippage; taker pays taker fee + `slippage_bps` (default 5.0); mixed = midpoint.
- `sleeves.py`: causal weight builders — `rules_on` (9 SMA/momentum/breakout rules), `funding_downtrend_weights`, `regime_composite_weights` (rule_set 50_200|20_100, mixed_mode dip|trend|cash, downtrend_mode funding|cash, dip state machine), `trend_long_short_fut_weights` (shorts when rules ≤ `short_max_rules`, optional negative-funding veto and funding P&L). `CANDIDATE_PRESETS` holds defaults/bounds/`default_fee_tier` per strategy. Signals are precomputed once per asset outside the day loops (O(N)), and `funding_zscore_lookback` (default 30) decouples the z-score window from `funding_window_days`.
- `engine.py`: `run_intraday_flush_mr` — resting buy at prev_close − `entry_atr_mult`·ATR, maker fill only when `low ≤ limit·(1−trade_through)`, TP at fill + `target_atr_mult`·ATR, taker exit at `max_hold`; crash veto −12%/24h. Avg-cost `basis` handles signed positions (short cover P&L instead of NaN). `stats()` derives periods/year from median bar spacing (365 daily / 2190 4h / 8760 1h), so Sharpe, vol and CAGR share one elapsed-time clock.
- `service.py`: `data/` CSV resolution → `data_status="missing"` with FAIL gates instead of a 500. `compact_summary` (splits × cagr/sharpe/max_dd/calmar/trades/fee_drag, OOS regime attribution, yearly, asset_contrib, G1–G5 gates, `combined` block with est. subsidy saved vs the $50k Adv-2 cliff) + `compact_report`. `combine_trend` resamples intraday sleeve equity to daily UTC before blending 50/50 with baseline trend. `_WEIGHTS_CACHE` computes each `(strategy, params)` weight frame once and reuses it across all fee tiers in a sweep. `include_series=false` strips series/trade log.
- `__main__.py`: `--strategy --preset --fee-tier --exec-mode --params --combine-trend --sweep-all --format compact|json|full --funding-csv --intraday-csv`.
- `scripts/fetch_backtest_data.py`: `--funding` (Deribit `get_funding_rate_history`) and `--intraday` (Binance 1h klines); fetchers take an optional `trader.core.clock.Clock` (default `SystemClock`, frozen in tests).
- `strategy/sizing.py`: `should_trade` bands on `abs(target - current)` with `max(|target|, |current|)` scale — sign flips (+0.25 → −0.25) trade, −0.30 → −0.25 skips at band=0.20, short→flat always trades.
- Committed CSVs: `funding_daily.csv` (2524 days, real Deribit data) and `btc_eth_intraday_1h.csv` (60,540 hours).

**API** — `/api/backtests` prefix (plural, matching `/run`): `GET /presets`, `POST /sweep`. `POST /run` unchanged for existing sleeves; optional `fee_tier`, `execution_mode`, `params`, `combine_trend`, `include_series`.

**UI** — strategy dropdown adds the 4 candidates; fee-tier `(m/t bps)` dropdown, execution mode, Combine checkbox, editable param grid, data badges, Compact Scorecard + gates + **Copy LLM Report**, **Run Candidate Sweep** leaderboard + **Copy Full Sweep for LLM**. Raw-JSON textarea unchanged; existing requests sent byte-identical.

**Done-when checks**
- `ruff check`, `ruff format --check`, `mypy src/trader`: clean.
- `pytest`: 149 backtest+strategy passed incl. new: signed-band parity (long↔short flip, short resize, short→flat), funding z-score spike entries, elapsed-time 4h stats, frozen-clock fetch window, intraday combine_trend.
- `npm test`: 44 passed. `npm run build`: OK.
- CLI smoke: all 4 strategies produce the compact report (regime_composite OOS Sharpe 1.55 @ adv3_spot; trend_long_short_fut 0.85 @ adv3_fut).
- **Sweep wall time: `--sweep-all` 91.7s → 7.3s** (O(N) signal precompute + per-strategy weight cache across tiers), identical table output.

**Not done / notes**
- Spec wrote endpoints as `/api/backtest/*`; used plural `/api/backtests/*` to match the existing `/run` route.
- Binance futures funding API is geo-blocked from this VM (HTTP 451) and OKX/Bybit return 403, so funding data comes from Deribit's public history API instead — same 8h perpetual funding series, real data.
