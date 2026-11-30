"""Final review of forward-protocol amendment 1: statistics, written independently of
research_log/forward_audit/* (own generators, own HAC, own boundary method, new seeds).
Reads forward_eval only to compare. Writes review_stats_results.json. No market data, no network.

Boundary method: direct 2-D Monte Carlo (2e7 draws, antithetic) + closed-form P(Z1>=c1) and a 1-D
integration on the Z2 axis (the audits integrated over Z1)."""

from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from crypto_ai.research import forward_eval as FE  # noqa: E402

SEED = 777_000_001
OUT = Path(__file__).parent / "review_stats_results.json"
SD = 0.02


def ncdf(x):
    return 0.5 * (1 + np.vectorize(math.erf)(np.asarray(x) / math.sqrt(2)))


def ninv(p):
    lo, hi = -10.0, 10.0
    for _ in range(100):
        m = 0.5 * (lo + hi)
        lo, hi = (m, hi) if 0.5 * (1 + math.erf(m / math.sqrt(2))) < p else (lo, m)
    return 0.5 * (lo + hi)


def p_cross2_given_not1(c1, c2, rho, n=200_001):
    """P(Z1 < c1, Z2 >= c2) by integrating over Z2 (trapezoid on [c2, c2+12])."""
    z2 = np.linspace(c2, c2 + 12, n)
    dens = np.exp(-z2 ** 2 / 2) / math.sqrt(2 * math.pi)
    cond = ncdf((c1 - rho * z2) / math.sqrt(1 - rho * rho))
    f = dens * cond
    return float(np.trapezoid(f, z2))


def boundaries_independent(alpha=0.035, t1=0.5):
    a1 = 2 - 2 * (0.5 * (1 + math.erf(ninv(1 - alpha / 2) / math.sqrt(t1) / math.sqrt(2))))
    c1 = ninv(1 - a1)
    rho = math.sqrt(t1)
    lo, hi = 0.0, 5.0
    for _ in range(70):
        m = 0.5 * (lo + hi)
        lo, hi = (m, hi) if p_cross2_given_not1(c1, m, rho) > alpha - a1 else (lo, m)
    return a1, c1, 0.5 * (lo + hi)


