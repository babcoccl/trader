#!/usr/bin/env python3
"""Fetch daily OHLCV for the packaged multi-asset backtest fixture.

Pulls daily klines from Binance's public data API (no API key) for eight
liquid USD pairs and writes ``src/trader/backtest/data/multi_asset_daily.csv``
with columns ``date, <SYM>_open, <SYM>_high, <SYM>_low, <SYM>_close`` per
symbol. Pre-listing dates stay empty; nothing is forward-filled.

Usage::

    python scripts/fetch_backtest_data.py
"""

import csv
import json
import math
import sys
import time
import urllib.parse
import urllib.request
from datetime import UTC, date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, cast

from trader.core.clock import Clock, SystemClock

API = "https://data-api.binance.vision/api/v3/klines"
OUT = (
    Path(__file__).resolve().parents[1]
    / "src/trader/backtest/data/multi_asset_daily.csv"
)
# Same start as research/fixtures/btc_eth_daily.csv so SMA-200 warmup is kept.
START = datetime(2017, 8, 17, tzinfo=UTC)

PAIRS = {
    "BTCUSDT": "BTC-USD",
    "ETHUSDT": "ETH-USD",
    "SOLUSDT": "SOL-USD",
    "XRPUSDT": "XRP-USD",
    "DOGEUSDT": "DOGE-USD",
    "ADAUSDT": "ADA-USD",
    "AVAXUSDT": "AVAX-USD",
    "LINKUSDT": "LINK-USD",
}

LIMIT = 1000
MS_DAY = 86_400_000


def fetch_daily(
    symbol: str, clock: Clock | None = None
) -> dict[str, tuple[float, float, float, float]]:
    """Return {YYYY-MM-DD: (open, high, low, close)} for closed UTC days."""
    rows: dict[str, tuple[float, float, float, float]] = {}
    clock = clock or SystemClock()
    start_ms = int(START.timestamp() * 1000)
    today_ms = int(
        clock.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        * 1000
    )
    while start_ms < today_ms:
        url = (
            f"{API}?symbol={symbol}&interval=1d"
            f"&startTime={start_ms}&endTime={today_ms - 1}&limit={LIMIT}"
        )
        with urllib.request.urlopen(url, timeout=30) as resp:  # noqa: S310
            klines = json.loads(resp.read())
        for k in klines:
            open_ms = int(k[0])
            if open_ms >= today_ms:  # still-open day
                continue
            day = datetime.fromtimestamp(open_ms / 1000, tz=UTC).strftime("%Y-%m-%d")
            rows[day] = (float(k[1]), float(k[2]), float(k[3]), float(k[4]))
        if len(klines) < LIMIT:
            break
        start_ms = int(klines[-1][0]) + MS_DAY
        time.sleep(0.2)
    return rows


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--daily", action="store_true", help="refresh daily CSV")
    parser.add_argument(
        "--funding", action="store_true", help="write funding_daily.csv"
    )
    parser.add_argument(
        "--intraday", action="store_true", help="write btc_eth_intraday_1h.csv"
    )
    parser.add_argument(
        "--intraday-alts",
        action="store_true",
        help="write cfm_alt_intraday_1h.csv",
    )
    parser.add_argument(
        "--factors", action="store_true", help="write factors_daily.csv"
    )
    parser.add_argument("--vol", action="store_true", help="write vol_index_daily.csv")
    parser.add_argument(
        "--basis", action="store_true", help="write futures_basis_daily.csv"
    )
    parser.add_argument(
        "--macro-onchain",
        action="store_true",
        help="write macro_onchain_daily.csv",
    )
    parser.add_argument("--cot", action="store_true", help="write cme_cot_weekly.csv")
    parser.add_argument(
        "--etf-csv", help="manual ETF flow CSV merged into --factors output"
    )
    args = parser.parse_args()
    if args.vol:
        write_vol_index()
    if args.funding:
        write_funding()
    if args.intraday:
        write_intraday()
    if args.intraday_alts:
        write_intraday_alts()
    if args.factors:
        write_factors(Path(args.etf_csv) if args.etf_csv else None)
    if args.basis:
        write_basis()
    if args.macro_onchain:
        write_macro_onchain()
    if args.cot:
        write_cme_cot()
    if (
        args.vol
        or args.funding
        or args.intraday
        or args.intraday_alts
        or args.factors
        or args.basis
        or args.macro_onchain
        or args.cot
    ) and not args.daily:
        return 0
    data = {sym: fetch_daily(pair) for pair, sym in PAIRS.items()}
    dates = sorted({d for rows in data.values() for d in rows})
    fields = ["date"]
    for sym in PAIRS.values():
        fields += [f"{sym}_open", f"{sym}_high", f"{sym}_low", f"{sym}_close"]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(fields)
        for day in dates:
            row = [day]
            for sym in PAIRS.values():
                ohlc = data[sym].get(day)
                row += list(ohlc) if ohlc else ["", "", "", ""]
            w.writerow(row)
    print(f"wrote {OUT} ({len(dates)} days, {dates[0]}..{dates[-1]})")
    return 0


