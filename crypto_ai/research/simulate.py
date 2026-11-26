"""Fast vectorised simulation of one signal on one asset.

Mirrors the live risk/execution rules: EWMA volatility targeting, leverage cap,
long-only (spot) by default, a no-trade band and proportional trading costs.
A position decided at the close of bar t earns the return of bar t+1.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class SimConfig:
    bars_per_year: int = 2190
    target_vol: float = 0.40
    max_leverage: float = 1.0
    allow_short: bool = False
    band: float = 0.15
    cost_bps: float = 15.0
    vol_halflife: int = 48


def positions(signal: np.ndarray, close: np.ndarray, cfg: SimConfig) -> np.ndarray:
    r = np.zeros(len(close))
    r[1:] = close[1:] / close[:-1] - 1
    alpha = 1 - math.exp(math.log(0.5) / cfg.vol_halflife)
    var = pd.Series(r * r).ewm(alpha=alpha, adjust=False).mean().to_numpy()
    vol = np.sqrt(var * cfg.bars_per_year)
    with np.errstate(divide="ignore", invalid="ignore"):
        target = np.where(vol > 1e-9, signal * cfg.target_vol / vol, 0.0)
    lo = -cfg.max_leverage if cfg.allow_short else 0.0
    target = np.clip(np.nan_to_num(target), lo, cfg.max_leverage)
    pos = np.empty(len(target))
    cur = 0.0
    band = cfg.band
    for i in range(len(target)):
        t = target[i]
        if abs(t - cur) >= band or (t == 0.0 and cur != 0.0):
            cur = t
        pos[i] = cur
    return pos


def pnl(pos: np.ndarray, close: np.ndarray, cost_bps: float) -> np.ndarray:
    """Per-bar net return series (index aligned to the bar where it is earned)."""
    r = np.zeros(len(close))
    r[1:] = close[1:] / close[:-1] - 1
    held = np.concatenate([[0.0], pos[:-1]])
    trade_cost = np.abs(np.diff(pos, prepend=0.0)) * cost_bps / 1e4  # paid on the bar the trade happens
    return held * r - trade_cost


def metrics(ret: np.ndarray, pos: np.ndarray, bars_per_year: int) -> dict[str, float]:
    n = len(ret)
    if n < 2:
        return {"ret": 0.0, "sharpe": 0.0, "vol": 0.0, "maxdd": 0.0, "trades": 0, "exposure": 0.0, "turnover": 0.0}
    equity = np.cumprod(1 + ret)
    sd = ret.std()
    trades = int((np.abs(np.diff(pos)) > 1e-12).sum())
    return {
        "ret": float(equity[-1] - 1),
        "sharpe": float(ret.mean() / sd * math.sqrt(bars_per_year)) if sd > 0 else 0.0,
        "vol": float(sd * math.sqrt(bars_per_year)),
        "maxdd": float((1 - equity / np.maximum.accumulate(equity)).max()),
        "trades": trades,
        "exposure": float(np.abs(pos).mean()),
        "turnover": float(np.abs(np.diff(pos)).sum() / n * bars_per_year),
    }
