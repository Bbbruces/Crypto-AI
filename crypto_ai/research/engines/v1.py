"""Engine v1 — FROZEN on 2026-11-27. Do not modify (see package docstring).

Copied verbatim from research/simulate.py and research/xsection.simulate_xs as used by
the tournaments of 2026-11-26 and the forward-league registrations of that day.

Known simplifications (fixed in later engines, kept here on purpose):
  * exposure is held constant between trades (costless implicit rebalancing);
  * fills at the decision bar's close; costs proportional to exposure change;
  * long-only by default; shorts (if enabled) have no funding/borrow costs.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd


@dataclass
class Panel:
    close: pd.DataFrame   # time x token
    volume: pd.DataFrame

    @classmethod
    def from_universe(cls, universe: dict[str, pd.DataFrame]) -> "Panel":
        close = pd.DataFrame({s: d["close"] for s, d in universe.items()}).sort_index()
        volume = pd.DataFrame({s: d["volume"] for s, d in universe.items()}).reindex(close.index)
        return cls(close, volume)

    @property
    def logret(self) -> pd.DataFrame:
        return np.log(self.close).diff()

    @property
    def market(self) -> pd.Series:
        """Equal-weight market return of the tokens available at each bar."""
        return self.logret.mean(axis=1, skipna=True)


def combined_score(factors: list[XSFactor], panel: Panel) -> pd.DataFrame:
    """Teams average the members' cross-sectional percentile ranks."""
    ranks = [f.score(panel).replace([np.inf, -np.inf], np.nan).rank(axis=1, pct=True) for f in factors]
    out = ranks[0]
    for r in ranks[1:]:
        out = out.add(r, fill_value=np.nan)
    return out / len(ranks)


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


def simulate_xs(score: pd.DataFrame, panel: Panel, port: dict[str, Any], bars_per_year: int,
                target_vol: float = 0.40, cost_bps: float = 15.0, max_gross: float = 1.0,
                min_trade: float = 0.02) -> tuple[pd.Series, pd.Series]:
    """Long-only top-k portfolio with drifting weights, rebalanced every `rebalance` bars.
    Returns (net return series, gross exposure series)."""
    close = panel.close
    simple = close.pct_change().to_numpy()
    sc = score.reindex_like(close).to_numpy()
    vol = panel.logret.rolling(72, min_periods=24).std().to_numpy() * math.sqrt(bars_per_year)
    T, N = close.shape
    use_filter = port["market_ma"] >= 20
    if use_filter:
        idx = panel.market.fillna(0).cumsum()
        ok_market = (idx > idx.rolling(port["market_ma"], min_periods=20).mean()).to_numpy()
    w = np.zeros(N)
    rets = np.zeros(T)
    gross = np.zeros(T)
    reb, k = max(1, port["rebalance"]), max(1, port["top_k"])
    cost = cost_bps / 1e4
    for t in range(T):
        if t > 0:
            r = np.nan_to_num(simple[t])
            port_r = float(np.dot(w, r))
            rets[t] = port_r
            grown = w * (1 + r)
            w = grown / (1 + port_r) if (1 + port_r) > 0 else grown
        if t % reb == 0:
            s = sc[t]
            valid = ~np.isnan(s) & ~np.isnan(vol[t]) & ~np.isnan(simple[t])
            target = np.zeros(N)
            if valid.sum() >= k + 1 and (not use_filter or ok_market[t]):
                order = np.argsort(np.where(valid, s, -np.inf))[::-1][:k]
                raw = 1 / vol[t, order] if port["inv_vol"] else np.ones(k)
                raw = raw / raw.sum()
                port_vol = float(np.dot(raw, vol[t, order]))  # conservative: ignores diversification
                scale = min(max_gross, target_vol / port_vol) if port_vol > 0 else 0.0
                target[order] = raw * scale
            delta = target - w
            if np.abs(delta).sum() >= min_trade or (target.sum() == 0 and w.sum() > 0):
                rets[t] -= np.abs(delta).sum() * cost
                w = target
        gross[t] = w.sum()
    return pd.Series(rets, index=close.index), pd.Series(gross, index=close.index)
