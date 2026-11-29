"""Phase D long/short sleeve simulator and weight builders (research only; the core is unchanged).

Daily bars. Target weights are fractions of sleeve equity (+ long, - short). Decisions at the close
of day t trade at that close and earn day t+1. Funding: positive rate = longs pay, shorts receive.
A held asset whose price disappears (delisting / gap) is force-closed at its last close minus a
haircut. Orders are capped at a share of ADV (costs.CostModel). Reports net and gross exposure
and BTC beta (ex-ante from 90-day asset betas, and realised); dollar neutral is NOT assumed to be
beta neutral.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .costs import CostModel


def catchup_returns(close: pd.DataFrame, max_gap: int = 5) -> pd.DataFrame:
    """Daily returns; on the first day back after a data gap of at most `max_gap` days the return is
    booked over the whole gap (against the last known close). Missing days themselves stay NaN, so
    no signal is ever computed from a stale price."""
    last = close.ffill(limit=max_gap).shift(1)
    return (close / last - 1).where(close.notna())


# ---- weight builders (all causal: weights at t use data up to t) ----------------------------------
def quintile_ls(score: pd.DataFrame, members: pd.DataFrame, frac: float = 0.2, min_leg: int = 3) -> pd.DataFrame:
    """Long the top `frac` of members by score, short the bottom `frac`; each leg 0.5 gross, equal weight."""
    W = pd.DataFrame(0.0, index=score.index, columns=score.columns)
    S, M = score.to_numpy(), members.reindex_like(score).fillna(False).to_numpy(dtype=bool)
    for t in range(len(score)):
        ok = M[t] & np.isfinite(S[t])
        n = int(ok.sum())
        k = max(min_leg, int(math.floor(frac * n)))
        if n < 2 * min_leg:
            continue
        idx = np.where(ok)[0]
        order = idx[np.argsort(S[t, idx], kind="mergesort")]
        W.iloc[t, order[-k:]] = 0.5 / k
        W.iloc[t, order[:k]] = -0.5 / k
    return W


def segment_ls(labels: pd.DataFrame, close: pd.DataFrame, members: pd.DataFrame, lookback: int = 28) -> pd.DataFrame:
    """Equal-weight index per segment; long all members of the segment with the highest `lookback`
    return, short those of the lowest (0.5 gross each leg)."""
    ret = catchup_returns(close)
    W = pd.DataFrame(0.0, index=close.index, columns=close.columns)
    L = labels.reindex_like(close)
    M = members.reindex_like(close).fillna(False)
    for t in range(lookback, len(close)):
        lab, mem = L.iloc[t], M.iloc[t]
        window = ret.iloc[t - lookback + 1:t + 1]
        perf = {}
        for seg in pd.unique(lab[mem & lab.notna()]):
            cols = lab.index[(lab == seg) & mem]
            seg_ret = window[cols].mean(axis=1, skipna=True)            # equal-weight segment index
            if seg_ret.notna().sum() >= lookback // 2:
                perf[seg] = float((1 + seg_ret.fillna(0)).prod() - 1)
        if len(perf) < 2:
            continue
        best, worst = max(perf, key=perf.get), min(perf, key=perf.get)
        if best == worst:
            continue
        lc, sc = lab.index[(lab == best) & mem], lab.index[(lab == worst) & mem]
        W.loc[W.index[t], lc] = 0.5 / len(lc)
        W.loc[W.index[t], sc] = -0.5 / len(sc)
    return W


def rolling_beta(asset_ret: pd.DataFrame, btc_ret: pd.Series, window: int = 90) -> pd.DataFrame:
    """90-day beta of each asset to BTC using returns up to and including t."""
    cov = asset_ret.rolling(window, min_periods=window // 2).cov(btc_ret)
    var = btc_ret.rolling(window, min_periods=window // 2).var()
    return cov.div(var, axis=0)


def beta_hedge(W: pd.DataFrame, betas: pd.DataFrame, hedge: str = "BTC") -> pd.DataFrame:
    """Add a BTC position that sets the ex-ante portfolio beta to zero (net dollar exposure then != 0)."""
    out = W.copy()
    b = betas.reindex_like(W).fillna(1.0)
    port_beta = (W * b).sum(axis=1)
    out[hedge] = out.get(hedge, 0.0) - port_beta / b[hedge].replace(0, np.nan).fillna(1.0)
    return out


# ---- simulator ------------------------------------------------------------------------------------
@dataclass
class LSConfig:
    capital: float = 100_000.0
    target_vol: float | None = 0.20      # sleeve vol target (annual); None = no scaling
    vol_window: int = 60
    gross_cap: float = 2.0
    rebalance_every: int = 7
    delist_haircut: float = 0.10
    delist_after_days: int = 3          # a held asset is treated as delisted after this many missing days
    outage_share: float = 0.10          # >= this share of recently priced assets missing on one day ...
    outage_min_assets: int = 5          # ... and at least this many = a data outage, not delistings
    costs: CostModel = field(default_factory=CostModel)
    # phase F (defaults keep phase D/E bit-identical):
    pnl_identity: bool = False          # True: costs in start-of-day equity, so prod(1+ret) == equity path exactly
    missing_funding: str = "zero"       # "raise": NaN funding on a held asset is an error, never booked as 0


def simulate_ls(target: pd.DataFrame, close: pd.DataFrame, adv: pd.DataFrame, sigma: pd.DataFrame,
                funding: pd.DataFrame | None = None, btc_beta: pd.DataFrame | None = None,
                cfg: LSConfig = LSConfig(), start=None) -> pd.DataFrame:
    """target: base weights (dates x assets) as built above; rebalanced every `rebalance_every`
    days from `start`. adv / sigma: trailing estimates known BEFORE the bar (caller shifts them).
    Returns a daily frame with net return, its parts and exposure diagnostics."""
    idx = close.index
    cols = list(close.columns)
    tgt = target.reindex(index=idx, columns=cols).fillna(0.0).to_numpy()
    px = close.to_numpy(dtype=float)
    ADV = adv.reindex(index=idx, columns=cols).to_numpy(dtype=float)
    SIG = sigma.reindex(index=idx, columns=cols).to_numpy(dtype=float)
    FND_raw = (funding.reindex(index=idx, columns=cols).to_numpy(dtype=float)
               if funding is not None else np.zeros_like(px))
    FND = np.nan_to_num(FND_raw, nan=0.0)
    if cfg.missing_funding not in ("zero", "raise"):
        raise ValueError(cfg.missing_funding)
    BETA = btc_beta.reindex(index=idx, columns=cols).to_numpy(dtype=float) if btc_beta is not None else None
    t0 = int(idx.searchsorted(pd.Timestamp(start))) if start is not None else 0
    w = np.zeros(len(cols))
    last_px = np.full(len(cols), np.nan)          # last known close (marks held assets through data gaps)
    last_seen = np.full(len(cols), -10**9)       # index of the last day with a price
    streak = np.zeros(len(cols), dtype=int)
    equity = cfg.capital
    hist: list[float] = []
    rows = []
    for t in range(len(idx)):
        equity_start = equity
        rec = {"ret": 0.0, "gross_ret": 0.0, "costs": 0.0, "funding": 0.0, "delist_loss": 0.0,
               "data_outage": False, "missing_held": 0,
               "orders": 0, "capped": 0, "order_pct_adv_max": 0.0, "order_pct_adv_mean": np.nan,
               "turnover": 0.0}                  # diagnostic only: traded notional / equity
        have = np.isfinite(px[t])
        if t > 0:
            # return since the last known close (catches up after a data gap); 0 while missing
            r = np.where(have & np.isfinite(last_px), px[t] / last_px - 1, 0.0)
            alive = (t - last_seen) <= 5             # priced within the last 5 days (excludes long-dead assets)
            n_missing = int((alive & ~have).sum())
            outage = alive.sum() > 0 and n_missing >= cfg.outage_min_assets and n_missing / alive.sum() >= cfg.outage_share
            rec["data_outage"] = bool(outage)
            rec["missing_held"] = int(((w != 0) & ~have).sum())
            if not outage:                       # a market-wide gap is not an individual delisting
                streak = np.where(have, 0, streak + (w != 0))
            gone = (w != 0) & (streak >= cfg.delist_after_days)
            if gone.any():                       # delisted: forced exit at the last close minus the haircut
                loss = float(np.abs(w[gone]).sum()) * cfg.delist_haircut
                rec["delist_loss"] = -loss
                w = np.where(gone, 0.0, w)
                streak = np.where(gone, 0, streak)
            gross = float(np.dot(w, r))
            if cfg.missing_funding == "raise" and funding is not None:
                bad = (w != 0) & ~np.isfinite(FND_raw[t])
                if bad.any():
                    raise ValueError(f"missing funding for held {[cols[i] for i in np.where(bad)[0]]} on {idx[t]}")
            fund = -float(np.dot(w, FND[t]))      # longs pay positive funding, shorts receive
            rec["gross_ret"], rec["funding"] = gross, fund
            total = gross + fund + rec["delist_loss"]
            w = w * (1 + r) / (1 + total) if (1 + total) > 0 else w * 0
            equity *= 1 + total
            rec["ret"] = total
        last_px = np.where(have, px[t], last_px)
        last_seen = np.where(have, t, last_seen)
        if t >= t0 and (t - t0) % cfg.rebalance_every == 0:
            base = tgt[t]
            scale = 1.0
            if cfg.target_vol is not None and len(hist) >= cfg.vol_window:
                rv = float(np.std(hist[-cfg.vol_window:]) * math.sqrt(365))
                scale = cfg.target_vol / rv if rv > 0 else 1.0
            g = float(np.abs(base).sum())
            if g > 0:
                scale = min(scale, cfg.gross_cap / g)
            desired = base * scale
            cost, pcts = 0.0, []
            for i in np.where(np.abs(desired - w) > 1e-12)[0]:
                order = (desired[i] - w[i]) * equity
                if not np.isfinite(px[t, i]):
                    continue                     # no price today: cannot trade this asset
                capped, was = cfg.costs.cap(order, ADV[t, i])
                rec["orders"] += 1
                rec["capped"] += int(was)
                if ADV[t, i] > 0 and np.isfinite(ADV[t, i]):
                    pcts.append(abs(capped) / ADV[t, i])
                cost += cfg.costs.cost(capped, ADV[t, i], SIG[t, i])
                rec["turnover"] += abs(capped) / equity
                w[i] += capped / equity
            if pcts:
                rec["order_pct_adv_max"], rec["order_pct_adv_mean"] = float(max(pcts)), float(np.mean(pcts))
            c = cost / equity
            c_book = cost / equity_start if cfg.pnl_identity else c    # legacy books c (post-move equity)
            rec["costs"] = -c_book
            rec["ret"] -= c_book
            equity *= 1 - c
            w = w / (1 - c) if c < 1 else w * 0
        hist.append(rec["ret"])
        rec["equity"] = equity / cfg.capital            # diagnostic: internal equity path (start = 1)
        rec["net_exposure"], rec["gross_exposure"] = float(w.sum()), float(np.abs(w).sum())
        rec["n_long"], rec["n_short"] = int((w > 0).sum()), int((w < 0).sum())
        rec["ex_ante_beta"] = float(np.nansum(w * BETA[t])) if BETA is not None else np.nan
        rows.append(rec)
    return pd.DataFrame(rows, index=idx)


def summary(res: pd.DataFrame, btc_ret: pd.Series | None = None, bpy: int = 365) -> dict:
    r = res["ret"]
    eq = (1 + r).cumprod()
    years = len(r) / bpy
    sd = r.std()
    dn = np.sqrt(np.mean(np.minimum(r, 0) ** 2))
    mdd = float((1 - eq / eq.cummax()).max())
    cagr = float(eq.iloc[-1] ** (1 / years) - 1) if years > 0 and eq.iloc[-1] > 0 else -1.0
    out = {"cagr": cagr, "sharpe": float(r.mean() / sd * math.sqrt(bpy)) if sd > 0 else 0.0,
           "sortino": float(r.mean() / dn * math.sqrt(bpy)) if dn > 0 else 0.0, "max_drawdown": mdd,
           "calmar": cagr / mdd if mdd > 0 else 0.0,
           "gross_return_sum": float(res["gross_ret"].sum()), "costs_sum": float(res["costs"].sum()),
           "funding_sum": float(res["funding"].sum()), "delist_sum": float(res["delist_loss"].sum()),
           "net_exposure_mean": float(res["net_exposure"].mean()), "net_exposure_absmax": float(res["net_exposure"].abs().max()),
           "gross_exposure_mean": float(res["gross_exposure"].mean()),
           "ex_ante_beta_mean": float(res["ex_ante_beta"].mean()), "orders": int(res["orders"].sum()),
           "capped_share": float(res["capped"].sum() / max(1, res["orders"].sum())),
           "order_pct_adv_max": float(res["order_pct_adv_max"].max())}
    if btc_ret is not None:
        b = btc_ret.reindex(r.index)
        ok = b.notna()
        out["realised_beta"] = float(np.cov(r[ok], b[ok])[0, 1] / b[ok].var()) if ok.sum() > 30 else float("nan")
    return out
