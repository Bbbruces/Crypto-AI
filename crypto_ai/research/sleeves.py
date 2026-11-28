"""Market-neutral return sources ("diversifier sleeves") with real costs and funding.

carry  Cash-and-carry (Schmeling, Schrimpf & Todorov 2023, "Crypto Carry"): long spot, short the
       perpetual for the same notional, earning the funding longs pay to shorts. On only while the
       trailing 3-day funding exceeds an entry hurdle, off below an exit hurdle (hysteresis).
pairs  Pairs trading / statistical arbitrage (Gatev, Goetzmann & Rouwenhorst 2006): trade the
       mean reversion of the log price ratio of two assets, dollar neutral via perpetuals.

All series are per-bar net returns on the sleeve's capital; positions decided at bar t earn the
move t -> t+1 (no look-ahead). Parameters are fixed in research_log/regime_protocol.md.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

BPY = 2190


@dataclass(frozen=True)
class Costs:
    spot_bps: float = 15.0   # fee + slippage per spot trade
    perp_bps: float = 10.0   # fee + slippage per perp trade


def carry_sleeve(spot: pd.Series, perp: pd.Series, funding: pd.Series, entry: float = 0.10, exit: float = 0.05,
                 window: int = 18, perp_leverage: float = 2.0, costs: Costs = Costs()) -> pd.DataFrame:
    """funding: per-bar funding rate actually paid in each bar (positive = longs pay shorts)."""
    idx = spot.index.intersection(perp.index)
    s, p = spot.reindex(idx), perp.reindex(idx)
    f = funding.reindex(idx)
    ann = f.rolling(window, min_periods=window).mean() * BPY
    notional = perp_leverage / (1 + perp_leverage)           # spot leg fully paid + perp margin
    on = np.zeros(len(idx))
    state = 0.0
    a = ann.to_numpy()
    for i in range(len(idx)):
        if np.isnan(a[i]):
            state = 0.0
        elif state == 0.0 and a[i] > entry:
            state = 1.0
        elif state == 1.0 and a[i] < exit:
            state = 0.0
        on[i] = state
    held = np.concatenate([[0.0], on[:-1]])
    rs, rp = s.pct_change().fillna(0).to_numpy(), p.pct_change().fillna(0).to_numpy()
    fund = np.nan_to_num(f.to_numpy())
    trade = np.abs(np.diff(on, prepend=0.0))
    cost = trade * notional * (costs.spot_bps + costs.perp_bps) / 1e4
    ret = held * notional * (rs - rp + fund) - cost
    return pd.DataFrame({"ret": ret, "exposure": on * notional, "funding_ann": a}, index=idx)


def pairs_sleeve(close_a: pd.Series, close_b: pd.Series, fund_a: pd.Series, fund_b: pd.Series,
                 window: int = 540, entry_z: float = 2.0, exit_z: float = 0.5, stop_z: float = 4.0,
                 costs: Costs = Costs()) -> pd.DataFrame:
    """Long the ratio (long A / short B) when it is cheap, short it when rich; 0.5 notional per leg."""
    idx = close_a.index.intersection(close_b.index)
    a, b = close_a.reindex(idx), close_b.reindex(idx)
    x = np.log(a / b)
    z = ((x - x.rolling(window, min_periods=window).mean()) / x.rolling(window, min_periods=window).std()).to_numpy()
    pos = np.zeros(len(idx))
    state = 0.0
    for i in range(len(idx)):
        zi = z[i]
        if np.isnan(zi):
            state = 0.0
        elif state == 0.0:
            if zi > entry_z and zi < stop_z:
                state = -1.0
            elif zi < -entry_z and zi > -stop_z:
                state = 1.0
        elif abs(zi) < exit_z or abs(zi) > stop_z:
            state = 0.0
        pos[i] = state
    held = np.concatenate([[0.0], pos[:-1]])
    ra, rb = a.pct_change().fillna(0).to_numpy(), b.pct_change().fillna(0).to_numpy()
    fa, fb = np.nan_to_num(fund_a.reindex(idx).to_numpy()), np.nan_to_num(fund_b.reindex(idx).to_numpy())
    leg = 0.5
    ret = held * leg * (ra - rb) - held * leg * (fa - fb)    # long leg pays its funding, short leg receives
    ret -= np.abs(np.diff(pos, prepend=0.0)) * leg * 2 * costs.perp_bps / 1e4
    return pd.DataFrame({"ret": ret, "exposure": np.abs(pos), "z": z}, index=idx)


def joint_block_bootstrap(frame: pd.DataFrame, block: int = 42, seed: int = 0, demean: bool = True) -> pd.DataFrame:
    """Resample whole blocks of rows of a return/funding matrix (keeps cross-correlation and
    clustering within blocks, destroys predictability across blocks); optionally zero drift."""
    rng = np.random.default_rng(seed)
    n = len(frame)
    starts = rng.integers(0, max(1, n - block), size=n // block + 2)
    order = np.concatenate([np.arange(s0, s0 + block) for s0 in starts])[:n]
    out = frame.iloc[order].reset_index(drop=True)
    out.index = frame.index
    if demean:
        out = out - out.mean()
    return out
