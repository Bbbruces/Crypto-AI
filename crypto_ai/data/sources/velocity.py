"""Read-only collector for Velocity (the relaunch of Drift, beta since September 2026).

Only GET requests to the public Data API (https://data.velocity.exchange, no key). The POST /tx/*
endpoints that build transactions are never used. No wallet, no keys, no signing.

What it gives phase D (evidence layer 2 and 3, see research_log/fase_d_protocol.md):
* the list of perp markets with fees, leverage limits and current open interest
* daily candles per market (fill and oracle OHLC, base/quote volume) since the relaunch
* funding-rate records per market (hourly); the hourly rate = fundingRate / oraclePriceTwap
* AMM bid/ask spread and open interest series (liquidity)
Old Drift history (before the April 2026 exploit) is not available from this API.
"""

from __future__ import annotations

import gzip
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import pandas as pd

BASE = "https://data.velocity.exchange"
CACHE = Path("data_cache/velocity")


def _get(path: str, params: dict[str, Any] | None = None, retries: int = 4) -> Any:
    url = f"{BASE}/{path.lstrip('/')}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "crypto-ai/0.1", "Accept-Encoding": "gzip"})
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
            if raw[:2] == b"\x1f\x8b":
                raw = gzip.decompress(raw)
            return json.loads(raw)
        except OSError:
            if attempt == retries - 1:
                raise
            time.sleep(2 ** attempt)
    raise RuntimeError("unreachable")


def perp_markets() -> list[dict[str, Any]]:
    return [m for m in _get("stats/markets")["markets"] if m.get("marketType") == "perp"]


def daily_candles(symbol: str, start: int | None = None, limit: int = 750) -> pd.DataFrame:
    """Daily candles (fill and oracle prices, volumes), newest first from the API, returned sorted."""
    params: dict[str, Any] = {"limit": limit}
    if start is not None:
        params["startTs"] = start
    recs = _get(f"market/{symbol}/candles/D", params).get("records", [])
    if not recs:
        return pd.DataFrame()
    df = pd.DataFrame(recs)
    df.index = pd.to_datetime(df["ts"], unit="s", utc=True)
    return df.drop(columns=["ts"]).sort_index().astype(float)


def funding_history(symbol: str, max_pages: int = 500) -> pd.DataFrame:
    """All funding-rate records (hourly) via paging; hourly rate = fundingRate / oraclePriceTwap."""
    rows, page = [], None
    for _ in range(max_pages):
        params: dict[str, Any] = {"limit": 750}          # API maximum
        if page is not None:
            params["page"] = page
        data = _get(f"market/{symbol}/fundingRates", params)
        rows += data.get("records", [])
        page = (data.get("meta") or {}).get("nextPage") or data.get("nextPage")
        if not page:
            break
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df.index = pd.to_datetime(df["ts"], unit="s", utc=True)
    for c in ("fundingRate", "fundingRateLong", "fundingRateShort", "oraclePriceTwap", "markPriceTwap"):
        df[c] = df[c].astype(float)
    df["hourly_rate"] = df["fundingRate"] / df["oraclePriceTwap"]
    return df[["hourly_rate", "fundingRate", "oraclePriceTwap", "markPriceTwap"]].sort_index()


def funding_by_day(symbol: str, start: pd.Timestamp, end: pd.Timestamp, pause: float = 0.05) -> pd.DataFrame:
    """Funding records day by day (the paged endpoint only reaches back about 30 days)."""
    rows = []
    for d in pd.date_range(start.normalize(), end.normalize(), freq="D"):
        data = _get(f"market/{symbol}/fundingRates/{d.year}/{d.month}/{d.day}")
        rows += data.get("records", [])
        time.sleep(pause)
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows).drop_duplicates(subset=["ts", "recordId"])
    df.index = pd.to_datetime(df["ts"], unit="s", utc=True)
    for c in ("fundingRate", "oraclePriceTwap", "markPriceTwap"):
        df[c] = df[c].astype(float)
    df["hourly_rate"] = df["fundingRate"] / df["oraclePriceTwap"]
    return df[["hourly_rate", "fundingRate", "oraclePriceTwap", "markPriceTwap"]].sort_index()


def amm_series(kind: str, market: str, start: int, end: int, samples: int = 200) -> Any:
    """kind: spreads | openInterest | bidAskPrice | oraclePrice | position."""
    return _get(f"amm/{kind}", {"marketName": market, "start": start, "end": end, "samples": samples})


def snapshot(cache: Path = CACHE) -> dict[str, Any]:
    """Fetch and cache markets, candles and funding for every perp market (read only)."""
    cache.mkdir(parents=True, exist_ok=True)
    markets = perp_markets()
    (cache / "markets.json").write_text(json.dumps(markets, indent=1))
    out = {"fetched": str(pd.Timestamp.now(tz="UTC")), "markets": len(markets), "per_market": {}}
    for m in markets:
        sym = m["symbol"]
        c = daily_candles(sym)
        f = funding_by_day(sym, c.index[0], pd.Timestamp.now(tz="UTC")) if len(c) else pd.DataFrame()
        if len(c):
            c.to_csv(cache / f"candles_D_{sym}.csv")
        if len(f):
            f.to_csv(cache / f"funding_{sym}.csv")
        out["per_market"][sym] = {"candles": len(c), "first_candle": str(c.index[0]) if len(c) else None,
                                  "funding_records": len(f), "first_funding": str(f.index[0]) if len(f) else None}
    (cache / "snapshot.json").write_text(json.dumps(out, indent=1))
    return out