FUNDING_API = "https://www.deribit.com/api/v2/public/get_funding_rate_history"
# Binance fapi funding history is geo-blocked in some regions (HTTP 451/
# empty 202); Deribit's public endpoint serves the same series for
# BTC/ETH perpetuals.
FUNDING_INSTRUMENTS = {"BTC-PERPETUAL": "BTC-USD", "ETH-PERPETUAL": "ETH-USD"}
FUNDING_CHUNK_MS = 30 * 86_400_000
FUNDING_OUT = OUT.parent / "funding_daily.csv"
INTRADAY_OUT = OUT.parent / "btc_eth_intraday_1h.csv"
ALT_INTRADAY_OUT = OUT.parent / "cfm_alt_intraday_1h.csv"
FUNDING_PAIRS = {"BTCUSDT": "BTC-USD", "ETHUSDT": "ETH-USD"}
ALT_INTRADAY_PAIRS = {"SOLUSDT": "SOL-USD", "XRPUSDT": "XRP-USD"}
INTRADAY_START = datetime(2020, 1, 1, tzinfo=UTC)
MS_HOUR = 3_600_000
CFTC_TFF_API = "https://publicreporting.cftc.gov/resource/gpe5-46if.json"
CME_COT_CONTRACTS = {"BTC": "133741", "ETH": "146021"}
CME_COT_METRICS = (
    "oi",
    "asset_mgr_net",
    "lev_money_net",
    "dealer_net",
    "nonrept_net",
)
CME_COT_OUT = OUT.parent / "cme_cot_weekly.csv"


def _open(url: str) -> Any:
    agent = "Mozilla/5.0" if "finance.yahoo.com" in url else "trader/1.0"
    req = urllib.request.Request(url, headers={"User-Agent": agent})
    return urllib.request.urlopen(req, timeout=30)  # noqa: S310


def _get(url: str) -> Any:
    with _open(url) as resp:
        return json.loads(resp.read())


def _get_text(url: str) -> str:
    with _open(url) as resp:
        return str(resp.read().decode())


def fetch_funding(instrument: str, clock: Clock | None = None) -> dict[str, float]:
    """{YYYY-MM-DD: mean funding rate} from Deribit perp funding history."""
    rows: dict[str, list[float]] = {}
    clock = clock or SystemClock()
    start_ms = int(INTRADAY_START.timestamp() * 1000)
    end_ms = int(clock.now().timestamp() * 1000)
    while start_ms < end_ms:
        data = _get(
            f"{FUNDING_API}?instrument_name={instrument}"
            f"&start_timestamp={start_ms}"
            f"&end_timestamp={min(start_ms + FUNDING_CHUNK_MS, end_ms)}"
        )["result"]
        if not data:
            break
        for r in data:
            day = datetime.fromtimestamp(int(r["timestamp"]) / 1000, tz=UTC).strftime(
                "%Y-%m-%d"
            )
            rows.setdefault(day, []).append(float(r["interest_8h"]))
        start_ms = int(data[-1]["timestamp"]) + 1
        if len(data) < 90:
            break
        time.sleep(0.2)
    return {d: sum(v) / len(v) for d, v in rows.items()}


