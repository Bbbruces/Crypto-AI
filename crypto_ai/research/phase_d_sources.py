"""Phase D sources that need more than a score (research only): point-in-time perps universe,
segment labels, rolling pairs (formation -> trading) and cash-and-carry v2.

Everything is causal: a decision at day t uses data up to and including t; pairs are chosen on the
formation window only and traded in the following window.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from .diversification import adf_stat, half_life
from .universe_pit import PITConfig, membership


# ---- point-in-time perps universe -----------------------------------------------------------------
def load_perps_daily(listing: dict[str, dict], end=None, cache_dir="data_cache/binance",
                     missing_funding: str = "zero") -> dict[str, pd.DataFrame]:
    """symbol -> daily OHLCV + quote_volume + funding (sum of events paid for holding during the day).

    missing_funding:
      "zero" (legacy, phase D/E reproduction): days without events -> 0.0 (known flaw, audit E 3.5);
      "nan"  (phase F): funding is NaN unless the day's events cover 24 hours (missing file, missing
             events or a partial day are never booked as zero)."""
    if missing_funding not in ("zero", "nan"):
        raise ValueError(missing_funding)
    from ..data.sources.binance_vision import BinanceVision
    from .datasets import splits
    holdout = splits()["final_holdout"].start
    if end is not None:
        end = pd.Timestamp(end)
        end = end.tz_localize("UTC") if end.tzinfo is None else end
    end = min(end, holdout) if end is not None else holdout
    bv = BinanceVision("futures", cache_dir=cache_dir, pause=0.0)
    out = {}
    for sym, m in listing.items():
        months = [x for x in m["klines"] if x < f"{end:%Y-%m}"]
        if not months:
            continue
        start = pd.Timestamp(months[0] + "-01", tz="UTC")
        df = bv.ohlcv(sym, "1d", start, end - pd.Timedelta("1ns"))
        df = df[df.index < end]
        if df.empty:
            continue
        f = bv.funding(sym, start, end)
        if missing_funding == "zero":
            if len(f):
                # an event at time e pays for holding over the 8h before it: day d covers (d, d+1]
                day = (f.index - pd.Timedelta("1ns")).floor("D")
                df["funding"] = f["funding_rate"].groupby(day).sum().reindex(df.index).fillna(0.0)
            else:
                df["funding"] = 0.0
        else:
            df["funding"] = np.nan
            if len(f):
                day = (f.index - pd.Timedelta("1ns")).floor("D")
                hrs = pd.to_numeric(f["interval_hours"], errors="coerce").fillna(8.0)
                rate = f["funding_rate"].groupby(day).sum().reindex(df.index)
                cover = hrs.groupby(day).sum().reindex(df.index).fillna(0.0)
                df["funding"] = rate.where(np.isclose(cover, 24.0))
        out[sym.replace("USDT", "")] = df
    return out


PERPS_PIT = PITConfig(top_n=40, min_dollar_volume=5_000_000.0, volume_window=30, min_history_days=60, delist_haircut=0.10)


def perps_panels(universe: dict[str, pd.DataFrame], cfg: PITConfig = PERPS_PIT) -> dict[str, pd.DataFrame]:
    close = pd.DataFrame({s: d["close"] for s, d in universe.items()}).sort_index()
    get = lambda c: pd.DataFrame({s: d[c] for s, d in universe.items()}).reindex(close.index)
    qv, fund = get("quote_volume"), get("funding")
    from .xs_ls import catchup_returns
    ret = catchup_returns(close)
    return {"close": close, "high": get("high"), "quote_volume": qv, "funding": fund, "ret": ret,
            "members": membership(close, qv, cfg),
            "adv": qv.rolling(30, min_periods=10).median().shift(1),          # known before the day
            "sigma": ret.rolling(30, min_periods=10).std().shift(1)}


# ---- segment labels (point in time) -----------------------------------------------------------------
def _tertiles(values: pd.DataFrame, members: pd.DataFrame) -> pd.DataFrame:
    v = values.where(members)
    r = v.rank(axis=1, pct=True)
    return r.apply(lambda col: pd.cut(col, [0, 1 / 3, 2 / 3, 1.0], labels=["low", "mid", "high"]).astype(object))


def segment_labels(kind: str, p: dict[str, pd.DataFrame], btc: str = "BTC") -> pd.DataFrame:
    m = p["members"]
    if kind == "size":
        return _tertiles(p["adv"], m)
    if kind == "majors":
        lab = pd.DataFrame("alt", index=m.index, columns=m.columns, dtype=object)
        lab[[c for c in ("BTC", "ETH") if c in lab.columns]] = "major"
        return lab.where(m)
    if kind == "age":
        age = p["close"].notna().cumsum().shift(1)
        return _tertiles(age, m)
    if kind == "beta":
        from .xs_ls import rolling_beta
        return _tertiles(rolling_beta(p["ret"], p["ret"][btc]), m)
    raise KeyError(kind)


# ---- D2 rolling pairs ---------------------------------------------------------------------------------
def select_pairs(logp: pd.DataFrame, candidates: list[list[str]], method: str, n_pairs: int = 10) -> list[dict[str, Any]]:
    """Choose pairs on the formation window only. candidates: groups (volume tertiles) to pair within."""
    found = []
    for group in candidates:
        for i, a in enumerate(group):
            for b in group[i + 1:]:
                x, y = logp[a].to_numpy(), logp[b].to_numpy()
                ok = np.isfinite(x) & np.isfinite(y)
                if ok.mean() < 0.95:
                    continue
                x, y = x[ok], y[ok]
                if method == "distance":
                    na, nb = x - x[0], y - y[0]                       # normalised cumulative log return
                    spread = na - nb
                    found.append({"a": a, "b": b, "score": float(np.sum(spread ** 2)), "beta": 1.0, "alpha": 0.0,
                                  "mu": float(spread.mean()), "sd": float(spread.std()), "x0": x[0], "y0": y[0]})
                elif method == "coint":
                    try:
                        beta, alpha = np.polyfit(y, x, 1)
                        resid = x - (alpha + beta * y)
                        stat, hl = adf_stat(resid), half_life(resid)
                    except (np.linalg.LinAlgError, ValueError):     # degenerate series: pair not eligible
                        continue
                    if stat < -3.0 and 2 <= hl <= 30:
                        found.append({"a": a, "b": b, "score": float(stat), "beta": float(beta), "alpha": float(alpha),
                                      "mu": float(resid.mean()), "sd": float(resid.std()), "x0": 0.0, "y0": 0.0})
                else:
                    raise KeyError(method)
    found.sort(key=lambda d: d["score"])
    return [d for d in found if d["sd"] > 0][:n_pairs]


def pairs_weights(close: pd.DataFrame, members: pd.DataFrame, adv: pd.DataFrame, method: str, start,
                  formation: int = 180, trading: int = 30, n_pairs: int = 10, entry: float = 2.0,
                  exit_: float = 0.5, stop: float = 4.0) -> tuple[pd.DataFrame, list[dict]]:
    """Daily target weights from rolling formation/trading windows; each pair has 1/n_pairs of the
    capital with a +0.5 / -0.5 dollar split of that slice (dollar neutral per pair)."""
    logp = np.log(close)
    W = pd.DataFrame(0.0, index=close.index, columns=close.columns)
    log = []
    t = int(close.index.searchsorted(pd.Timestamp(start)))
    while t < len(close):
        f0 = t - formation
        if f0 < 0:
            t += trading
            continue
        mem = members.iloc[t - 1]                                    # members known at formation end
        names = [c for c in close.columns if mem.get(c, False)]
        rank = adv.iloc[t - 1][names].rank(pct=True)
        groups = [[n for n in names if lo < rank[n] <= hi] for lo, hi in ((0, 1 / 3), (1 / 3, 2 / 3), (2 / 3, 1.0))]
        pairs = select_pairs(logp.iloc[f0:t], groups, method, n_pairs)
        log.append({"trade_start": str(close.index[t]), "pairs": [(p["a"], p["b"]) for p in pairs]})
        state = {i: 0 for i in range(len(pairs))}
        stopped: set[int] = set()
        for k in range(t, min(t + trading, len(close))):
            for i, p in enumerate(pairs):
                xa, yb = logp.iloc[k][p["a"]], logp.iloc[k][p["b"]]
                if not (np.isfinite(xa) and np.isfinite(yb)) or i in stopped:
                    state[i] = 0
                    continue
                s = (xa - p["x0"]) - (yb - p["y0"]) if method == "distance" else xa - (p["alpha"] + p["beta"] * yb)
                z = (s - p["mu"]) / p["sd"]
                if state[i] == 0:
                    if z > entry and z < stop:
                        state[i] = -1                                  # spread rich: short a, long b
                    elif z < -entry and z > -stop:
                        state[i] = 1
                elif abs(z) < exit_:
                    state[i] = 0
                elif abs(z) > stop:
                    state[i] = 0
                    stopped.add(i)
                if state[i]:
                    W.iat[k, W.columns.get_loc(p["a"])] += state[i] * 0.5 / n_pairs
                    W.iat[k, W.columns.get_loc(p["b"])] -= state[i] * 0.5 / n_pairs
        t += trading
    return W, log


# ---- D3a cash-and-carry v2 ------------------------------------------------------------------------------
def carry_v2(perp_close: pd.DataFrame, spot_close: pd.DataFrame, funding: pd.DataFrame, members: pd.DataFrame,
             perp_high: pd.DataFrame, adv: pd.DataFrame, sigma: pd.DataFrame, costs, start, max_positions: int = 10,
             perp_leverage: float = 2.0, maintenance: float = 0.05, liq_fee: float = 0.01,
             spot_adv: pd.DataFrame | None = None, capital: float = 100_000.0) -> pd.DataFrame:
    """Long spot / short perp per token. Entry when the funding of the last 7 days exceeds 2 x the
    round-trip fee + spread cost (both legs, in and out; impact excluded from the HURDLE only);
    exit when it turns negative. Every trade pays the full cost model (fee + spread + impact) on both
    legs, spot leg against the spot ADV. Capital split equally over at most `max_positions`;
    each position: spot notional n and short perp notional n with perp margin n / leverage (so
    n = slice / (1 + 1/leverage)). A short-perp liquidation is checked on the daily high."""
    idx = perp_close.index
    f7 = funding.rolling(7, min_periods=7).sum()
    priced = perp_close.notna()
    alive_prev = priced.rolling(5, min_periods=1).max().shift(1).fillna(0).astype(bool)   # priced in the last 5 days
    rt_cost = 2 * (costs.fee_bps + costs.spot_fee_bps + 2 * costs.half_spread_bps) / 1e4
    hold: dict[str, dict] = {}
    rows = []
    t0 = int(idx.searchsorted(pd.Timestamp(start)))
    for t in range(1, len(idx)):
        alive = alive_prev.iloc[t]
        n_missing = int((alive & ~priced.iloc[t]).sum())
        outage = alive.sum() > 0 and n_missing >= 5 and n_missing / alive.sum() >= 0.10   # same rule as simulate_ls
        day = {"ret": 0.0, "basis": 0.0, "funding": 0.0, "costs": 0.0, "liquidations": 0, "positions": len(hold),
               "order_pct_adv_max": 0.0, "capped": 0}
        for a, h in list(hold.items()):                               # P&L of open positions over day t
            ps, pp = spot_close.iloc[t].get(a), perp_close.iloc[t].get(a)
            if not (np.isfinite(ps) and np.isfinite(pp)):
                fund = h["w"] * h["n_frac"] * float(np.nan_to_num(funding.iloc[t].get(a, 0.0)))
                day["funding"] += fund                                # funding is paid even without candles
                day["ret"] += fund
                if not outage:                                        # market-wide outage: not a delisting
                    h["missing"] = h.get("missing", 0) + 1            # data gap: mark at the last prices
                if h.get("missing", 0) >= 3:
                    day["ret"] -= h["w"] * 0.10                        # treated as delisted: forced exit
                    del hold[a]
                continue
            h["missing"] = 0
            rs, rp = ps / h["ps"] - 1, pp / h["pp"] - 1
            if perp_high.iloc[t].get(a, pp) / h["entry_pp"] - 1 >= (1 / perp_leverage - maintenance):
                day["liquidations"] += 1                               # short perp liquidated on the high
                loss = h["w"] * h["n_frac"] * (liq_fee + rp)           # close both legs at the liquidation
                day["ret"] += h["w"] * h["n_frac"] * rs - loss
                del hold[a]
                continue
            basis = h["w"] * h["n_frac"] * (rs - rp)
            fund = h["w"] * h["n_frac"] * float(funding.iloc[t].get(a, 0.0))   # short receives positive funding
            day["basis"] += basis
            day["funding"] += fund
            day["ret"] += basis + fund
            h["ps"], h["pp"] = ps, pp
        if t >= t0:
            mem = members.iloc[t]
            def leg_costs(a, frac):
                notional = frac * capital
                c = costs.cost(notional, adv.iloc[t].get(a, np.nan), sigma.iloc[t].get(a, np.nan))
                sa = spot_adv.iloc[t].get(a, np.nan) if spot_adv is not None else adv.iloc[t].get(a, np.nan)
                c += costs.cost(notional, sa, sigma.iloc[t].get(a, np.nan), spot=True)
                return c / capital

            for a in list(hold):                                     # exits
                if not (f7.iloc[t].get(a, np.nan) >= 0) or not mem.get(a, False):
                    day["costs"] -= leg_costs(a, hold[a]["w"] * hold[a]["n_frac"])
                    del hold[a]
            cands = [a for a in perp_close.columns if mem.get(a, False) and a in spot_close.columns
                     and a not in hold and f7.iloc[t].get(a, -1) > 2 * rt_cost
                     and np.isfinite(spot_close.iloc[t].get(a, np.nan))]
            cands.sort(key=lambda a: -f7.iloc[t][a])
            for a in cands[:max(0, max_positions - len(hold))]:
                w = 1.0 / max_positions
                n_frac = 1.0 / (1 + 1 / perp_leverage)
                notional = w * n_frac * capital
                lim = adv.iloc[t].get(a, np.nan)
                if spot_adv is not None:                              # the 2% cap applies to both legs
                    lim = min(lim, spot_adv.iloc[t].get(a, np.nan))
                capped, was = costs.cap(notional, lim)
                if capped <= 0:
                    day["capped"] += 1
                    continue
                day["capped"] += int(was)
                day["order_pct_adv_max"] = max(day["order_pct_adv_max"], capped / lim)
                w = w * capped / notional
                hold[a] = {"w": w, "n_frac": n_frac, "ps": spot_close.iloc[t][a], "pp": perp_close.iloc[t][a],
                           "entry_pp": perp_close.iloc[t][a]}
                day["costs"] -= leg_costs(a, w * n_frac)
            day["ret"] += day["costs"]
        day["positions"] = len(hold)
        rows.append(day)
    return pd.DataFrame(rows, index=idx[1:])
