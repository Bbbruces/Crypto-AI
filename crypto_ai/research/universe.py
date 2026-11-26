"""A universe of liquid Solana tokens, resolved to their deepest GeckoTerminal pool."""

from __future__ import annotations

import json
import logging
import time
import urllib.parse
from pathlib import Path

import pandas as pd

from ..data import fetch_geckoterminal

log = logging.getLogger(__name__)

DEFAULT_TOKENS = ["SOL", "JUP", "JTO", "RAY", "BONK", "WIF", "PYTH", "ORCA", "RENDER", "W", "POPCAT", "HNT"]
QUOTES = {"USDC", "USDT", "SOL", "WSOL"}


def resolve_pools(tokens: list[str], cache_dir: str | Path = "data_cache", min_liquidity: float = 500_000) -> dict[str, str]:
    from ..solana.http import request_json

    cache = Path(cache_dir) / "universe.json"
    known: dict[str, str | None] = json.loads(cache.read_text()) if cache.exists() else {}
    for sym in tokens:
        if sym in known:
            continue
        q = urllib.parse.urlencode({"query": sym, "network": "solana"})
        data = request_json(f"https://api.geckoterminal.com/api/v2/search/pools?{q}", backoff=10.0)["data"]
        # Rank by real 24h volume: reported liquidity is easily spoofed by scam pools.
        best, best_vol, best_liq = None, 0.0, 0.0
        for pool in data:
            a = pool["attributes"]
            base, _, quote = a["name"].partition(" / ")
            liq = float(a.get("reserve_in_usd") or 0)
            vol = float((a.get("volume_usd") or {}).get("h24") or 0)
            if (base.strip().upper() == sym and quote.split()[0].upper() in QUOTES
                    and liq >= min_liquidity and vol > best_vol):
                best, best_vol, best_liq = a["address"], vol, liq
        if best:
            known[sym] = best
            log.info("%s -> %s (24h volume $%.0f, liquidity $%.0f)", sym, best, best_vol, best_liq)
        else:
            known[sym] = None  # remember misses so we don't search again
            log.warning("no liquid pool found for %s", sym)
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(known, indent=2))
        time.sleep(2.5)
    return {s: known[s] for s in tokens if known.get(s)}


def load_universe(tokens: list[str] | None = None, timeframe: str = "4h", min_bars: int = 1000,
                  cache_dir: str | Path = "data_cache", max_age_s: float = 6 * 3600) -> dict[str, pd.DataFrame]:
    pools = resolve_pools(tokens or DEFAULT_TOKENS, cache_dir)
    out: dict[str, pd.DataFrame] = {}
    for sym, pool in pools.items():
        df = fetch_geckoterminal("solana", pool, timeframe, 20_000, cache_dir=cache_dir, max_age_s=max_age_s)
        df = df[(df["close"] > 0) & (df["high"] >= df["low"])]
        if len(df) >= min_bars:
            out[sym] = df
        else:
            log.warning("%s: only %d bars, skipped", sym, len(df))
    return out