def fetch_intraday(
    symbol: str, clock: Clock | None = None
) -> dict[str, tuple[float, float, float, float]]:
    """{ISO hour: (open, high, low, close)} of closed 1h bars."""
    rows: dict[str, tuple[float, float, float, float]] = {}
    clock = clock or SystemClock()
    start_ms = int(INTRADAY_START.timestamp() * 1000)
    end_ms = int(clock.now().timestamp() * 1000)
    while start_ms < end_ms:
        klines = _get(
            f"{API}?symbol={symbol}&interval=1h"
            f"&startTime={start_ms}&endTime={end_ms - 1}&limit={LIMIT}"
        )
        if not klines:
            break
        for k in klines:
            open_ms = int(k[0])
            if open_ms + MS_HOUR > end_ms:  # still-open bar
                continue
            ts = datetime.fromtimestamp(open_ms / 1000, tz=UTC).strftime(
                "%Y-%m-%d %H:00:00"
            )
            rows[ts] = (float(k[1]), float(k[2]), float(k[3]), float(k[4]))
        start_ms = int(klines[-1][0]) + MS_HOUR
        if len(klines) < LIMIT:
            break
        time.sleep(0.2)
    return rows


def write_funding() -> None:
    data = {sym: fetch_funding(inst) for inst, sym in FUNDING_INSTRUMENTS.items()}
    dates = sorted({d for rows in data.values() for d in rows})
    with FUNDING_OUT.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", *FUNDING_INSTRUMENTS.values()])
        for day in dates:
            row = [day]
            row += [data[s].get(day, "") for s in FUNDING_INSTRUMENTS.values()]
            w.writerow(row)
    print(f"wrote {FUNDING_OUT} ({len(dates)} days)")


def _write_intraday_csv(
    pairs: dict[str, str], out_path: Path, clock: Clock | None = None
) -> None:
    data = {sym: fetch_intraday(pair, clock=clock) for pair, sym in pairs.items()}
    stamps = sorted({t for rows in data.values() for t in rows})
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="") as f:
        w = csv.writer(f)
        fields = ["timestamp"]
        for sym in pairs.values():
            fields += [f"{sym}_open", f"{sym}_high", f"{sym}_low", f"{sym}_close"]
        w.writerow(fields)
        for ts in stamps:
            row = [ts]
            for sym in pairs.values():
                ohlc = data[sym].get(ts)
                row += list(ohlc) if ohlc else ["", "", "", ""]
            w.writerow(row)
    print(f"wrote {out_path} ({len(stamps)} hours)")


def write_intraday() -> None:
    _write_intraday_csv(FUNDING_PAIRS, INTRADAY_OUT)


def write_intraday_alts(clock: Clock | None = None) -> None:
    """Write closed 1h OHLC bars for CFM alt pairs (SOL-USD, XRP-USD)."""
    _write_intraday_csv(ALT_INTRADAY_PAIRS, ALT_INTRADAY_OUT, clock=clock)


DVOL_API = "https://www.deribit.com/api/v2/public/get_volatility_index_data"
DVOL_CURRENCIES: dict[str, str] = {"BTC": "BTC-USD", "ETH": "ETH-USD"}
VOL_START = datetime(2021, 3, 24, tzinfo=UTC)
VOL_CHUNK_MS = 180 * 86_400_000
VOL_OUT = OUT.parent / "vol_index_daily.csv"


def fetch_dvol(
    currency: str, clock: Clock | None = None
) -> dict[str, tuple[float, float, float, float]]:
    """{YYYY-MM-DD: (open, high, low, close)} decimal annualized DVOL."""
    rows: dict[str, tuple[float, float, float, float]] = {}
    clock = clock or SystemClock()
    start_ms = int(VOL_START.timestamp() * 1000)
    today_ms = int(
        clock.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        * 1000
    )
    while start_ms < today_ms:
        payload = _get(
            f"{DVOL_API}?currency={currency}"
            f"&start_timestamp={start_ms}"
            f"&end_timestamp={min(start_ms + VOL_CHUNK_MS, today_ms - 1)}"
            "&resolution=86400"
        )
        data = payload["result"]["data"]
        if not data:
            break
        next_start = int(data[-1][0]) + MS_DAY
        for row in data:
            ts = int(row[0])
            if ts >= today_ms:  # still-open day
                continue
            day = datetime.fromtimestamp(ts / 1000, tz=UTC).strftime("%Y-%m-%d")
            rows[day] = (
                float(row[1]) / 100.0,
                float(row[2]) / 100.0,
                float(row[3]) / 100.0,
                float(row[4]) / 100.0,
            )
        start_ms = next_start
        if next_start >= today_ms:
            break
        time.sleep(0.2)
    return rows


