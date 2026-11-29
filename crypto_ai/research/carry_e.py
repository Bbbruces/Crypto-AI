"""Phase E, hypothesis H-B: cash-and-carry with margin management and a more realistic liquidation
model (research_log/fase_e_protocol.md). T7's ``phase_d_sources.carry_v2`` is untouched.

Per position (fractions of capital): spot leg value S (long), short perp of entry notional N0 at
entry price pe, margin M (= N0 / leverage at entry, + funding received - costs paid).
Short margin equity at price P:  E = M + N0 (1 - P/pe).
Liquidation price (``liq_formula``), within THIS isolated-margin model (not a claim about the full
Binance liquidation engine):
  "exact":     P_liq = pe (1 + M/N0) / (1 + mm)   PRIMARY (amendment 1): margin equity = mm x notional
  "protocol":  P_liq = pe (1 + M/N0 - mm)         first-order approximation, kept for reproduction only
M = initial margin + funding received - costs charged to the margin leg (+ spot proceeds moved in by
the buffer rule); N0 = short notional at the (re-based) entry price pe.
Trigger: the day's HIGH >= P_liq. On liquidation: the short is closed at P_liq (1 + slip); the margin
equity left after maintenance is returned minus liq_fee x notional; the spot leg stays UNHEDGED for
one day and is sold at the next close (spot costs).
Buffer (E5): at the close, if (P_liq - P) / P < buffer_low x sigma_day, both legs are cut by the
fraction phi that restores a distance of buffer_high x sigma_day (spot proceeds become margin).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .costs import CostModel


@dataclass(frozen=True)
class CarryConfig:
    leverage: float = 1.0
    mm: float = 0.025
    liq_fee: float = 0.01
    liq_slip: float = 0.005
    buffer: tuple[float, float] | None = None      # (low, high) in daily sigmas; E5: (3, 6)
    liq_formula: str = "exact"                 # amendment 1; "protocol" only for reproduction
    max_positions: int = 10
    capital: float = 100_000.0
    cost_mult: float = 1.0
    delist_after_days: int = 3
    missing_funding: str = "zero"              # "zero" = legacy (phase E); "raise" = phase F: NaN on a held day is an error


def scaled_costs(c: CostModel, m: float) -> CostModel:
    return CostModel(fee_bps=c.fee_bps * m, spot_fee_bps=c.spot_fee_bps * m, half_spread_bps=c.half_spread_bps * m,
                     impact_k=c.impact_k * m, adv_cap=c.adv_cap)


def liq_price(pe: float, M: float, N0: float, mm: float, formula: str = "exact") -> float:
    if formula == "protocol":
        return pe * (1 + M / N0 - mm)
    if formula == "exact":
        return pe * (1 + M / N0) / (1 + mm)
    raise KeyError(formula)


def buffer_cut(S: float, Me: float, N: float, mm: float, dist_target: float, formula: str = "exact") -> float:
    """Fraction phi of both legs to close so that the liquidation distance becomes dist_target.
    After the cut: margin M' = Me + phi S, notional N' = (1 - phi) N, re-based at the current price."""
    R = (1 + dist_target) * (1 + mm) - 1 if formula == "exact" else dist_target + mm
    den = S + R * N
    phi = (R * N - Me) / den if den > 0 else 1.0
    return float(min(1.0, max(0.0, phi)))


def carry_e(perp: pd.DataFrame, high: pd.DataFrame, spot: pd.DataFrame, funding: pd.DataFrame, members: pd.DataFrame,
            adv: pd.DataFrame, spot_adv: pd.DataFrame, sigma: pd.DataFrame, start, cfg: CarryConfig = CarryConfig(),
            costs: CostModel = CostModel(), schedule: list[tuple[str, int, int]] | None = None,
            trace: list | None = None) -> tuple[pd.DataFrame, list]:
    """Daily simulation. With `schedule` [(asset, entry_t, exit_t)] the entry/exit RULE is replaced by
    those episodes (timing null); liquidation, buffer, costs and funding stay the same.
    Returns (daily frame, list of episodes actually traded)."""
    c = scaled_costs(costs, cfg.cost_mult)
    idx = perp.index
    cols = list(perp.columns)
    P, H, SP = perp.to_numpy(float), high.reindex_like(perp).to_numpy(float), spot.reindex_like(perp).to_numpy(float)
    F_raw = funding.reindex_like(perp).to_numpy(float)
    F = np.nan_to_num(F_raw, nan=0.0)
    if cfg.missing_funding not in ("zero", "raise"):
        raise ValueError(cfg.missing_funding)

    def _check_funding(t, j):
        if cfg.missing_funding == "raise" and not np.isfinite(F_raw[t, j]):
            raise ValueError(f"missing funding for held {cols[j]} on {idx[t]} (missing_funding='raise')")
    MEM = members.reindex_like(perp).fillna(False).to_numpy(bool)
    ADV, SADV = adv.reindex_like(perp).to_numpy(float), spot_adv.reindex_like(perp).to_numpy(float)
    SIG = sigma.reindex_like(perp).to_numpy(float)
    f7 = funding.reindex_like(perp).rolling(7, min_periods=7).sum().to_numpy(float)
    rt_cost = 2 * (c.fee_bps + c.spot_fee_bps + 2 * c.half_spread_bps) / 1e4
    priced = np.isfinite(P)
    alive_prev = pd.DataFrame(priced).rolling(5, min_periods=1).max().shift(1).fillna(0).to_numpy(bool)
    t0 = int(idx.searchsorted(pd.Timestamp(start)))
    sched_in: dict[int, list] = {}
    if schedule is not None:
        for a, ti, te in schedule:
            sched_in.setdefault(ti, []).append((a, te))
    cash, pos, pending_spot, episodes, rows = 1.0, {}, [], [], []

    def cost(notional_frac, adv_v, sig_v, spot_leg=False):
        return c.cost(notional_frac * cfg.capital, adv_v, sig_v, spot=spot_leg) / cfg.capital

    for t in range(len(idx)):
        rec = {"funding": 0.0, "basis": 0.0, "costs": 0.0, "liquidations": 0, "topups": 0, "capped": 0, "orders": 0,
               "min_dist_sigma": np.nan, "stale": False, "turnover": 0.0,   # turnover: diagnostic only
               "liquidation": 0.0, "unhedged": 0.0, "delist": 0.0}   # P&L parts (start-capital units)
        equity_prev = cash + sum(p["S"] + p["Me"] for p in pos.values()) + sum(v for _, v in pending_spot)
        n_missing = int((alive_prev[t] & ~priced[t]).sum()) if t > 0 else 0
        outage = n_missing >= 5 and alive_prev[t].sum() > 0 and n_missing / alive_prev[t].sum() >= 0.10
        # unhedged spot legs from yesterday's liquidations: mark one more day, then sell
        for j, v in pending_spot:
            v_old = v
            if np.isfinite(SP[t, j]) and np.isfinite(SP[t - 1, j]):
                v *= SP[t, j] / SP[t - 1, j]
            rec["unhedged"] += v - v_old
            cash += v - cost(v, SADV[t, j], SIG[t, j], True)
            rec["costs"] -= cost(v, SADV[t, j], SIG[t, j], True)
        pending_spot = []
        for j in list(pos):
            p = pos[j]
            if not (np.isfinite(P[t, j]) and np.isfinite(SP[t, j])):
                rec["stale"] = True
                _check_funding(t, j)
                fund = p["N0"] * (p["last_pp"] / p["pe"]) * F[t, j]      # funding is paid without candles too
                p["M"] += fund
                p["Me"] += fund
                rec["funding"] += fund
                if not outage:
                    p["missing"] += 1
                if p["missing"] >= cfg.delist_after_days:                 # delisted: forced exit, 10% haircut
                    cash += (p["S"] + p["Me"]) * 0.9
                    rec["delist"] -= (p["S"] + p["Me"]) * 0.1
                    episodes[p["ep"]]["exit"], episodes[p["ep"]]["reason"] = t, "delisted"
                    del pos[j]
                continue
            p["missing"] = 0
            s_old = p["S"]
            p["S"] *= SP[t, j] / p["last_ps"]
            _check_funding(t, j)
            fund = p["N0"] * (P[t, j] / p["pe"]) * F[t, j]               # short receives positive funding
            p["M"] += fund
            rec["funding"] += fund
            pliq = liq_price(p["pe"], p["M"], p["N0"], cfg.mm, cfg.liq_formula)
            if trace is not None:
                trace.append({"t": t, "asset": cols[j], "M": p["M"], "N0": p["N0"], "pe": p["pe"], "p_liq": pliq,
                              "funding_today": fund})
            if np.isfinite(H[t, j]) and H[t, j] >= pliq:                  # liquidated on the high
                x = pliq * (1 + cfg.liq_slip) / p["pe"]
                notional = p["N0"] * x
                left = max(0.0, p["M"] + p["N0"] * (1 - x) - cfg.liq_fee * notional)
                cash += left
                rec["liquidation"] += left - (p["Me"] + fund)            # perp leg to liquidation, fee, slippage
                rec["liquidations"] += 1
                rec["basis"] += (p["S"] - s_old)
                pending_spot.append((j, p["S"]))                          # spot stays unhedged one day
                episodes[p["ep"]]["exit"], episodes[p["ep"]]["reason"] = t, "liquidated"
                del pos[j]
                continue
            p["Me"] = p["M"] + p["N0"] * (1 - P[t, j] / p["pe"])
            rec["basis"] += (p["S"] - s_old) + (p["N0"] * (p["last_pp"] - P[t, j]) / p["pe"])
            p["last_ps"], p["last_pp"] = SP[t, j], P[t, j]
            sig = SIG[t, j] if np.isfinite(SIG[t, j]) and SIG[t, j] > 0 else np.nan
            dist = (pliq - P[t, j]) / P[t, j]
            if np.isfinite(sig):
                d_sig = dist / sig
                rec["min_dist_sigma"] = d_sig if not np.isfinite(rec["min_dist_sigma"]) else min(rec["min_dist_sigma"], d_sig)
                if cfg.buffer is not None and dist < cfg.buffer[0] * sig:   # E5: cut both legs
                    N = p["N0"] * P[t, j] / p["pe"]
                    phi = buffer_cut(p["S"], p["Me"], N, cfg.mm, cfg.buffer[1] * sig, cfg.liq_formula)
                    if phi > 0:
                        cc = cost(phi * p["S"], SADV[t, j], sig, True) + cost(phi * N, ADV[t, j], sig)
                        rec["costs"] -= cc
                        rec["topups"] += 1
                        rec["turnover"] += phi * (p["S"] + N)
                        p["Me"] = p["Me"] + phi * p["S"] - cc
                        p["S"] *= 1 - phi
                        p["N0"], p["pe"], p["M"] = (1 - phi) * N, P[t, j], p["Me"]
        if t >= t0:
            # exits (rule or schedule)
            for j in list(pos):
                p = pos[j]
                rule_exit = (schedule is None and (not (f7[t, j] >= 0) or not MEM[t, j])) or (schedule is not None and t >= p["sched_exit"])
                if rule_exit and np.isfinite(P[t, j]):
                    N = p["N0"] * P[t, j] / p["pe"]
                    cc = cost(p["S"], SADV[t, j], SIG[t, j], True) + cost(N, ADV[t, j], SIG[t, j])
                    rec["orders"] += 2
                    rec["capped"] += int(p["S"] * cfg.capital > c.adv_cap * SADV[t, j]) + int(N * cfg.capital > c.adv_cap * ADV[t, j])
                    cash += p["S"] + p["Me"] - cc
                    rec["costs"] -= cc
                    rec["turnover"] += p["S"] + N
                    episodes[p["ep"]]["exit"], episodes[p["ep"]]["reason"] = t, "rule"
                    del pos[j]
            # entries
            if schedule is None:
                cands = [j for j in range(len(cols)) if MEM[t, j] and j not in pos and np.isfinite(SP[t, j])
                         and np.isfinite(P[t, j]) and f7[t, j] > 2 * rt_cost]
                cands.sort(key=lambda j: -f7[t, j])
                todo = [(j, None) for j in cands[:max(0, cfg.max_positions - len(pos))]]
            else:
                todo = [(cols.index(a), te) for a, te in sched_in.get(t, []) if a in cols]
                todo = [(j, te) for j, te in todo if j not in pos and np.isfinite(SP[t, j]) and np.isfinite(P[t, j])][
                    :max(0, cfg.max_positions - len(pos))]
            eq_now = cash + sum(p["S"] + p["Me"] for p in pos.values())
            for j, te in todo:
                slot = eq_now / cfg.max_positions
                n = slot / (1 + 1 / cfg.leverage)
                lim = min(ADV[t, j], SADV[t, j]) if np.isfinite(SADV[t, j]) else ADV[t, j]
                capped, was = c.cap(n * cfg.capital, lim)
                rec["orders"] += 2
                if capped <= 0:
                    rec["capped"] += 2
                    continue
                rec["capped"] += 2 * int(was)
                n = capped / cfg.capital
                cc = cost(n, SADV[t, j], SIG[t, j], True) + cost(n, ADV[t, j], SIG[t, j])
                m = n / cfg.leverage
                cash -= n + m
                rec["costs"] -= cc
                rec["turnover"] += 2 * n
                pos[j] = {"S": n - cc / 2, "N0": n, "pe": P[t, j], "M": m - cc / 2, "Me": m - cc / 2, "last_ps": SP[t, j],
                          "last_pp": P[t, j], "missing": 0, "ep": len(episodes), "sched_exit": te if te is not None else 10**9}
                episodes.append({"asset": cols[j], "entry": t, "exit": None, "reason": None})
        equity = cash + sum(p["S"] + p["Me"] for p in pos.values()) + sum(v for _, v in pending_spot)
        rec["ret"] = equity / equity_prev - 1 if equity_prev > 0 else 0.0
        rec["positions"] = len(pos)
        rec["pnl"] = equity - equity_prev          # = funding + basis + costs + liquidation + unhedged + delist
        long_ = sum(p["S"] for p in pos.values()) + sum(v for _, v in pending_spot)
        short_ = sum(p["N0"] * (p["last_pp"] / p["pe"]) for p in pos.values())
        rec["gross_exposure"] = (long_ + short_) / equity if equity > 0 else 0.0     # diagnostic only
        rec["net_exposure"] = (long_ - short_) / equity if equity > 0 else 0.0
        rec["turnover"] = rec["turnover"] / equity_prev if equity_prev > 0 else 0.0
        rows.append(rec)
    for e in episodes:
        if e["exit"] is None:
            e["exit"], e["reason"] = len(idx) - 1, "end"
    return pd.DataFrame(rows, index=idx), episodes


def timing_schedule(episodes: list[dict], members: pd.DataFrame, spot: pd.DataFrame, t0: int, t1: int,
                    rng: np.random.Generator) -> list[tuple[str, int, int]]:
    """Timing null: the same number of episodes with the same durations, at random start days and on
    random members that have a spot pair at that day."""
    M = members.to_numpy(bool) & spot.reindex_like(members).notna().to_numpy()
    cols = list(members.columns)
    out = []
    for e in episodes:
        dur = max(1, e["exit"] - e["entry"])
        hi = t1 - dur
        if hi <= t0:
            continue
        for _ in range(100):
            s = int(rng.integers(t0, hi))
            ok = np.where(M[s])[0]
            if len(ok):
                out.append((cols[int(rng.choice(ok))], s, s + dur))
                break
    return out