# ---- own HAC (Bartlett) with selectable bandwidth --------------------------------------------------------
def hac(X, rule="nw_auto"):
    n, T = X.shape
    m = X.mean(axis=1)
    e = X - m[:, None]
    g0 = np.einsum("ij,ij->i", e, e) / T
    if rule == "nw_auto":
        L = np.full(n, int(math.floor(4 * (T / 100) ** (2 / 9))))
    elif rule == "andrews_ar1":                       # Andrews (1991) AR(1) plug-in for Bartlett, per path
        r1 = np.einsum("ij,ij->i", e[:, 1:], e[:, :-1]) / T / g0
        r1 = np.clip(r1, -0.97, 0.97)
        a1 = 4 * r1 ** 2 / ((1 - r1) ** 2 * (1 + r1) ** 2)
        L = np.minimum(np.floor(1.1447 * (a1 * T) ** (1 / 3)).astype(int), T // 4)
    else:
        raise KeyError(rule)
    s = g0.copy()
    for k in range(1, int(L.max()) + 1):
        gk = np.einsum("ij,ij->i", e[:, k:], e[:, :-k]) / T
        s += np.where(k <= L, 2 * (1 - k / (L + 1)) * gk, 0.0)
    return m / np.sqrt(np.maximum(s, 1e-300) / T), e


def acf1(X):
    e = X - X.mean(axis=1, keepdims=True)
    return np.einsum("ij,ij->i", e[:, 1:], e[:, :-1]) / np.einsum("ij,ij->i", e, e)


def weekly(X):
    W = X.shape[1] // 7
    return X[:, :W * 7].reshape(X.shape[0], W, 7).sum(axis=2)


# ---- own generators ----------------------------------------------------------------------------------------
def ar1(n, T, phi, rng, sr=0.0):
    u = rng.standard_normal((n, T + 200))
    x = np.empty_like(u)
    x[:, 0] = u[:, 0]
    for t in range(1, T + 200):
        x[:, t] = phi * x[:, t - 1] + u[:, t]
    x = x[:, 200:] * math.sqrt(1 - phi * phi)
    return SD * x + sr / math.sqrt(365) * SD


def trend_strategy(n, T, rng, sr_market=0.0, lookback=20):
    """Long-only trend follower under H0: market m ~ GARCH(1,1)-t(4) with mean drift; exposure e_t = 1 if the
    past `lookback`-day market return > 0 else 0 (decided before day t). Strategy return r_t = e_t * m_t.
    With zero market drift, E[r_t] = 0 (martingale difference) -> H0 true. Zero returns on ~half the days,
    volatility clustering, regime persistence (as the frozen candidate's low average exposure)."""
    TT = T + 300
    z = rng.standard_t(4, (n, TT)) / math.sqrt(2.0)
    h = np.ones(n)
    m = np.empty((n, TT))
    for t in range(TT):
        m[:, t] = np.sqrt(h) * z[:, t]
        h = 0.05 + 0.10 * m[:, t] ** 2 + 0.85 * h
    m = SD * m / math.sqrt(1.0) + sr_market / math.sqrt(365) * SD
    c = np.cumsum(m, axis=1)
    past = np.empty_like(m)
    past[:, :lookback + 1] = 0.0
    past[:, lookback + 1:] = c[:, lookback:-1] - c[:, :-lookback - 1]
    e = (past > 0).astype(float)
    return (e * m)[:, 300:]


def gs(z1, z2, c1, c2):
    return (z1 >= c1) | ((z1 < c1) & (z2 >= c2))


def wilson(k, n, z=1.959964):
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [c - h, c + h]


def main():
    t0 = time.time()
    res = {"seed": SEED}
    a1, c1, c2 = boundaries_independent()
    fb = FE.boundaries()
    rng = np.random.default_rng(SEED)
    hits = n = 0
    for _ in range(10):                              # 2e7 draws incl. antithetic
        z1 = rng.standard_normal(1_000_000)
        w = rng.standard_normal(1_000_000)
        for s in (1, -1):
            a, b = s * z1, math.sqrt(0.5) * s * z1 + math.sqrt(0.5) * s * w
            hits += int(gs(a, b, fb["c1"], fb["c2"]).sum())
            n += len(a)
    res["boundaries"] = {"independent": {"alpha1": a1, "c1": c1, "c2": c2}, "forward_eval": {k: fb[k] for k in ("alpha1", "c1", "c2")},
                         "mc_total_alpha": hits / n, "mc_ci95": wilson(hits, n), "mc_draws": n}
    OUT.write_text(json.dumps(res, indent=1))
    print("boundaries", time.time() - t0, flush=True)

    c1, c2 = fb["c1"], fb["c2"]
    # --- size, ACF > 0.3 and candidate pre-specified handling rules ---------------------------------------
    size = {}
    N = 30_000
    scen = {"ar_0.30": lambda r: ar1(N, 730, 0.30, r), "ar_0.40": lambda r: ar1(N, 730, 0.40, r),
            "ar_0.50": lambda r: ar1(N, 730, 0.50, r), "trend_strategy_H0": lambda r: trend_strategy(N, 730, r)}
    for i, (name, gen) in enumerate(scen.items()):
        X = gen(np.random.default_rng(SEED + 10 + i))
        z1, _ = hac(X[:, :365])
        z2, _ = hac(X)
        za1, _ = hac(X[:, :365], "andrews_ar1")
        za2, _ = hac(X, "andrews_ar1")
        W1, W2 = weekly(X[:, :365]), weekly(X)
        zw1, _ = hac(W1)
        zw2, _ = hac(W2)
        a_look1, a_all = acf1(X[:, :365]), acf1(X)
        reg = gs(z1, z2, c1, c2)
        # rule R: if the sample ACF(1) of the daily returns available at a look exceeds 0.30, that look uses the
        # weekly-aggregated HAC z (same boundaries); otherwise the registered daily z.
        zr1 = np.where(a_look1 > 0.30, zw1, z1)
        zr2 = np.where(a_all > 0.30, zw2, z2)
        size[name] = {"registered": float(reg.mean()), "registered_ci95": wilson(int(reg.sum()), N),
                      "andrews_ar1_always": float(gs(za1, za2, c1, c2).mean()),
                      "weekly_always": float(gs(zw1, zw2, c1, c2).mean()),
                      "rule_acf_switch_to_weekly": float(gs(zr1, zr2, c1, c2).mean()),
                      "share_paths_acf_gt_030_at_final": float((a_all > 0.30).mean()),
                      "mean_acf1": float(a_all.mean()), "corr_z1_z2": float(np.corrcoef(z1, z2)[0, 1])}
        OUT.write_text(json.dumps({**res, "size": size}, indent=1))
        print(name, size[name], flush=True)
    res["size"] = size

    # --- power under the realistic trend strategy and the cost of the weekly rule ---------------------------
    pw = {}
    for j, sr in enumerate((1.0, 2.0, 3.0)):
        X = trend_strategy(8000, 730, np.random.default_rng(SEED + 100 + j), sr_market=sr)
        sr_strat = float(X.mean() / X.std() * math.sqrt(365))
        z1, _ = hac(X[:, :365])
        z2, _ = hac(X)
        zw1, _ = hac(weekly(X[:, :365]))
        zw2, _ = hac(weekly(X))
        pw[f"market_SR{sr}"] = {"realised_strategy_SR": sr_strat, "registered": float(gs(z1, z2, c1, c2).mean()),
                                "weekly_always": float(gs(zw1, zw2, c1, c2).mean())}
    for j, sr in enumerate((1.0, 2.0)):
        X = ar1(8000, 730, 0.4, np.random.default_rng(SEED + 200 + j), sr=sr)
        z1, _ = hac(X[:, :365]); z2, _ = hac(X)
        zw1, _ = hac(weekly(X[:, :365])); zw2, _ = hac(weekly(X))
        a = acf1(X)
        zr2 = np.where(a > 0.3, zw2, z2); zr1 = np.where(acf1(X[:, :365]) > 0.3, zw1, z1)
        pw[f"ar0.4_SR{sr}"] = {"registered": float(gs(z1, z2, c1, c2).mean()), "rule": float(gs(zr1, zr2, c1, c2).mean())}
    res["power"] = pw
    OUT.write_text(json.dumps(res, indent=1))
    print("power done", flush=True)

    # --- conditional power, futility and harm: formula check + interpretation -------------------------------
    t = 182 / 730
    cps = {}
    for z in (-1.0, 0.0, 1.0):
        theta = 1.0 * math.sqrt(2)
        cps[str(z)] = {"formula": 1 - 0.5 * (1 + math.erf(((c2 - z * math.sqrt(t) - theta * (1 - t)) / math.sqrt(1 - t)) / math.sqrt(2))),
                       "forward_eval": FE.conditional_power(z, t)}
    # Monte Carlo CP: simulate the remainder of the B-process given B(t) under drift theta, iid
    rng = np.random.default_rng(SEED + 300)
    for z in (-1.0, 0.0, 1.0):
        b_t = z * math.sqrt(t)
        b1 = b_t + 1.0 * math.sqrt(2) * (1 - t) + math.sqrt(1 - t) * rng.standard_normal(2_000_000)
        cps[str(z)]["mc_final_only"] = float((b1 >= c2).mean())
    res["conditional_power"] = cps
    # futility under the realistic trend strategy at market SR 2 (and its realised strategy SR)
    X = trend_strategy(8000, 182, np.random.default_rng(SEED + 400), sr_market=2.0)
    zi, _ = hac(X)
    cp = np.array([FE.conditional_power(float(v), t) for v in zi[:3000]])
    res["futility_trend_SR2"] = {"false_futility": float((cp < 0.10).mean()), "false_harm": float((zi <= FE.HARM_Z).mean())}
    res["seconds"] = time.time() - t0
    OUT.write_text(json.dumps(res, indent=1))
    print("done", res["seconds"], flush=True)


if __name__ == "__main__":
    main()