def write_vol_index(clock: Clock | None = None) -> None:
    data = {sym: fetch_dvol(cur, clock) for cur, sym in DVOL_CURRENCIES.items()}
    dates = sorted({d for rows in data.values() for d in rows})
    fields = ["date"]
    for sym in DVOL_CURRENCIES.values():
        fields += [
            f"{sym}_dvol_open",
            f"{sym}_dvol_high",
            f"{sym}_dvol_low",
            f"{sym}_dvol_close",
        ]
    with VOL_OUT.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(fields)
        for day in dates:
            row = [day]
            for sym in DVOL_CURRENCIES.values():
                ohlc = data[sym].get(day)
                row += list(ohlc) if ohlc else ["", "", "", ""]
            w.writerow(row)
    print(f"wrote {VOL_OUT} ({len(dates)} days)")


FACTORS_OUT = OUT.parent / "factors_daily.csv"
CB_CANDLES = "https://api.exchange.coinbase.com/products/{}/candles"
LLAMA_CHARTS = "https://stablecoins.llama.fi/stablecoincharts/all"
FARSIDE = {
    "btc_etf_flow_musd": "https://farside.co.uk/bitcoin-etf-flow-all-data/",
    "eth_etf_flow_musd": "https://farside.co.uk/ethereum-etf-flow-all-data/",
}
FACTORS_START = datetime(2018, 4, 1, tzinfo=UTC)
FACTOR_FIELDS = (
    "cb_btc_close",
    "cb_eth_close",
    "stablecoin_mcap_usd",
    "btc_etf_flow_musd",
    "eth_etf_flow_musd",
)
CB_CHUNK_DAYS = 300  # Coinbase returns at most 300 candles per request


