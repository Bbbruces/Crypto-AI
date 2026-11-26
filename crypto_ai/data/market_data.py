"""Market data sources: synthetic (offline), CSV and any ccxt exchange.

All loaders return a DataFrame indexed by UTC timestamp with columns
open, high, low, close, volume.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from ..config import MarketConfig

COLUMNS = ["open", "high", "low", "close", "volume"]
_FREQ = {"1m": "1min", "5m": "5min", "15m": "15min", "30m": "30min", "1h": "1h",
         "2h": "2h", "4h": "4h", "6h": "6h", "12h": "12h", "1d": "1D"}


def synthetic_ohlcv(bars: int = 4000, timeframe: str = "1h", seed: int = 7,
                    start_price: float = 30_000.0) -> pd.DataFrame:
    """Regime-switching price path: alternating trending and mean-reverting
    segments with volatility clustering. Useful for offline development and
    tests — never for judging real-world profitability."""
    rng = np.random.default_rng(seed)
    log_p = np.empty(bars)
    log_p[0] = np.log(start_price)
    anchor = log_p[0]
    vol = 0.006
    i = 1
    while i < bars:
        seg = int(rng.integers(150, 600))
        kind = rng.choice(["up", "down", "range"], p=[0.35, 0.25, 0.40])
        drift = {"up": 0.0006, "down": -0.0006, "range": 0.0}[kind]
        anchor = log_p[i - 1]
        for _ in range(seg):
            if i >= bars:
                break
            vol = np.clip(0.94 * vol + 0.06 * 0.006 + 0.002 * rng.standard_normal() ** 2 * 0.1, 0.002, 0.03)
            pull = -0.03 * (log_p[i - 1] - anchor) if kind == "range" else 0.0
            log_p[i] = log_p[i - 1] + drift + pull + vol * rng.standard_normal()
            i += 1
    close = np.exp(log_p)
    open_ = np.concatenate([[close[0]], close[:-1]])
    spread = np.abs(rng.standard_normal(bars)) * 0.003 * close
    high = np.maximum(open_, close) + spread
    low = np.minimum(open_, close) - spread
    volume = rng.lognormal(mean=3.0, sigma=0.5, size=bars)
    index = pd.date_range("2022-01-01", periods=bars, freq=_FREQ.get(timeframe, "1h"), tz="UTC")
    return pd.DataFrame({"open": open_, "high": high, "low": low, "close": close,
                         "volume": volume}, index=index)


def load_csv(path: str | Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    ts_col = next(c for c in df.columns if c.lower() in ("timestamp", "time", "date", "datetime"))
    if pd.api.types.is_numeric_dtype(df[ts_col]):
        df.index = pd.to_datetime(df[ts_col], utc=True, unit="ms")
    else:
        df.index = pd.to_datetime(df[ts_col], utc=True)
    df.columns = [c.lower() for c in df.columns]
    return df[COLUMNS].astype(float).sort_index()


def fetch_ccxt_ohlcv(exchange: str, symbol: str, timeframe: str, bars: int,
                     cache_dir: str | Path = "data_cache") -> pd.DataFrame:
    """Download (public, no API key) OHLCV history via ccxt, with paging and a CSV cache."""
    import ccxt  # optional dependency

    ex = getattr(ccxt, exchange)({"enableRateLimit": True})
    tf_ms = ex.parse_timeframe(timeframe) * 1000
    since = ex.milliseconds() - bars * tf_ms
    rows: list[list[float]] = []
    while len(rows) < bars:
        batch = ex.fetch_ohlcv(symbol, timeframe, since=since, limit=1000)
        if not batch:
            break
        rows.extend(batch)
        since = batch[-1][0] + tf_ms
        if len(batch) < 2:
            break
    df = pd.DataFrame(rows, columns=["timestamp", *COLUMNS]).drop_duplicates("timestamp")
    df.index = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    df = df[COLUMNS].astype(float).tail(bars)
    cache = Path(cache_dir)
    cache.mkdir(exist_ok=True)
    df.to_csv(cache / f"{exchange}_{symbol.replace('/', '-')}_{timeframe}.csv", index_label="timestamp")
    return df


GECKO_API = "https://api.geckoterminal.com/api/v2"
_GECKO_TF = {"1m": ("minute", 1), "5m": ("minute", 5), "15m": ("minute", 15), "1h": ("hour", 1),
             "4h": ("hour", 4), "12h": ("hour", 12), "1d": ("day", 1)}
_TF_SECONDS = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "4h": 14400, "12h": 43200, "1d": 86400}


def fetch_geckoterminal(network: str, pool: str, timeframe: str, bars: int,
                        cache_dir: str | Path = "data_cache", max_age_s: float = 600) -> pd.DataFrame:
    """DEX OHLCV for any pool on any network GeckoTerminal indexes (e.g. network="solana").

    Free API: ~30 requests/minute and limited history, so we page gently and cache.
    Prices are in USD. Only closed candles are returned.
    """
    import time

    from ..solana.http import request_json

    if timeframe not in _GECKO_TF:
        raise ValueError(f"GeckoTerminal supports {sorted(_GECKO_TF)}, not {timeframe!r}")
    unit, agg = _GECKO_TF[timeframe]
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    cache_file = cache / f"gecko_{network}_{pool[:12]}_{timeframe}.csv"
    cached = load_csv(cache_file) if cache_file.exists() else None
    if cached is not None and time.time() - cache_file.stat().st_mtime < max_age_s:
        return cached.tail(bars)  # fresh enough (free-tier history is capped, so fewer bars may exist)

    rows: dict[int, list[float]] = {}
    before: int | None = None
    have_until = int(cached.index[-1].timestamp()) if cached is not None and len(cached) >= bars else None
    while len(rows) < bars:
        url = f"{GECKO_API}/networks/{network}/pools/{pool}/ohlcv/{unit}?aggregate={agg}&limit=1000&currency=usd"
        if before is not None:
            url += f"&before_timestamp={before}"
        try:
            batch = request_json(url, backoff=10.0)["data"]["attributes"]["ohlcv_list"]
        except RuntimeError as exc:
            if "HTTP 401" in str(exc) and rows:
                break  # free tier history limit (~180 days) reached
            raise
        if not batch:
            break
        for r in batch:
            rows[int(r[0])] = [float(x) for x in r[1:6]]
        oldest = min(int(r[0]) for r in batch)
        if have_until is not None and oldest <= have_until:
            break  # the rest is in the cache
        if before is not None and oldest >= before:
            break
        before = oldest
        time.sleep(2.5)
    df = pd.DataFrame.from_dict(rows, orient="index", columns=COLUMNS).sort_index()
    df.index = pd.to_datetime(df.index, unit="s", utc=True)
    if cached is not None:
        df = pd.concat([cached, df])
        df = df[~df.index.duplicated(keep="last")].sort_index()
    closed = df.index + pd.Timedelta(seconds=_TF_SECONDS[timeframe]) <= pd.Timestamp.now(tz="UTC")
    df = df[closed]
    df.to_csv(cache_file, index_label="timestamp")
    return df.tail(bars)


def load_ohlcv(cfg: MarketConfig) -> pd.DataFrame:
    if cfg.source == "synthetic":
        return synthetic_ohlcv(cfg.bars, cfg.timeframe)
    if cfg.source == "csv":
        return load_csv(cfg.csv_path).tail(cfg.bars)
    if cfg.source == "geckoterminal":
        return fetch_geckoterminal(cfg.network, cfg.pool, cfg.timeframe, cfg.bars)
    if cfg.source == "ccxt":
        return fetch_ccxt_ohlcv(cfg.exchange, cfg.symbol, cfg.timeframe, cfg.bars)
    raise ValueError(f"Unknown data source {cfg.source!r}")
