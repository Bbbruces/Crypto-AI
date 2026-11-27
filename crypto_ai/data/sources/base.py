"""Common interface for every market-data source.

A source returns OHLCV as a DataFrame indexed by UTC bar-open time with columns
open, high, low, close, volume (base units) and, where available, quote_volume
(USD/USDT), trades and liquidity_usd. Perpetual venues may also provide funding().
Sources are registered by name so ingestion code never imports a concrete source.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Protocol

import pandas as pd

OHLCV = ["open", "high", "low", "close", "volume"]


@dataclass(frozen=True)
class SourceInfo:
    name: str
    kind: str            # cex_spot | cex_perp | dex
    free: bool
    notes: str = ""


class DataSource(Protocol):
    info: SourceInfo

    def ohlcv(self, symbol: str, timeframe: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame: ...


_REGISTRY: dict[str, Callable[..., DataSource]] = {}


def register_source(name: str):
    def deco(factory):
        _REGISTRY[name] = factory
        return factory
    return deco


def get_source(name: str, **kwargs) -> DataSource:
    if name not in _REGISTRY:
        # import built-in sources lazily so registration happens
        from . import binance_vision, geckoterminal  # noqa: F401
    try:
        return _REGISTRY[name](**kwargs)
    except KeyError:
        raise ValueError(f"unknown data source {name!r}; known: {sorted(_REGISTRY)}") from None