def fetch_coinbase_close(product: str, clock: Clock | None = None) -> dict[str, float]:
    """{YYYY-MM-DD: daily close} from Coinbase Exchange public candles."""
    rows: dict[str, float] = {}
    clock = clock or SystemClock()
    end = clock.now()
    today_s = int(end.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    start = FACTORS_START
    while start < end:
        chunk_end = min(start + timedelta(days=CB_CHUNK_DAYS), end)
        candles = _get(
            f"{CB_CANDLES.format(product)}?granularity=86400"
            f"&start={start.isoformat()}&end={chunk_end.isoformat()}"
        )
        # [time, low, high, open, close, volume], newest first.
        for c in candles:
            if int(c[0]) >= today_s:  # still-open day
                continue
            day = datetime.fromtimestamp(int(c[0]), tz=UTC).strftime("%Y-%m-%d")
            rows[day] = float(c[4])
        start = chunk_end
        if chunk_end >= end:
            break
        time.sleep(0.2)
    return rows


def fetch_stablecoin_mcap() -> dict[str, float]:
    """{YYYY-MM-DD: total stablecoin supply USD} from DefiLlama."""
    rows: dict[str, float] = {}
    for r in _get(LLAMA_CHARTS):
        day = datetime.fromtimestamp(int(r["date"]), tz=UTC).strftime("%Y-%m-%d")
        rows[day] = float(r["totalCirculatingUSD"]["peggedUSD"])
    return rows


def _parse_flow_cell(text: str) -> float:
    """Farside total cell: ``(318.2)`` is -318.2, ``-``/blank is NaN."""
    t = text.strip().replace(",", "").replace("$", "")
    if not t or t in ("-", "–", "—"):
        return float("nan")
    neg = t.startswith("(") and t.endswith(")")
    if neg:
        t = t[1:-1]
    try:
        v = float(t)
    except ValueError:
        return float("nan")
    return -v if neg else v


class _RowParser(HTMLParser):
    """Collects every <tr> as a list of cell texts."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self._row: list[str] | None = None
        self._cell: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = ""

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell += data

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._cell is not None:
            assert self._row is not None
            self._row.append(self._cell)
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None


def fetch_farside_flows(url: str) -> dict[str, float]:
    """{YYYY-MM-DD: total net flow $M} from a Farside ETF flow table."""
    parser = _RowParser()
    parser.feed(_get_text(url))
    rows: dict[str, float] = {}
    for cells in parser.rows:
        if len(cells) < 2:
            continue
        try:
            day = datetime.strptime(cells[0].strip(), "%d %B %Y")
        except ValueError:
            try:
                day = datetime.strptime(cells[0].strip(), "%d %b %Y")
            except ValueError:
                continue
        rows[day.strftime("%Y-%m-%d")] = _parse_flow_cell(cells[-1])
    return rows


def _iso_day(text: str) -> str | None:
    """Normalize a manual date to YYYY-MM-DD; None when unreadable."""
    t = text.strip()
    if not t:
        return None
    for fmt in (None, "%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d %B %Y", "%d %b %Y"):
        try:
            day = (
                datetime.fromisoformat(t) if fmt is None else datetime.strptime(t, fmt)
            )
            return day.strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _merge_etf_csv(path: Path, data: dict[str, dict[str, float]]) -> None:
    """Merge a manual CSV: columns date,btc_etf_flow_musd,eth_etf_flow_musd."""
    with path.open(newline="") as f:
        for row in csv.DictReader(f):
            day = _iso_day(row.get("date") or "")
            if day is None:
                continue
            for field in FARSIDE:
                raw = (row.get(field) or "").strip()
                if raw:
                    try:
                        data[field][day] = float(raw)
                    except ValueError:
                        pass


def write_factors(etf_csv: Path | None = None, clock: Clock | None = None) -> None:
    data: dict[str, dict[str, float]] = {
        "cb_btc_close": fetch_coinbase_close("BTC-USD", clock),
        "cb_eth_close": fetch_coinbase_close("ETH-USD", clock),
        "stablecoin_mcap_usd": fetch_stablecoin_mcap(),
    }
    for field, url in FARSIDE.items():
        try:
            data[field] = fetch_farside_flows(url)
        except Exception as exc:  # best-effort: keep the other columns
            print(
                f"warning: Farside fetch for {field} failed ({exc}); writing NaN",
                file=sys.stderr,
            )
            data[field] = {}
    if etf_csv is not None:
        _merge_etf_csv(etf_csv, data)
    dates = sorted({d for rows in data.values() for d in rows})
    with FACTORS_OUT.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", *FACTOR_FIELDS])
        for day in dates:
            row = [day]
            for field in FACTOR_FIELDS:
                v = data[field].get(day)
                row.append("" if v is None or math.isnan(v) else v)
            w.writerow(row)
    print(f"wrote {FACTORS_OUT} ({len(dates)} days)")


BASIS_OUT = OUT.parent / "futures_basis_daily.csv"
# Expired instruments live on the history host; active ones on the main
# host. Both endpoints are public (no API key) and serve US clients.
DERIBIT_HISTORY = "https://history.deribit.com/api/v2/public/get_instruments"
DERIBIT_ACTIVE = "https://www.deribit.com/api/v2/public/get_instruments"
DERIBIT_CHART = "https://www.deribit.com/api/v2/public/get_tradingview_chart_data"
BASIS_CURRENCIES: dict[str, tuple[str, str]] = {
    "BTC": ("BTC-USD", "BTC-PERPETUAL"),
    "ETH": ("ETH-USD", "ETH-PERPETUAL"),
}
FRONT_DTE_RANGE = (15, 60)
FRONT_DTE_TARGET = 30
BACK_DTE_RANGE = (61, 180)
BACK_DTE_TARGET = 90
BASIS_CHUNK_MS = 365 * 86_400_000


def fetch_future_instruments(currency: str) -> list[dict[str, Any]]:
    """Expired + active dated futures for ``currency`` (public endpoints)."""
    out: list[dict[str, Any]] = []
    for base, expired in ((DERIBIT_HISTORY, "true"), (DERIBIT_ACTIVE, "false")):
        payload = _get(f"{base}?currency={currency}&kind=future&expired={expired}")
        out.extend(payload["result"])
    return out


def fetch_contract_closes(
    instrument_name: str, start_ms: int, end_ms: int
) -> dict[str, float]:
    """{YYYY-MM-DD: close} daily closes for one Deribit future contract."""
    rows: dict[str, float] = {}
    while start_ms < end_ms:
        chunk_end = min(start_ms + BASIS_CHUNK_MS, end_ms)
        payload = _get(
            f"{DERIBIT_CHART}?instrument_name={instrument_name}"
            f"&start_timestamp={start_ms}&end_timestamp={chunk_end}"
            "&resolution=1D"
        )
        result = payload["result"]
        ticks = result.get("ticks") or []
        closes = result.get("close") or []
        if not ticks:
            # Contract may not have existed yet during this chunk (e.g.
            # ETH-PERPETUAL launched in 2019); skip past the empty window
            # instead of aborting the whole contract.
            start_ms = chunk_end + MS_DAY
            time.sleep(0.2)
            continue
        for ts, close in zip(ticks, closes, strict=True):
            # Deribit 1D candles open at 08:00 UTC and close 24h later, so
            # a candle stamped day D is only fully known at 08:00 on D+1.
            # Date each close by the day it becomes known and drop candles
            # whose window ends after ``end_ms`` (still-open candles) so the
            # factor board's one-day lag can never read a future close.
            candle_end = int(ts) + MS_DAY
            if candle_end > end_ms:
                continue
            day = datetime.fromtimestamp(candle_end / 1000, tz=UTC).strftime("%Y-%m-%d")
            rows[day] = float(close)
        next_ms = int(ticks[-1]) + MS_DAY
        start_ms = next_ms if next_ms > start_ms else chunk_end + MS_DAY
        time.sleep(0.2)
    return rows


def compute_daily_term_basis(
    spot_closes: dict[str, float],
    contracts: list[dict[str, Any]],
    contract_closes: dict[str, dict[str, float]],
) -> dict[str, tuple[float | None, float | None, int | None, int | None]]:
    """Annualized front/back futures basis per UTC day.

    Returns ``{day: (front_basis_ann, back_basis_ann, front_dte, back_dte)}``
    with ``None`` legs when no contract qualifies. Only monthly-settled
    USD-quoted contracts count. ``front_basis_ann`` uses the contract with
    15 <= dte <= 60 nearest 30 dte; ``back_basis_ann`` uses 61 <= dte <= 180
    nearest 90 dte, annualized as ``(F / spot - 1) * 365 / dte``.
    """
    monthly = [
        c
        for c in contracts
        if c.get("settlement_period") == "month" and c.get("quote_currency") == "USD"
    ]
    out: dict[str, tuple[float | None, float | None, int | None, int | None]] = {}
    for day, spot in sorted(spot_closes.items()):
        if not spot or spot <= 0:
            continue
        d = datetime.strptime(day, "%Y-%m-%d").date()
        candidates: list[tuple[int, float]] = []
        for c in monthly:
            name = str(c.get("instrument_name", ""))
            closes = contract_closes.get(name) or {}
            f_close = closes.get(day)
            if f_close is None or f_close <= 0:
                continue
            expiry = datetime.fromtimestamp(
                int(c["expiration_timestamp"]) / 1000, tz=UTC
            ).date()
            dte = (expiry - d).days
            candidates.append((dte, f_close))

        def _pick(
            lo: int,
            hi: int,
            target: int,
            candidates: list[tuple[int, float]] = candidates,
            spot: float = spot,
        ) -> tuple[float | None, int | None]:
            eligible = [(dte, f) for dte, f in candidates if lo <= dte <= hi]
            if not eligible:
                return None, None
            dte, f = min(eligible, key=lambda t: abs(t[0] - target))
            return (f / spot - 1.0) * (365.0 / dte), dte

        front_basis, front_dte = _pick(*FRONT_DTE_RANGE, FRONT_DTE_TARGET)
        back_basis, back_dte = _pick(*BACK_DTE_RANGE, BACK_DTE_TARGET)
        out[day] = (front_basis, back_basis, front_dte, back_dte)
    return out


def fetch_basis(
    currency: str, clock: Clock | None = None
) -> dict[str, tuple[float | None, float | None, int | None, int | None]]:
    """Daily term-structure basis for one currency from public Deribit data.

    The spot leg is the Deribit perpetual close from the same 08:00 UTC
    candle boundary as the dated futures, so both legs of the basis are
    sampled at the same instant (within minutes of index). Binance daily
    closes are midnight-aligned and would mis-time the legs by 16 hours.
    """
    clock = clock or SystemClock()
    _, perpetual = BASIS_CURRENCIES[currency]
    end_ms = int(clock.now().timestamp() * 1000)
    spot_closes = fetch_contract_closes(
        perpetual, int(START.timestamp() * 1000), end_ms
    )
    time.sleep(0.2)
    contracts = fetch_future_instruments(currency)
    monthly = [
        c
        for c in contracts
        if c.get("settlement_period") == "month" and c.get("quote_currency") == "USD"
    ]
    contract_closes: dict[str, dict[str, float]] = {}
    for c in monthly:
        name = str(c.get("instrument_name", ""))
        start_ms = int(c.get("creation_timestamp", 0))
        expiry_ms = int(c["expiration_timestamp"])
        contract_closes[name] = fetch_contract_closes(
            name, start_ms, min(expiry_ms, end_ms)
        )
        time.sleep(0.2)
    return compute_daily_term_basis(spot_closes, contracts, contract_closes)


def write_basis(clock: Clock | None = None) -> None:
    """Write ``futures_basis_daily.csv`` for BTC and ETH dated futures."""
    data = {cur: fetch_basis(cur, clock) for cur in BASIS_CURRENCIES}
    dates = sorted({d for rows in data.values() for d in rows})
    fields = ["date"]
    for cur in BASIS_CURRENCIES:
        sym = BASIS_CURRENCIES[cur][0]
        fields += [
            f"{sym}_front_basis_ann",
            f"{sym}_back_basis_ann",
            f"{sym}_front_dte",
            f"{sym}_back_dte",
        ]
    BASIS_OUT.parent.mkdir(parents=True, exist_ok=True)
    with BASIS_OUT.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(fields)
        for day in dates:
            row = [day]
            for cur in BASIS_CURRENCIES:
                vals = data[cur].get(day)
                row += list(vals) if vals else ["", "", "", ""]
            w.writerow(row)
    print(f"wrote {BASIS_OUT} ({len(dates)} days)")


MACRO_ONCHAIN_OUT = OUT.parent / "macro_onchain_daily.csv"
BLOCKCHAIN_CHARTS: dict[str, tuple[str, bool]] = {
    "btc_active_addresses": ("n-unique-addresses", False),
    "btc_tx_vol_usd": ("estimated-transaction-volume-usd", False),
    "btc_market_cap_usd": ("market-cap", True),
    "btc_hash_rate": ("hash-rate", False),
    "btc_miners_revenue_usd": ("miners-revenue", False),
}
YAHOO_SYMBOLS: dict[str, str] = {
    "vix_close": "^VIX",
    "us10y_close": "^TNX",
    "dxy_close": "DX-Y.NYB",
    "hyg_close": "HYG",
}


def _utc_day(unix_sec: int | float) -> str:
    return datetime.fromtimestamp(float(unix_sec), tz=UTC).date().isoformat()


def _chart_values_by_day(payload: Any) -> dict[str, float]:
    values = sorted(payload["values"], key=lambda row: float(row["x"]))
    out: dict[str, float] = {}
    for row in values:
        out[_utc_day(row["x"])] = float(row["y"])
    return out


def fetch_blockchain_chart(chart: str, sampled: bool) -> dict[str, float]:
    """{YYYY-MM-DD: value} from one Blockchain.com chart, UTC-date deduped."""
    url = (
        f"https://api.blockchain.info/charts/{chart}"
        f"?timespan=10years&format=json&sampled={'true' if sampled else 'false'}"
    )
    return _chart_values_by_day(_get(url))


def fetch_market_cap_chart(clock: Clock | None = None) -> dict[str, float]:
    """Deterministic calendar-year BTC market-cap daily values.

    Fixed calendar-year requests keep historical sample dates stable across
    daily refreshes; the rolling 10-year sampled request does not.
    """
    clock = clock or SystemClock()
    now = clock.now()
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    today = now.astimezone(UTC).date()
    out: dict[str, float] = {}
    for year in range(2017, today.year + 1):
        url = (
            "https://api.blockchain.info/charts/market-cap"
            f"?start={year}-01-01&timespan=367days&format=json&sampled=true"
        )
        values = sorted(_get(url)["values"], key=lambda row: float(row["x"]))
        for row in values:
            day = datetime.fromtimestamp(float(row["x"]), tz=UTC).date()
            if day >= today:
                continue
            out[day.isoformat()] = float(row["y"])
        time.sleep(0.2)
    return out


def fetch_yahoo_close(symbol: str) -> dict[str, float]:
    """{YYYY-MM-DD: close} from Yahoo Finance v8, UTC-date deduped."""
    encoded = urllib.parse.quote(symbol, safe="")
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{encoded}?range=10y&interval=1d"
    )
    payload = _get(url)
    chart = payload.get("chart", payload)
    result = chart["result"][0]
    timestamps = result["timestamp"]
    closes = result["indicators"]["quote"][0]["close"]
    pairs = sorted(
        (float(ts), close)
        for ts, close in zip(timestamps, closes, strict=False)
        if close is not None
    )
    out: dict[str, float] = {}
    for ts, close in pairs:
        out[_utc_day(ts)] = float(close)
    return out


def _float_or_nan(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return math.nan


def parse_cftc_tff_rows(rows: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """Parse one contract's CFTC TFF rows by Tuesday report date."""

    def net(row: dict[str, Any], long_key: str, short_key: str) -> float:
        long_value = _float_or_nan(row.get(long_key))
        short_value = _float_or_nan(row.get(short_key))
        if not math.isfinite(long_value) or not math.isfinite(short_value):
            return math.nan
        return long_value - short_value

    out: dict[str, dict[str, float]] = {}
    for row in rows:
        report_date = str(row.get("report_date_as_yyyy_mm_dd", ""))[:10]
        if not report_date:
            continue
        out[report_date] = {
            "oi": _float_or_nan(row.get("open_interest_all")),
            "asset_mgr_net": net(
                row, "asset_mgr_positions_long", "asset_mgr_positions_short"
            ),
            "lev_money_net": net(
                row, "lev_money_positions_long", "lev_money_positions_short"
            ),
            "dealer_net": net(
                row, "dealer_positions_long_all", "dealer_positions_short_all"
            ),
            "nonrept_net": net(
                row, "nonrept_positions_long_all", "nonrept_positions_short_all"
            ),
        }
    return out


def fetch_cme_cot(code: str) -> list[dict[str, Any]]:
    """Fetch one zero-API-key CFTC TFF contract history."""
    query = urllib.parse.urlencode(
        {
            "$where": f"cftc_contract_market_code='{code}'",
            "$order": "report_date_as_yyyy_mm_dd ASC",
            "$limit": "5000",
        }
    )
    return cast(list[dict[str, Any]], _get(f"{CFTC_TFF_API}?{query}"))


def write_cme_cot() -> None:
    """Write the combined weekly CME BTC/ETH CFTC TFF positioning CSV."""
    data: dict[str, dict[str, dict[str, float]]] = {}
    for asset, code in CME_COT_CONTRACTS.items():
        data[asset] = parse_cftc_tff_rows(fetch_cme_cot(code))
        time.sleep(0.2)
    dates = sorted({day for rows in data.values() for day in rows})
    fields = ["report_date", "release_date"]
    fields.extend(
        f"{asset}_{metric}" for asset in CME_COT_CONTRACTS for metric in CME_COT_METRICS
    )
    CME_COT_OUT.parent.mkdir(parents=True, exist_ok=True)
    with CME_COT_OUT.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(fields)
        for day in dates:
            release_date = (date.fromisoformat(day) + timedelta(days=3)).isoformat()
            row: list[str | float] = [day, release_date]
            for asset in CME_COT_CONTRACTS:
                values = data[asset].get(day, {})
                for metric in CME_COT_METRICS:
                    value = values.get(metric, math.nan)
                    row.append(value if math.isfinite(value) else "")
            writer.writerow(row)
    print(f"wrote {CME_COT_OUT} ({len(dates)} weeks)")


def write_macro_onchain(clock: Clock | None = None) -> None:
    """Write the 10-year BTC on-chain and macro daily CSV."""
    data: dict[str, dict[str, float]] = {}
    for col, (chart, sampled) in BLOCKCHAIN_CHARTS.items():
        if chart == "market-cap":
            data[col] = fetch_market_cap_chart(clock)
        else:
            data[col] = fetch_blockchain_chart(chart, sampled)
        time.sleep(0.2)
    for col, symbol in YAHOO_SYMBOLS.items():
        data[col] = fetch_yahoo_close(symbol)
        time.sleep(0.2)
    fields = ["date", *BLOCKCHAIN_CHARTS, *YAHOO_SYMBOLS]
    dates = sorted({day for rows in data.values() for day in rows})
    MACRO_ONCHAIN_OUT.parent.mkdir(parents=True, exist_ok=True)
    with MACRO_ONCHAIN_OUT.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(fields)
        for day in dates:
            w.writerow([day, *[data[col].get(day, "") for col in fields[1:]]])
    print(f"wrote {MACRO_ONCHAIN_OUT} ({len(dates)} days)")


if __name__ == "__main__":
    sys.exit(main())
