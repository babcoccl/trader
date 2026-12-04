"""CLI: ``python -m trader.backtest``.

Two modes:

* Legacy: ``--data <csv> --cost <preset>`` prints full-period and
  2022-onward stats at bands 0, 0.10, 0.20, 0.30.
* Candidates: ``--strategy <preset> [--fee-tier adv2_spot] [--exec-mode
  maker|taker|mixed] [--params '{"k": v}'] [--combine-trend] [--format
  compact|json|full]``, or ``--sweep-all`` for the full leaderboard.
"""

import argparse
import json
import sys

from trader.backtest import engine
from trader.backtest.costs import FEE_TIERS, PRESETS

BANDS = (0.0, 0.10, 0.20, 0.30)


def _legacy(args: argparse.Namespace) -> None:
    opens, closes = engine.load_fixture(args.data)
    cost = PRESETS[args.cost]
    for band in BANDS:
        result = engine.run(opens, closes, cost, band=band)
        full = result.stats()
        recent = result.stats(start="2022-01-01")
        print(
            f"band {band:.2f}  "
            f"full: cagr {full['cagr'] * 100:5.1f}%  "
            f"maxdd {full['maxdd'] * 100:5.1f}%  sharpe {full['sharpe']:.2f}  "
            f"turnover {full['turnover_yr']:.1f}/yr  "
            f"exposure {full['exposure'] * 100:.0f}%  |  "
            f"2022+: cagr {recent['cagr'] * 100:5.1f}%  "
            f"maxdd {recent['maxdd'] * 100:5.1f}%  sharpe {recent['sharpe']:.2f}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(prog="trader.backtest")
    parser.add_argument("--data", help="fixture CSV path (legacy mode)")
    parser.add_argument("--cost", choices=sorted(PRESETS), help="cost preset")
    parser.add_argument("--strategy", help="strategy_sleeve / candidate preset")
    parser.add_argument("--preset", help="alias of --strategy")
    parser.add_argument("--fee-tier", choices=sorted(FEE_TIERS))
    parser.add_argument(
        "--exec-mode", choices=["maker", "taker", "mixed"], default=None
    )
    parser.add_argument("--params", help="JSON dict of preset param overrides")
    parser.add_argument("--combine-trend", action="store_true")
    parser.add_argument("--combine-core", action="store_true")
    parser.add_argument("--core-weight", type=float, default=0.80)
    parser.add_argument("--sweep-all", action="store_true")
    parser.add_argument(
        "--format", choices=["compact", "json", "full"], default="compact"
    )
    parser.add_argument("--start")
    parser.add_argument("--end")
    parser.add_argument("--capital", type=float, default=10_000.0)
    parser.add_argument("--funding-csv", help="funding_daily.csv path")
    parser.add_argument("--intraday-csv", help="intraday 1h CSV path")
    parser.add_argument("--factor-board", action="store_true")
    parser.add_argument("--assets", default=None)
    parser.add_argument("--horizons", help="default 1,3,5,10 (return) or 7,14 (vrp)")
    parser.add_argument(
        "--regime", choices=["all", "uptrend", "mixed", "downtrend"], default="all"
    )
    parser.add_argument("--factor-params", help="JSON dict of factor param overrides")
    parser.add_argument("--factors-csv", help="factors_daily.csv path")
    parser.add_argument("--ibit-options-csv", help="ibit_options_eod.csv path")
    parser.add_argument("--macro-events-csv", help="macro_events.csv path")
    parser.add_argument("--basis-csv", help="futures_basis_daily.csv path")
    parser.add_argument("--macro-onchain-csv", help="macro_onchain_daily.csv path")
    parser.add_argument("--cme-cot-csv", help="cme_cot_weekly.csv path")
    parser.add_argument("--factors", help="comma-separated factor-board names")
    parser.add_argument("--target", choices=["return", "vrp"], default="return")
    parser.add_argument("--vol-csv", help="vol_index_daily.csv path")
    parser.add_argument(
        "--n-trials",
        type=int,
        default=60,
        help="number of selection trials for the Deflated Sharpe Ratio",
    )
    parser.add_argument(
        "--wfa",
        action="store_true",
        help="run unanchored rolling walk-forward analysis on --strategy",
    )
    parser.add_argument(
        "--plateau-grid",
        help="JSON dict of param -> list of neighbour values for plateau stability",
    )
    parser.add_argument(
        "--stationarity-check",
        action="store_true",
        help="run the stationarity pre-gate on a log price spread (compact JSON)",
    )
    parser.add_argument(
        "--csv",
        help="CSV path for --stationarity-check (default: bundled btc_eth_daily.csv)",
    )
    parser.add_argument(
        "--cols",
        help="column pair '<col_a>,<col_b>' for --stationarity-check "
        "(default: BTC-USD_close,ETH-USD_close; spread is log(col_b/col_a))",
    )
    parser.add_argument(
        "--rebalance-freq",
        choices=["daily", "weekly", "monthly", "none"],
        default="daily",
        help="portfolio rebalancing frequency (default: daily)",
    )
    parser.add_argument(
        "--cppi-max-dd",
        type=float,
        default=None,
        help="optional Chan CPPI maximum drawdown floor for portfolio diagnostics",
    )
    parser.add_argument(
        "--portfolio-sleeves",
        help="comma-separated candidate preset names for the multi-sleeve "
        "portfolio allocator (e.g. regime_composite,vol_vrp_condor)",
    )
    parser.add_argument(
        "--portfolio-weights",
        help="comma-separated floats aligned with --portfolio-sleeves "
        "(default: equal weight)",
    )
    args = parser.parse_args()

    if args.stationarity_check:
        import math
        from pathlib import Path
        from typing import Literal

        import numpy as np
        import pandas as pd

        from trader.backtest.stationarity import stationarity_screen

        csv_path = args.csv or str(
            Path(__file__).resolve().parent / "data" / "btc_eth_daily.csv"
        )
        col_a, col_b = (args.cols or "BTC-USD_close,ETH-USD_close").split(",")
        frame = pd.read_csv(csv_path)
        # Normalize row order: ADF/OU regressions are defined on
        # oldest-to-newest observations, so a newest-first CSV must not
        # silently invert the lag structure. Parse the timestamp column as a
        # DatetimeIndex so the screen can convert bar-unit half-life to days.
        time_col = next((c for c in ("date", "timestamp") if c in frame.columns), None)
        index: pd.DatetimeIndex | None = None
        if time_col is not None:
            raw_times = frame[time_col]
            if pd.api.types.is_numeric_dtype(raw_times):
                # Unix epochs arrive as ints/floats; ``pd.to_datetime`` would
                # read them as nanoseconds, so infer the unit from magnitude.
                magnitude = float(raw_times.abs().median())
                unit: Literal["s", "ms", "us", "ns"] = (
                    "s"
                    if magnitude < 1e11
                    else "ms"
                    if magnitude < 1e14
                    else "us"
                    if magnitude < 1e17
                    else "ns"
                )
                times = pd.to_datetime(raw_times, unit=unit)
            else:
                # Parse first, then sort: slash-formatted dates do not order
                # chronologically as raw text.
                times = pd.to_datetime(raw_times)
            frame = frame.assign(**{time_col: times}).sort_values(time_col)
            frame = frame.reset_index(drop=True)
            index = pd.DatetimeIndex(frame[time_col])
        spread = pd.Series(
            np.log(frame[col_b.strip()].to_numpy(dtype=np.float64))
            - np.log(frame[col_a.strip()].to_numpy(dtype=np.float64)),
            index=index,
            name=f"log({col_b.strip()}/{col_a.strip()})",
        )
        screen = stationarity_screen(spread, name=str(spread.name or "spread"))
        # ``float('inf')`` half-life (no mean reversion) is not valid strict
        # JSON; emit ``null`` for non-finite floats instead.
        screen = {
            key: (
                value
                if not (isinstance(value, float) and not math.isfinite(value))
                else None
            )
            for key, value in screen.items()
        }
        print(
            json.dumps(
                screen,
                default=str,
                indent=2 if args.format == "json" else None,
                allow_nan=False,
            )
        )
        return

    if args.data and args.cost:
        _legacy(args)
        return

    if args.factor_board:
        from pathlib import Path

        from trader.backtest import factors, service

        if args.funding_csv:
            service.FUNDING_CSV = Path(args.funding_csv)
        if args.factors_csv:
            service.FACTORS_CSV = Path(args.factors_csv)
        if args.vol_csv:
            service.VOL_INDEX_CSV = Path(args.vol_csv)
        if args.ibit_options_csv:
            service.IBIT_OPTIONS_CSV = Path(args.ibit_options_csv)
        if args.macro_events_csv:
            service.MACRO_EVENTS_CSV = Path(args.macro_events_csv)
        if args.basis_csv:
            service.BASIS_CSV = Path(args.basis_csv)
        if args.macro_onchain_csv:
            service.MACRO_ONCHAIN_CSV = Path(args.macro_onchain_csv)
        if args.cme_cot_csv:
            service.CME_COT_CSV = Path(args.cme_cot_csv)
        horizons = tuple(
            int(h.strip())
            for h in (
                args.horizons or ("7,14" if args.target == "vrp" else "1,3,5,10")
            ).split(",")
            if h.strip()
        )
        board_rows = factors.run_board(
            assets=tuple(
                a.strip().upper()
                for a in (args.assets or "BTC,ETH").split(",")
                if a.strip()
            ),
            horizons=horizons,
            regime_filter=args.regime,
            param_overrides=json.loads(args.factor_params)
            if args.factor_params
            else None,
            start=args.start,
            end=args.end,
            target=args.target,
            factor_names=tuple(f.strip() for f in args.factors.split(",") if f.strip())
            if args.factors
            else None,
        )
        if args.format == "json":
            print(json.dumps(board_rows, default=str, indent=2, allow_nan=False))
        else:
            vrp_summary = (
                factors.vrp_regime_summary(
                    assets=tuple(
                        a.strip().upper()
                        for a in (args.assets or "BTC,ETH").split(",")
                        if a.strip()
                    ),
                    horizons=horizons,
                    start=args.start,
                    end=args.end,
                )
                if args.target == "vrp"
                else None
            )
            print(
                factors.render_compact(
                    board_rows,
                    args.regime,
                    target=args.target,
                    vrp_summary=vrp_summary,
                )
            )
        return

    from pathlib import Path

    from trader.api.routes.backtest import _run_sweep
    from trader.api.schemas import BacktestParams, BacktestSweepParams
    from trader.backtest import service
    from trader.backtest.sleeves import CANDIDATE_PRESETS

    if args.funding_csv:
        service.FUNDING_CSV = Path(args.funding_csv)
    if args.intraday_csv:
        service.INTRADAY_CSV = Path(args.intraday_csv)
    if args.factors_csv:
        service.FACTORS_CSV = Path(args.factors_csv)
    if args.macro_events_csv:
        service.MACRO_EVENTS_CSV = Path(args.macro_events_csv)

    # Only fall back when the flag was omitted: an explicit empty value
    # must reach BacktestParams' date validation, not become a default.
    start = args.start if args.start is not None else "2018-04-01"
    end = args.end if args.end is not None else "2026-11-19"
    sleeve = args.strategy or args.preset

    if args.portfolio_sleeves:
        import pandas as pd

        from trader.backtest.portfolio import evaluate_portfolio

        sleeve_names = [
            s.strip() for s in args.portfolio_sleeves.split(",") if s.strip()
        ]
        unknown = [s for s in sleeve_names if s not in CANDIDATE_PRESETS]
        if unknown:
            print(
                f"unknown portfolio sleeves {unknown}; "
                f"choose from {sorted(CANDIDATE_PRESETS)}",
                file=sys.stderr,
            )
            sys.exit(2)
        weight_list = (
            [float(w) for w in args.portfolio_weights.split(",")]
            if args.portfolio_weights
            else None
        )
        if weight_list is not None and len(weight_list) != len(sleeve_names):
            print(
                "--portfolio-weights must align one-to-one with --portfolio-sleeves",
                file=sys.stderr,
            )
            sys.exit(2)

        sleeve_equities: dict[str, pd.Series] = {}
        for name in sleeve_names:
            sleeve_params = BacktestParams(
                strategy_sleeve=name,
                asset_universe=(
                    [
                        f"{a.strip().upper()}-USD"
                        for a in args.assets.split(",")
                        if a.strip()
                    ]
                    if args.assets
                    else []
                )
                or ["BTC-USD", "ETH-USD"],
                start_date=start,
                end_date=end,
                starting_capital=args.capital,
                fee_tier=args.fee_tier,
                **({"execution_mode": args.exec_mode} if args.exec_mode else {}),
                params=json.loads(args.params) if args.params else {},
                n_trials=args.n_trials,
            )
            sleeve_result = service.execute_backtest(sleeve_params)
            points = sleeve_result.timeseries_data
            sleeve_equities[name] = pd.Series(
                [float(pt.equity) for pt in points],
                index=pd.DatetimeIndex([pd.Timestamp(pt.timestamp) for pt in points]),
                name=name,
            )

        weights = (
            dict(zip(sleeve_names, weight_list, strict=True))
            if weight_list is not None
            else None
        )
        portfolio = evaluate_portfolio(
            weights=weights,
            sleeve_equities=sleeve_equities,
            rebalance_freq=args.rebalance_freq,
            cppi_max_dd=args.cppi_max_dd,
        )
        if args.format == "json":
            print(json.dumps(portfolio, default=str, indent=2, allow_nan=False))
        else:
            port = portfolio["portfolio"]
            print(
                f"portfolio ({', '.join(portfolio['sleeves'])}) "
                f"{portfolio['start']} -> {portfolio['end']} "
                f"({portfolio['n_days']}d)  "
                f"cagr {port['cagr'] * 100:.1f}%  maxdd {port['max_dd'] * 100:.1f}%  "
                f"sharpe {port['sharpe']:.2f}  sortino {port['sortino']:.2f}  "
                f"calmar {port['calmar']:.2f}  dsr {port['dsr']:.2f}"
            )
            print(
                "weights: "
                + ", ".join(
                    f"{n}={portfolio['weights'][n]:.2f}" for n in portfolio["sleeves"]
                )
            )
            if portfolio["high_corr_pairs"]:
                for pair in portfolio["high_corr_pairs"]:
                    print(
                        f"HIGH-CORR WARNING: {pair['a']} vs {pair['b']} "
                        f"corr {pair['corr']:+.2f}"
                    )
            else:
                print("correlation audit: no pairs above threshold")
            cole_parts = [
                f"{pair['a']}/{pair['b']}={pair['verdict']}"
                f"(overlap {pair['overlap_pct']:.2f}, "
                f"align {pair['directional_align_pct']:.2f}, "
                f"corr {pair['pnl_corr']:+.2f})"
                for pair in portfolio["cole_audit"]
            ]
            print("cole_audit: " + ("; ".join(cole_parts) if cole_parts else "none"))
            if "cppi" in portfolio:
                cppi = portfolio["cppi"]
                cppi_metrics = cppi["metrics"]
                print(
                    f"cppi: floor {cppi['max_dd_floor']:.2f} "
                    f"avg_exposure {cppi['avg_exposure']:.2f} "
                    f"min_exposure {cppi['min_exposure']:.2f} "
                    f"floor_breached {cppi['floor_breached']} "
                    f"maxdd {cppi_metrics['max_dd'] * 100:.1f}%"
                )
            for name in portfolio["sleeves"]:
                kelly = portfolio["per_sleeve"][name]["kelly"]
                print(
                    f"  {name}: half-kelly {kelly['half_kelly']:.3f} "
                    f"shock-cap {kelly['shock_cap']:.3f} "
                    f"recommended {kelly['recommended_weight']:.3f}"
                )
            cone = portfolio["incubation_cone"]
            print(f"incubation cone (dd95 {cone['cone_dd95']:.1%}):")
            for cp in cone["checkpoints"]:
                print(
                    f"  day {int(cp['day']):>3}: p05 {cp['p05']:+.1%} "
                    f"p25 {cp['p25']:+.1%} p50 {cp['p50']:+.1%} "
                    f"p75 {cp['p75']:+.1%} p95 {cp['p95']:+.1%}"
                )
        return

    if args.sweep_all:
        sweep = _run_sweep(
            BacktestSweepParams(
                base=BacktestParams(
                    start_date=start,
                    end_date=end,
                    starting_capital=args.capital,
                    **({"execution_mode": args.exec_mode} if args.exec_mode else {}),
                    combine_trend=args.combine_trend,
                    combine_core=args.combine_core,
                    core_weight=args.core_weight,
                    n_trials=args.n_trials,
                )
            )
        )
        print(sweep.combined_markdown)
        if args.format == "json":
            print(json.dumps(sweep.rows, default=str, indent=2))
        return

    if sleeve not in CANDIDATE_PRESETS:
        print(
            f"need --strategy one of {sorted(CANDIDATE_PRESETS)} "
            "(or --data/--cost for legacy, --sweep-all for the sweep)",
            file=sys.stderr,
        )
        sys.exit(2)

    asset_universe = (
        [f"{a.strip().upper()}-USD" for a in args.assets.split(",") if a.strip()]
        if args.assets
        else []
    ) or ["BTC-USD", "ETH-USD"]
    bt_params = BacktestParams(
        strategy_sleeve=sleeve,
        asset_universe=asset_universe,
        start_date=start,
        end_date=end,
        starting_capital=args.capital,
        fee_tier=args.fee_tier,
        **({"execution_mode": args.exec_mode} if args.exec_mode else {}),
        params=json.loads(args.params) if args.params else {},
        combine_trend=args.combine_trend,
        combine_core=args.combine_core,
        core_weight=args.core_weight,
        n_trials=args.n_trials,
    )

    if args.wfa or args.plateau_grid:
        from trader.backtest import validation

        if args.wfa:
            wfa = validation.unanchored_wfa(bt_params)
            print(
                f"wfa: windows {wfa['n_windows']} wfe {wfa['wfe']:.2f} "
                f"stitched_oos_cagr {wfa['stitched_oos_cagr']:.1%} "
                f"stitched_oos_max_dd {wfa['stitched_oos_max_dd']:.1%} "
                f"pct_positive_oos {wfa['pct_positive_oos']:.0%}"
            )
            if args.format == "json":
                print(json.dumps(wfa, default=str, indent=2, allow_nan=False))
        if args.plateau_grid:
            grid = json.loads(args.plateau_grid)
            plateau = validation.plateau_stability(bt_params, grid)
            print(
                f"plateau: combos {plateau['n_combos']} "
                f"base_sharpe {plateau['base_sharpe']:.2f} "
                f"median_sharpe {plateau['median_sharpe']:.2f} "
                f"min_sharpe {plateau['min_sharpe']:.2f} "
                f"pct_profitable {plateau['pct_profitable']:.0%} "
                f"retention {plateau['sharpe_retention']:.2f} "
                f"verdict {plateau['verdict']}"
            )
            if args.format == "json":
                print(json.dumps(plateau, default=str, indent=2, allow_nan=False))
        return

    result = service.execute_backtest(bt_params)
    if args.format == "json":
        print(json.dumps(result.compact_summary, default=str, indent=2))
    else:
        print(result.compact_report)
        if args.format == "full":
            print("\nsummary:", result.summary_metrics.model_dump())


if __name__ == "__main__":
    main()
