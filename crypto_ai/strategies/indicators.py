"""Vectorised, causal technical indicators (value at t uses data up to t only)."""

from __future__ import annotations

import numpy as np
import pandas as pd


def ema(s: pd.Series, n: float) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(int(n)).mean()


def wma(s: pd.Series, n: int) -> pd.Series:
    n = int(n)
    w = np.arange(1, n + 1, dtype=float)
    return s.rolling(n).apply(lambda x: np.dot(x, w) / w.sum(), raw=True)


def true_range(df: pd.DataFrame) -> pd.Series:
    prev = df["close"].shift(1)
    return pd.concat([df["high"] - df["low"], (df["high"] - prev).abs(), (df["low"] - prev).abs()],
                     axis=1).max(axis=1)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    return true_range(df).ewm(alpha=1 / n, adjust=False).mean()  # Wilder smoothing


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / (dn + 1e-12))


def log_returns(close: pd.Series) -> pd.Series:
    return np.log(close).diff()


def rolling_vol(close: pd.Series, n: int) -> pd.Series:
    return log_returns(close).rolling(int(n)).std()


def zscore(s: pd.Series, n: int) -> pd.Series:
    return (s - s.rolling(int(n)).mean()) / (s.rolling(int(n)).std() + 1e-12)


def latch(long_entry, long_exit, short_entry=None, short_exit=None) -> np.ndarray:
    """Stateful position from boolean entry/exit arrays: +1 / 0 / -1."""
    le = np.asarray(long_entry, dtype=bool)
    lx = np.asarray(long_exit, dtype=bool)
    se = np.zeros_like(le) if short_entry is None else np.asarray(short_entry, dtype=bool)
    sx = np.zeros_like(le) if short_exit is None else np.asarray(short_exit, dtype=bool)
    out = np.zeros(len(le))
    state = 0.0
    for i in range(len(le)):
        if le[i]:
            state = 1.0
        elif se[i]:
            state = -1.0
        elif (state > 0 and lx[i]) or (state < 0 and sx[i]):
            state = 0.0
        out[i] = state
    return out


def hold_for(events: np.ndarray, direction: np.ndarray, bars: int) -> np.ndarray:
    """Keep a signal for `bars` bars after each event (direction +1/-1)."""
    out = np.zeros(len(events))
    left, cur = 0, 0.0
    for i in range(len(events)):
        if events[i]:
            left, cur = bars, direction[i]
        if left > 0:
            out[i] = cur
            left -= 1
    return out
