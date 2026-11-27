"""GeckoTerminal (DEX pools on any network) behind the common DataSource interface."""

from __future__ import annotations

import pandas as pd

from ..market_data import fetch_geckoterminal
from .base import SourceInfo, register_source


class GeckoTerminalSource:
    info = SourceInfo("geckoterminal", "dex", True,
                      "free tier: ~30 req/min, history capped (≈180 days on 1h, ≈1 year on 4h/1d); USD prices")

    def __init__(self, network: str = "solana", cache_dir: str = "data_cache"):
        self.network = network
        self.cache_dir = cache_dir

    def ohlcv(self, symbol: str, timeframe: str, start, end) -> pd.DataFrame:
        """`symbol` is the pool address."""
        df = fetch_geckoterminal(self.network, symbol, timeframe, 20_000, cache_dir=self.cache_dir, max_age_s=6 * 3600)
        from .binance_vision import utc
        start, end = utc(start), utc(end)
        df = df.copy()
        df["quote_volume"] = df["volume"]  # GeckoTerminal volume is already in USD
        return df[(df.index >= start) & (df.index <= end)]


@register_source("geckoterminal")
def _gecko(**kw):
    return GeckoTerminalSource(**kw)
