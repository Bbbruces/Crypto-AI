"""Classic quantitative strategies used by the signal agents."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .base import Strategy


class TimeSeriesMomentum(Strategy):
    """Volatility-normalised multi-horizon momentum (Moskowitz/Ooi/Pedersen style)."""

    name = "momentum"
    regime_affinity = {"trend": 1.5, "range": 0.4, "high_vol": 0.8}

    def __init__(self, horizons: tuple[int, ...] = (24, 72, 168), vol_window: int = 72):
        self.horizons = horizons
        self.vol_window = vol_window
        self.warmup = max(horizons) + vol_window

    def signals(self, df: pd.DataFrame) -> pd.Series:
        logp = np.log(df["close"])
        vol = logp.diff().rolling(self.vol_window).std()
        parts = [np.tanh((logp - logp.shift(h)) / (vol * np.sqrt(h))) for h in self.horizons]
        return sum(parts) / len(parts)


class BollingerMeanReversion(Strategy):
    """Fade z-score extremes relative to a rolling mean; exit near the mean."""

    name = "mean_reversion"
    regime_affinity = {"trend": 0.3, "range": 1.6, "high_vol": 0.6}

    def __init__(self, window: int = 48, entry_z: float = 2.0):
        self.window = window
        self.entry_z = entry_z
        self.warmup = window * 2

    def signals(self, df: pd.DataFrame) -> pd.Series:
        close = df["close"]
        z = (close - close.rolling(self.window).mean()) / close.rolling(self.window).std()
        return (-z / self.entry_z).clip(-1, 1)


class DonchianBreakout(Strategy):
    """Turtle-style channel breakout with a faster exit channel."""

    name = "breakout"
    regime_affinity = {"trend": 1.4, "range": 0.3, "high_vol": 1.0}

    def __init__(self, entry: int = 96, exit: int = 48):
        self.entry = entry
        self.exit = exit
        self.warmup = entry + 1

    def signals(self, df: pd.DataFrame) -> pd.Series:
        hi = df["high"].rolling(self.entry).max().shift(1).to_numpy()
        lo = df["low"].rolling(self.entry).min().shift(1).to_numpy()
        ex_hi = df["high"].rolling(self.exit).max().shift(1).to_numpy()
        ex_lo = df["low"].rolling(self.exit).min().shift(1).to_numpy()
        close = df["close"].to_numpy()
        pos = np.zeros(len(df))
        state = 0.0
        for i in np.flatnonzero(~np.isnan(hi)):
            c = close[i]
            if c > hi[i]:
                state = 1.0
            elif c < lo[i]:
                state = -1.0
            elif (state > 0 and c < ex_lo[i]) or (state < 0 and c > ex_hi[i]):
                state = 0.0
            pos[i] = state
        return pd.Series(pos, index=df.index)


class MovingAverageTrend(Strategy):
    """Fast/slow EMA spread, scaled by volatility into a continuous signal."""

    name = "trend_ma"
    regime_affinity = {"trend": 1.3, "range": 0.5, "high_vol": 0.9}

    def __init__(self, fast: int = 24, slow: int = 120):
        self.fast = fast
        self.slow = slow
        self.warmup = slow * 2

    def signals(self, df: pd.DataFrame) -> pd.Series:
        close = df["close"]
        spread = close.ewm(span=self.fast).mean() - close.ewm(span=self.slow).mean()
        scale = close.diff().rolling(self.slow).std() * np.sqrt(self.fast)
        return np.tanh(spread / scale)


REGISTRY: dict[str, type[Strategy]] = {
    cls.name: cls
    for cls in (TimeSeriesMomentum, BollingerMeanReversion, DonchianBreakout, MovingAverageTrend)
}


def build_strategies(names: list[str]) -> list[Strategy]:
    unknown = set(names) - REGISTRY.keys()
    if unknown:
        raise ValueError(f"Unknown strategies: {sorted(unknown)}; available: {sorted(REGISTRY)}")
    return [REGISTRY[n]() for n in names]
