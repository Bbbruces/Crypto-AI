"""Point-in-time (PIT) token universe from the full Binance listing history (Q6).

Rules, all evaluated with information available BEFORE the bar they apply to:
* a token exists only from its first candle; nothing before it is filled in
* eligible at t: at least ``min_history_days`` candles before t, and a trailing median daily dollar
  volume (``volume_window`` days, ending at t-1) of at least ``min_dollar_volume``; illiquid tokens
  are never tradeable
* membership is set on each rebalance date (first bar of the month) as the ``top_n`` eligible
  tokens by that trailing dollar volume, and held until the next rebalance date; a member without
  a price at t is not tradeable at t
* missing data is never filled from the future (no back-fill); a held token whose price stops
  (delisting or gap) is force-sold at its last known close minus ``delist_haircut``
  (``simulate_xs(..., delist_haircut=...)``)
* everything at or after the final holdout start is cut off
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .datasets import splits
from .xsection import Panel


@dataclass(frozen=True)
class PITConfig:
    top_n: int = 30
    min_dollar_volume: float = 1_000_000.0   # trailing median USDT volume per day
    volume_window: int = 30
    min_history_days: int = 60
    delist_haircut: float = 0.10


def load_pit_daily(listing: dict[str, list[str]], start="2017-08-01", end=None, cache_dir="data_cache/binance"):
    """symbol -> daily OHLCV + quote_volume for every pair in the listing, cut at the holdout."""
    from ..data.sources.binance_vision import BinanceVision
    holdout = splits()["final_holdout"].start
    if end is not None:
        end = pd.Timestamp(end)
        end = end.tz_localize("UTC") if end.tzinfo is None else end
    end = min(end, holdout) if end is not None else holdout
    bv = BinanceVision("spot", cache_dir=cache_dir, pause=0.0)
    out = {}
    for sym, months in listing.items():
        if not months or months[0] >= f"{end:%Y-%m}":
            continue
        df = bv.ohlcv(sym, "1d", max(pd.Timestamp(start, tz="UTC"), pd.Timestamp(months[0] + "-01", tz="UTC")),
                      end - pd.Timedelta("1ns"))
        df = df[df.index < end]
        if len(df):
            out[sym.replace("USDT", "")] = df
    return out


def panels(universe: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, pd.DataFrame]:
    close = pd.DataFrame({s: d["close"] for s, d in universe.items()}).sort_index()
    qv = pd.DataFrame({s: d["quote_volume"] for s, d in universe.items()}).reindex(close.index)
    return close, qv


def membership(close: pd.DataFrame, quote_volume: pd.DataFrame, cfg: PITConfig = PITConfig()) -> pd.DataFrame:
    """Boolean time x token: is the token in the tradeable universe at bar t."""
    dv = quote_volume.rolling(cfg.volume_window, min_periods=cfg.volume_window).median().shift(1)
    age = close.notna().cumsum().shift(1).fillna(0)
    eligible = (dv >= cfg.min_dollar_volume) & (age >= cfg.min_history_days)
    month = close.index.to_period("M") if close.index.tz is None else close.index.tz_convert(None).to_period("M")
    first_of_month = pd.Series(month, index=close.index).ne(pd.Series(month, index=close.index).shift(1)).to_numpy()
    members = np.zeros(close.shape, dtype=bool)
    current = np.zeros(close.shape[1], dtype=bool)
    el, dvv = eligible.to_numpy(), dv.to_numpy()
    for t in range(len(close)):
        if first_of_month[t]:
            score = np.where(el[t], dvv[t], -np.inf)
            order = np.argsort(score)[::-1]
            order = order[np.isfinite(score[order])][: cfg.top_n]
            current = np.zeros(close.shape[1], dtype=bool)
            current[order] = True
        members[t] = current
    has_price = close.notna().to_numpy()
    return pd.DataFrame(members & has_price, index=close.index, columns=close.columns)


def pit_panel(universe: dict[str, pd.DataFrame], cfg: PITConfig = PITConfig()) -> tuple[Panel, pd.DataFrame]:
    close, qv = panels(universe)
    vol = pd.DataFrame({s: d["volume"] for s, d in universe.items()}).reindex(close.index)
    return Panel(close, vol), membership(close, qv, cfg)


def survivors_only(universe: dict[str, pd.DataFrame], listing: dict[str, list[str]],
                   alive_month: str) -> dict[str, pd.DataFrame]:
    """The biased alternative for comparison: only tokens that still have data in `alive_month`
    (i.e. the universe you get from today's exchange symbol list)."""
    alive = {s.replace("USDT", "") for s, m in listing.items() if m and m[-1] >= alive_month}
    return {s: d for s, d in universe.items() if s in alive}
