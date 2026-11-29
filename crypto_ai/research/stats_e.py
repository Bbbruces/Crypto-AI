"""Phase E statistics (research_log/fase_e_protocol.md, adjustment 2 and 3).

Conventions (identical for candidates and null runs; all on BOOKED daily returns):
* SR_day  = mean / std(ddof=1) * sqrt(365)
* SR_week = calendar-week (Mon-Sun, complete weeks only) compounded returns, mean / std * sqrt(52)
* SR_Lo   = s * eta with s = mean / std of DAILY returns (NOT annualised) and
            eta = q / sqrt(q + 2 * sum_{k=1}^{q-1} (q - k) * rho_k), q = 365, rho_k for k = 1..10, 0 beyond.
            With rho = 0, eta = sqrt(365) and SR_Lo = SR_day. If the denominator <= 0: SR_Lo = SR_day (flagged).
* Admission uses min(SR_day, SR_week, SR_Lo).
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

Q, LAGS = 365, 10


def sharpe_day(r: pd.Series) -> float:
    r = pd.Series(r).dropna()
    sd = r.std(ddof=1)
    return float(r.mean() / sd * math.sqrt(Q)) if sd > 0 else 0.0


def weekly_returns(r: pd.Series) -> pd.Series:
    r = pd.Series(r).dropna()
    idx = r.index.tz_convert(None) if r.index.tz is not None else r.index
    wk = pd.Series(r.to_numpy(), index=idx)
    g = wk.groupby(wk.index.to_period("W-SUN"))
    out = (1 + wk).groupby(wk.index.to_period("W-SUN")).prod() - 1
    full = g.size() == 7                         # complete Mon-Sun weeks only
    return out[full]


def sharpe_week(r: pd.Series) -> float:
    w = weekly_returns(r)
    sd = w.std(ddof=1)
    return float(w.mean() / sd * math.sqrt(52)) if sd > 0 and len(w) > 2 else 0.0


def autocorr(r: pd.Series, lags: int = LAGS) -> np.ndarray:
    x = pd.Series(r).dropna().to_numpy(dtype=float)
    x = x - x.mean()
    den = float(np.dot(x, x))
    return np.array([float(np.dot(x[k:], x[:-k]) / den) if den > 0 else 0.0 for k in range(1, lags + 1)])


def lo_eta(rho: np.ndarray, q: int = Q) -> tuple[float, bool]:
    s = sum((q - k) * rho[k - 1] for k in range(1, min(len(rho), q - 1) + 1))
    den = q + 2 * s
    if den <= 0:
        return math.sqrt(q), True
    return q / math.sqrt(den), False


def sharpe_lo(r: pd.Series) -> tuple[float, bool]:
    x = pd.Series(r).dropna()
    sd = x.std(ddof=1)
    if sd <= 0:
        return 0.0, False
    eta, flagged = lo_eta(autocorr(x))
    return float(x.mean() / sd * eta), flagged


def sharpe_set(r: pd.Series) -> dict:
    lo, flag = sharpe_lo(r)
    d, w = sharpe_day(r), sharpe_week(r)
    return {"sharpe_day": d, "sharpe_week": w, "sharpe_lo": lo, "lo_flagged": flag, "sharpe_min": min(d, w, lo)}


def holm(pvals: dict[str, float], alpha: float = 0.05) -> dict[str, dict]:
    """Holm-Bonferroni step-down: adjusted p and reject flag per hypothesis."""
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    m = len(items)
    out, running, stop = {}, 0.0, False
    for i, (k, p) in enumerate(items):
        adj = min(1.0, max(running, (m - i) * p))
        running = adj
        reject = (not stop) and p <= alpha / (m - i)
        stop = stop or not reject
        out[k] = {"p": p, "p_holm": adj, "reject": reject}
    return out


def newey_west_t(x: pd.Series, lags: int = LAGS) -> float:
    """t-statistic of the mean with a Newey-West (Bartlett) HAC variance."""
    v = pd.Series(x).dropna().to_numpy(dtype=float)
    n = len(v)
    if n < 3:
        return 0.0
    e = v - v.mean()
    s = float(np.dot(e, e)) / n
    for k in range(1, lags + 1):
        s += 2 * (1 - k / (lags + 1)) * float(np.dot(e[k:], e[:-k])) / n
    return float(v.mean() / math.sqrt(s / n)) if s > 0 else 0.0


def block_bootstrap_ci(r: pd.Series, stat, block: int = 21, reps: int = 2000, seed: int = 20261129,
                       level: float = 0.90) -> tuple[float, float]:
    """Moving-block bootstrap CI of stat(series) (reporting only)."""
    x = pd.Series(r).dropna()
    n = len(x)
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(reps):
        starts = rng.integers(0, max(1, n - block), size=n // block + 1)
        idx = np.concatenate([np.arange(s, s + block) for s in starts])[:n]
        vals.append(stat(pd.Series(x.to_numpy()[idx], index=x.index)))
    a = (1 - level) / 2
    return float(np.quantile(vals, a)), float(np.quantile(vals, 1 - a))


def spread_blocks(r: pd.Series, blocks: list[pd.DatetimeIndex]) -> pd.Series:
    """Sensitivity only: each stale block's compounded return spread geometrically over its days."""
    x = r.copy()
    for b in blocks:
        b = b[b.isin(x.index)]
        if len(b):
            x.loc[b] = float(np.prod(1 + r.loc[b]) ** (1 / len(b)) - 1)
    return x


