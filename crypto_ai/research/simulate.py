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
    gross_tolerance: float = 0.02
    slippage_bps: float | None = None  # if set, cost_bps = fee + slippage, modelled exactly like the venue
    perp: bool = False                 # perpetuals: no cash constraint, funding, maintenance margin
    funding_rate_annual: float = 0.10
    funding_mode: str = "pessimistic"
    maintenance_margin: float = 0.05
    liquidation_fee: float = 0.01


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


def simulate_asset(signal: np.ndarray, close: np.ndarray, cfg: SimConfig, low: np.ndarray | None = None,
                   high: np.ndarray | None = None, funding: np.ndarray | None = None
                   ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Drift-aware fast simulation (matches core.Engine with one asset, equal weights, no
    regime haircut and no drawdown breaker; see tests/test_parity.py).

    Unlike `positions`/`pnl`, exposure drifts with the price between trades, the no-trade
    band is measured against the drifted exposure, and costs are paid on the bar of the
    trade on the actual exposure change. With `slippage_bps` set, fees are charged on the
    slipped fill price exactly as SimSpotVenue does.
    Returns (net return per bar, exposure after trading, traded flag per bar)."""
    n = len(close)
    r = np.zeros(n)
    r[1:] = close[1:] / close[:-1] - 1
    alpha = 1 - math.exp(math.log(0.5) / cfg.vol_halflife)
    var = pd.Series(r * r).ewm(alpha=alpha, adjust=False).mean().to_numpy()
    vol = np.sqrt(var * cfg.bars_per_year)
    with np.errstate(divide="ignore", invalid="ignore"):
        target = np.where(vol > 1e-9, signal * cfg.target_vol / vol, 0.0)
    lo = -cfg.max_leverage if cfg.allow_short else 0.0
    target = np.clip(np.nan_to_num(target), lo, cfg.max_leverage)
    if cfg.slippage_bps is None:
        slip, fee = 0.0, cfg.cost_bps / 1e4
    else:
        slip, fee = cfg.slippage_bps / 1e4, (cfg.cost_bps - cfg.slippage_bps) / 1e4
    ret = np.zeros(n)
    expo = np.zeros(n)
    traded = np.zeros(n, dtype=bool)
    fund = cfg.funding_rate_annual / cfg.bars_per_year
    mm, lf = cfg.maintenance_margin, cfg.liquidation_fee
    e = 0.0
    dead = False
    for i in range(n):
        if dead:
            continue  # account wiped out by a liquidation
        liquidated = False
        if i > 0 and cfg.perp and e != 0.0:
            adverse = (low[i] if e > 0 else high[i]) if low is not None else close[i]
            ra = adverse / close[i - 1] - 1
            a = abs(e)
            r_liq = (mm * a - 1) / (e - mm * a)  # move at which equity == maintenance
            if (e > 0 and ra <= r_liq) or (e < 0 and ra >= r_liq):
                remaining = max(0.0, (1 + e * r_liq) - lf * a * (1 + r_liq))
                ret[i] = remaining - 1
                e, liquidated = 0.0, True
                if remaining <= 0:
                    dead = True
                    continue
        if i > 0 and not liquidated:
            ret[i] = e * r[i]
            e = e * (1 + r[i]) / (1 + e * r[i]) if (1 + e * r[i]) != 0 else 0.0
            if cfg.perp and e != 0.0:
                if funding is not None and not np.isnan(funding[i]):
                    f = e * funding[i]      # real historical funding: longs pay positive rates
                else:
                    f = abs(e) * fund if cfg.funding_mode == "pessimistic" else e * fund
                ret[i] = (1 + ret[i]) * (1 - f) - 1
                e = e / (1 - f)
        t = target[i]
        over = abs(e) > cfg.max_leverage * (1 + cfg.gross_tolerance) and abs(e) > abs(t)
        if abs(t - e) >= cfg.band or (t == 0.0 and e != 0.0) or over:
            d = t - e
            if d > 0 and not cfg.perp:
                # spot: no borrowing; a buy is capped at the cash available (1 - e of equity)
                d = min(d, max(1.0 - e, 0.0) / ((1 + slip) * (1 + fee)))
            # equity lost to slippage and fees, as a fraction of pre-trade equity
            c = abs(d) * (slip + fee * (1 + slip)) if d > 0 else abs(d) * (slip + fee * (1 - slip))
            ret[i] = (1 + ret[i]) * (1 - c) - 1
            e = (e + d) / (1 - c)
            traded[i] = True
        expo[i] = e
    return ret, expo, traded
