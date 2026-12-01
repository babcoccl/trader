#!/usr/bin/env python3
"""Normalize vendor EOD IBIT/ETHA option chains and reconcile vs. vol_vrp_condor.

Operates purely on local CSV files (no API keys or paid clients).

PowerShell::

    $env:PYTHONPATH="src"
    python scripts/normalize_ibit_chain.py --input raw_ibit.csv `
      --format polygon --reconcile

Unix::

    PYTHONPATH=src python scripts/normalize_ibit_chain.py \
      --input raw_ibit.csv --format polygon --reconcile
"""

import argparse
import sys
from pathlib import Path

import pandas as pd

from trader.backtest import engine, options_chain, options_engine, service
from trader.backtest.costs import OptionsCostModel
from trader.backtest.sleeves import vol_vrp_entry_signal

DEFAULT_OUT = (
    Path(__file__).resolve().parents[1]
    / "src/trader/backtest/data/ibit_options_eod.csv"
)

_FORMAT_ALIASES: dict[str, dict[str, str]] = {
    "generic": {},
    "polygon": {
        "quote_date": "date",
        "expiration_date": "expiry",
        "contract_type": "side",
        "strike_price": "strike",
        "implied_volatility": "iv",
        "underlying_price": "spot",
    },
    "thetadata": {
        "quote_date": "date",
        "expiration": "expiry",
        "right": "side",
        "implied_vol": "iv",
        "underlying_px": "spot",
    },
}


def normalize_frame(df: pd.DataFrame, fmt: str) -> pd.DataFrame:
    """Map vendor column names onto the canonical options_chain schema."""
    if fmt not in _FORMAT_ALIASES:
        raise ValueError(f"unknown format {fmt!r}")
    out = df.rename(columns={k: v for k, v in _FORMAT_ALIASES[fmt].items() if k in df})
    if "side" in out.columns:
        out["side"] = (
            out["side"]
            .astype(str)
            .str.strip()
            .str.lower()
            .replace({"c": "call", "p": "put"})
        )
    missing = [c for c in options_chain.REQUIRED_COLUMNS if c not in out.columns]
    if missing:
        raise ValueError(
            f"input CSV ({fmt}) missing canonical columns after mapping: {missing}"
        )
    return out.loc[:, list(options_chain.REQUIRED_COLUMNS)]


def render_reconciliation_markdown(rec: dict[str, float]) -> str:
    """Format model-vs-chain reconciliation metrics as a Markdown table."""
    lines = [
        "| metric | value |",
        "|---|---|",
        f"| overlap_days | {int(rec['overlap_days'])} |",
        f"| model_cagr | {rec['model_cagr']:.2%} |",
        f"| chain_cagr | {rec['chain_cagr']:.2%} |",
        f"| model_sharpe | {rec['model_sharpe']:.2f} |",
        f"| chain_sharpe | {rec['chain_sharpe']:.2f} |",
        f"| model_max_dd | {rec['model_max_dd']:.2%} |",
        f"| chain_max_dd | {rec['chain_max_dd']:.2%} |",
        f"| cycle_return_corr | {rec['cycle_return_corr']:.3f} |",
        f"| median_credit_pct_spot | {rec['median_credit_pct_spot']:.4%} |",
        "| median_effective_half_spread_pct_mid | "
        f"{rec['median_effective_half_spread_pct_mid']:.2%} |",
    ]
    return "\n".join(lines)


def run_reconcile(chain_path: Path, symbol: str = "IBIT") -> str:
    """Replay ``vol_vrp_condor`` signal on ``chain_path`` and reconcile."""
    chain = options_chain.load_chain(chain_path)
    _, closes = engine.load_fixture(str(service.FIXTURE))
    intraday = service.load_intraday()
    vol_index = service.load_vol_index()
    if intraday is None or vol_index is None:
        raise RuntimeError("intraday or vol_index CSV missing for model reconciliation")

    btc = "BTC-USD"
    signal = vol_vrp_entry_signal(closes, vol_index, symbol=btc)
    start = str(chain["date"].min().date())
    end = str(chain["date"].max().date())

    chain_meta, chain_diag = options_chain.run_real_chain_options(
        chain, signal, symbol=symbol, start=start, end=end
    )
    spot_us = options_engine.us_session_close_prices(intraday[btc], closes[btc])
    dvol = vol_index[f"{btc}_dvol_close"].astype(float)
    model_meta = options_engine.run_defined_risk_options(
        spot_us,
        dvol,
        signal,
        symbol=btc,
        cost=OptionsCostModel(),
        start=start,
        end=end,
    )
    rec = options_chain.reconcile_model_vs_chain(chain_meta, model_meta, chain_diag)
    return render_reconciliation_markdown(rec)


def main() -> int:
    parser = argparse.ArgumentParser(description="Normalize EOD IBIT/ETHA option chain")
    parser.add_argument("--input", help="raw vendor CSV path")
    parser.add_argument(
        "--format",
        choices=sorted(_FORMAT_ALIASES),
        default="generic",
        help="vendor column mapping",
    )
    parser.add_argument(
        "--output",
        default=str(DEFAULT_OUT),
        help="normalized output CSV path",
    )
    parser.add_argument(
        "--symbol",
        default="IBIT",
        help="symbol label for reconciliation report",
    )
    parser.add_argument(
        "--reconcile",
        action="store_true",
        help="run model vs. real-chain reconciliation against vol_vrp_condor",
    )
    args = parser.parse_args()

    out_path = Path(args.output)
    if args.input:
        raw = pd.read_csv(args.input)
        norm = normalize_frame(raw, args.format)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        norm.to_csv(out_path, index=False)
        clean = options_chain.load_chain(out_path)
        clean.to_csv(out_path, index=False)
        print(f"wrote {out_path} ({len(clean)} quotes)")
    elif not args.reconcile:
        parser.error("--input is required unless --reconcile is used")

    if args.reconcile:
        print(run_reconcile(out_path, symbol=args.symbol))
    return 0


if __name__ == "__main__":
    sys.exit(main())