def period_returns(r: pd.Series, periods: dict[str, tuple]) -> dict[str, float]:
    out = {}
    for k, (a, b) in periods.items():
        x = r[(r.index >= pd.Timestamp(a, tz="UTC")) & (r.index < pd.Timestamp(b, tz="UTC"))]
        out[k] = float(np.prod(1 + x) - 1) if len(x) else float("nan")
    return out


# ---- overlay with frozen factors (adjustment 1) -------------------------------------------------------
def overlay_factors(sys_dev: pd.Series, sleeve_dev: pd.Series, budget: float = 0.25) -> dict:
    """k: sleeve vol = budget x benchmark vol; c: combination vol = benchmark vol. Development only."""
    s70 = float(sys_dev.std(ddof=1) * math.sqrt(Q))
    ss = float(sleeve_dev.std(ddof=1) * math.sqrt(Q))
    k = budget * s70 / ss if ss > 0 else 0.0
    combo = sys_dev + k * sleeve_dev.reindex(sys_dev.index).fillna(0.0)
    sc = float(combo.std(ddof=1) * math.sqrt(Q))
    return {"budget": budget, "k": k, "c": s70 / sc if sc > 0 else 1.0, "sigma_70_dev": s70, "sigma_sleeve_dev": ss}


def apply_overlay(sys_r: pd.Series, sleeve_r: pd.Series, factors: dict) -> pd.Series:
    """The SAME frozen k and c on any period (no re-estimation)."""
    return factors["c"] * (sys_r + factors["k"] * sleeve_r.reindex(sys_r.index).fillna(0.0))


# ---- null helpers (adjustment 3) ---------------------------------------------------------------------
def permute_scores(score: pd.DataFrame, members: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Shuffle scores among the members of each day (non-members untouched)."""
    S = score.to_numpy(dtype=float).copy()
    M = members.reindex_like(score).fillna(False).to_numpy(dtype=bool)
    for t in range(len(S)):
        idx = np.where(M[t] & np.isfinite(S[t]))[0]
        if len(idx) > 1:
            S[t, idx] = S[t, rng.permutation(idx)]
    return pd.DataFrame(S, index=score.index, columns=score.columns)


def seed_for(trial_no: int, run: int) -> int:
    return 100_000 * trial_no + run
