"""Research universe from Binance Public Data (downloaded by `crypto-ai data`).

Prices: spot klines until the USDⓈ-M perpetual exists, perpetual klines afterwards (so
BTC/ETH cover 2017+). Funding: the real per-bar funding of the perpetual (NaN before it
existed: the simulator then falls back to its constant assumption).
Everything at or after the final holdout start is cut off here, by construction.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from ..core.funding import FundingSchedule
from .datasets import splits

CACHE = Path("data_cache")


def _read(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, index_col=0)
    df.index = pd.to_datetime(df.index, utc=True, format="mixed")
    return df


def load_binance_universe(symbols: list[str], timeframe: str = "4h", cache: Path = CACHE,
                          end: pd.Timestamp | None = None) -> tuple[dict[str, pd.DataFrame], dict[str, np.ndarray]]:
    holdout = splits()["final_holdout"].start
    end = min(end, holdout) if end is not None else holdout
    universe, funding = {}, {}
    for sym in symbols:
        fut = _read(cache / f"binance_futures_{sym}_{timeframe}.csv")
        spot = _read(cache / f"binance_spot_{sym}_{timeframe}.csv")
        df = pd.concat([spot[spot.index < fut.index[0]], fut])[["open", "high", "low", "close", "volume"]]
        df = df[~df.index.duplicated(keep="last")].sort_index()
        df = df[df.index < end]
        name = sym.replace("USDT", "")
        universe[name] = df
        fpath = cache / f"binance_futures_{sym}_funding.csv"
        if fpath.exists():
            fs = FundingSchedule.from_binance_csv({name: fpath})
            funding[name] = fs.per_bar(name, df.index).to_numpy()
    return universe, funding


def market_regimes(universe: dict[str, pd.DataFrame], anchor: str = "BTC", window_days: int = 90,
                   threshold: float = 0.25, bars_per_day: int = 6) -> pd.Series:
    """bull / bear / sideways from the anchor's trailing 90-day trend (evaluation only)."""
    c = universe[anchor]["close"]
    trend = np.log(c / c.shift(window_days * bars_per_day))
    reg = pd.Series("sideways", index=c.index)
    reg[trend > threshold] = "bull"
    reg[trend < -threshold] = "bear"
    return reg.where(trend.notna())
