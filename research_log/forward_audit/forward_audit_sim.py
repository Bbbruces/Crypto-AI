"""Independent audit of research_log/forward_protocol_ensemble_div10.md (audit code only; it imports
forward_eval read-only to compare, and re-derives every number independently).

Run:  python3 research_log/forward_audit/forward_audit_sim.py   -> research_log/forward_audit/audit_results.json
All randomness: numpy.random.default_rng(SEED + offset), fixed below. No market data, no network.

Data-generating processes (daily net returns, unconditional sd 2%/day, annualised Sharpe SR -> daily
mean = SR / sqrt(365) * sd):
  iid      : Normal
  ar1_01   : AR(1), phi = 0.10 (Normal innovations)
  ar1_03   : AR(1), phi = 0.30
  garch    : GARCH(1,1), alpha = 0.10, beta = 0.85, Normal innovations (volatility clustering)
  t3       : iid Student-t, 3 df, scaled to unit variance (fat tails)
  combo    : AR(1) 0.10 + GARCH(1,1) + Student-t(4) innovations
Sharpe is always mean / unconditional sd of the RETURN (not of the innovation).
"""

from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from crypto_ai.research import forward_eval as FE  # noqa: E402  (read-only comparison)

SEED = 20261130
SD = 0.02
N_SIZE = 40_000          # H0 paths per DGP for size
N_POWER = 8_000          # paths per (DGP, SR) for power
DGPS = ("iid", "ar1_01", "ar1_03", "garch", "t3", "combo")
LAG_RULES = ("nw_auto", "lag0", "lag10", "lag20")


# ---------------------------------------------------------------------------------------------------------
# 1. independent analytic recomputation (Gauss-Legendre quadrature, NOT the Simpson routine in forward_eval)
# ---------------------------------------------------------------------------------------------------------
def Phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def Phi_inv(p):
    # Acklam's rational approximation refined by 3 Newton steps (independent of forward_eval's bisection)
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02, 1.383577518672690e+02,
         -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02, 6.680131188771972e+01,
         -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00, -2.549732539343734e+00,
         4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00, 3.754408661907416e+00]
    pl = 0.02425
    if p < pl:
        q = math.sqrt(-2 * math.log(p))
        x = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    elif p <= 1 - pl:
        q = p - 0.5
        r = q * q
        x = (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)
    else:
        q = math.sqrt(-2 * math.log(1 - p))
        x = -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    for _ in range(3):
        x -= (Phi(x) - p) / (math.exp(-x * x / 2) / math.sqrt(2 * math.pi))
    return x


_GL_X, _GL_W = np.polynomial.legendre.leggauss(400)


def biv_cont_cross(c1, c2, rho, m1=0.0, m2=0.0):
    """P(Z1 < c1, Z2 >= c2), Gauss-Legendre (400 nodes) on [m1-10, c1]."""
    lo, hi = m1 - 10.0, c1
    x = 0.5 * (hi - lo) * _GL_X + 0.5 * (hi + lo)
    w = 0.5 * (hi - lo) * _GL_W
    s = math.sqrt(1 - rho * rho)
    dens = np.exp(-0.5 * (x - m1) ** 2) / math.sqrt(2 * math.pi)
    tail = np.array([1 - Phi((c2 - m2 - rho * (xi - m1)) / s) for xi in x])
    return float(np.sum(w * dens * tail))


def analytic():
    alpha = 0.05
    t1 = 0.5
    a1 = 2 - 2 * Phi(Phi_inv(1 - alpha / 2) / math.sqrt(t1))
    c1 = Phi_inv(1 - a1)
    rho = math.sqrt(t1)
    lo, hi = 0.0, 5.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if biv_cont_cross(c1, mid, rho) > alpha - a1:
            lo = mid
        else:
            hi = mid
    c2 = 0.5 * (lo + hi)
    total = a1 + biv_cont_cross(c1, c2, rho)
    # scenario: look 1 held and NOT significant -> final at c2 (alpha remains <= 0.05 by construction)
    # scenario: look 1 not held -> c2' = z_{0.95}
    c2_nolook = Phi_inv(0.95)
    # sensitivity of the realised type-I error to a mis-specified correlation (e.g. information fraction
    # by variance differs from 0.5 under volatility clustering / data gaps)
    sens = {f"{r:.2f}": a1 + biv_cont_cross(c1, c2, r) for r in (0.55, 0.60, 0.65, 0.7071, 0.75, 0.80, 0.85)}
    # unequal timing: look 1 at T1, final at T2 (gaps) -> rho = sqrt(T1/T2), boundaries as registered
    gaps = {f"T2={T2}": a1 + biv_cont_cross(c1, c2, math.sqrt(365 / T2)) for T2 in (690, 700, 710, 730)}
    # power (iid, asymptotic): E[Z(n)] = SR sqrt(n/365)
    pw = {}
    for sr in (1.0, 1.5, 2.0):
        d1, d2 = sr * 1.0, sr * math.sqrt(2)
        p1 = 1 - Phi(c1 - d1)
        pw[str(sr)] = {"p_12m": p1, "p_by_24m": p1 + biv_cont_cross(c1, c2, rho, d1, d2),
                       "days_80_single_look": ((Phi_inv(0.95) + Phi_inv(0.80)) / sr) ** 2 * 365}
    # conditional power at 6 months (B-value), compared with forward_eval
    t = 182 / 730
    theta = 1.0 * math.sqrt(2)
    cp = {str(z): 1 - Phi((c2 - z * math.sqrt(t) - theta * (1 - t)) / math.sqrt(1 - t)) for z in (-1.5, -1.0, 0.0, 1.0)}
    return {"alpha1": a1, "c1": c1, "c2": c2, "rho": rho, "alpha_total": total, "c2_if_look1_not_held": c2_nolook,
            "alpha_vs_rho": sens, "alpha_vs_final_T": gaps, "power_iid_asymptotic": pw, "conditional_power": cp,
            "forward_eval": {"c1": FE.boundaries()["c1"], "c2": FE.boundaries()["c2"],
                             "cp": {str(z): FE.conditional_power(z, t) for z in (-1.5, -1.0, 0.0, 1.0)}}}


# ---------------------------------------------------------------------------------------------------------
# 2. simulation of the full procedure
# ---------------------------------------------------------------------------------------------------------
def simulate(dgp: str, n: int, T: int, sr: float, rng: np.random.Generator) -> np.ndarray:
    mu = sr / math.sqrt(365) * SD
    if dgp == "iid":
        return mu + SD * rng.standard_normal((n, T))
    if dgp == "t3":
        nu = 3
        z = rng.standard_t(nu, (n, T)) / math.sqrt(nu / (nu - 2))
        return mu + SD * z
    phi, garch, nu = {"ar1_01": (0.10, False, None), "ar1_03": (0.30, False, None),
                      "garch": (0.0, True, None), "combo": (0.10, True, 4)}[dgp]
    burn = 300
    TT = T + burn
    if nu:
        eps = rng.standard_t(nu, (n, TT)) / math.sqrt(nu / (nu - 2))
    else:
        eps = rng.standard_normal((n, TT))
    if garch:
        a, b = 0.10, 0.85
        w = 1 - a - b
        h = np.ones(n)
        u = np.empty((n, TT))
        for t in range(TT):
            u[:, t] = np.sqrt(h) * eps[:, t]
            h = w + a * u[:, t] ** 2 + b * h
    else:
        u = eps
    if phi:
        x = np.empty((n, TT))
        x[:, 0] = u[:, 0]
        for t in range(1, TT):
            x[:, t] = phi * x[:, t - 1] + u[:, t]
        x = x / math.sqrt(1 / (1 - phi * phi))          # unit unconditional variance
    else:
        x = u
    return mu + SD * x[:, burn:]


def hac_z(X: np.ndarray, rule: str) -> np.ndarray:
    T = X.shape[1]
    L = {"nw_auto": int(math.floor(4 * (T / 100) ** (2 / 9))), "lag0": 0, "lag10": 10, "lag20": 20}[rule]
    m = X.mean(axis=1)
    e = X - m[:, None]
    s = np.einsum("ij,ij->i", e, e) / T
    for k in range(1, L + 1):
        s = s + 2 * (1 - k / (L + 1)) * np.einsum("ij,ij->i", e[:, k:], e[:, :-k]) / T
    return m / np.sqrt(s / T)


def cond_power_vec(z, c2, t=182 / 730, sr_alt=1.0):
    """Same B-value formula as forward_eval.conditional_power, vectorised (checked against it once)."""
    from math import erf
    theta = sr_alt * math.sqrt(2)
    x = (c2 - z * math.sqrt(t) - theta * (1 - t)) / math.sqrt(1 - t)
    return 1 - 0.5 * (1 + np.vectorize(erf)(x / math.sqrt(2)))


def gs_decision(z1, z2, c1, c2):
    return (z1 >= c1) | ((z1 < c1) & (z2 >= c2))


def size_and_corr(an):
    out = {}
    for i, dgp in enumerate(DGPS):
        rng = np.random.default_rng(SEED + 100 + i)
        X = simulate(dgp, N_SIZE, 730, 0.0, rng)
        row = {}
        for rule in LAG_RULES:
            z1, z2 = hac_z(X[:, :365], rule), hac_z(X, rule)
            zi = hac_z(X[:, :182], rule)
            row[rule] = {"size_gs": float(gs_decision(z1, z2, an["c1"], an["c2"]).mean()),
                         "size_look1": float((z1 >= an["c1"]).mean()),
                         "size_final_only_1645": float((z2 >= 1.6449).mean()),
                         "corr_z1_z2": float(np.corrcoef(z1, z2)[0, 1]),
                         "interim_false_harm_rate": float((zi <= -2.326).mean())}
        out[dgp] = row
    return out


def power_gs(an):
    out = {}
    for i, dgp in enumerate(DGPS):
        for j, sr in enumerate((1.0, 1.5, 2.0)):
            rng = np.random.default_rng(SEED + 1000 + 10 * i + j)
            X = simulate(dgp, N_POWER, 730, sr, rng)
            z1, z2 = hac_z(X[:, :365], "nw_auto"), hac_z(X, "nw_auto")
            zi = hac_z(X[:, :182], "nw_auto")
            cp = cond_power_vec(zi, an["c2"])
            out[f"{dgp}|SR{sr}"] = {"p_12m": float((z1 >= an["c1"]).mean()),
                                   "p_by_24m": float(gs_decision(z1, z2, an["c1"], an["c2"]).mean()),
                                   "interim_harm_stop": float((zi <= -2.326).mean()),
                                   "interim_futility_stop": float((cp < 0.10).mean())}
    return out


def days_for_80(an):
    """Single one-sided look at alpha 0.05 with HAC (nw_auto): smallest T on a grid with power >= 0.80."""
    grid = (365, 548, 730, 1095, 1460, 1825, 2190, 2555, 2920, 3650)
    out = {}
    for i, dgp in enumerate(DGPS):
        for j, sr in enumerate((1.0, 1.5, 2.0)):
            rng = np.random.default_rng(SEED + 5000 + 10 * i + j)
            X = simulate(dgp, 3000, grid[-1], sr, rng)
            pw = {T: float((hac_z(X[:, :T], "nw_auto") >= 1.6449).mean()) for T in grid}
            first = next((T for T in grid if pw[T] >= 0.80), None)
            out[f"{dgp}|SR{sr}"] = {"power_by_T": pw, "first_T_with_80pct": first}
    return out


def gaps_effect(an):
    """Days with missing data: drop 5% of days (in blocks of 1-3 days) and re-test under H0 (iid and garch)."""
    out = {}
    for i, dgp in enumerate(("iid", "garch")):
        rng = np.random.default_rng(SEED + 9000 + i)
        X = simulate(dgp, 20_000, 730, 0.0, rng)
        keep = np.ones(730, bool)
        starts = rng.choice(730 - 3, size=18, replace=False)
        for s in starts:
            keep[s:s + rng.integers(1, 4)] = False
        Xk = X[:, keep]
        n1 = int(keep[:365].sum())
        z1, z2 = hac_z(Xk[:, :n1], "nw_auto"), hac_z(Xk, "nw_auto")
        rho_actual = math.sqrt(n1 / Xk.shape[1])
        out[dgp] = {"days_kept": int(keep.sum()), "n1": n1, "rho_actual": rho_actual,
                    "size_gs_registered_bounds": float(gs_decision(z1, z2, an["c1"], an["c2"]).mean())}
    return out


def main():
    t0 = time.time()
    out = Path(__file__).parent / "audit_results.json"
    an = analytic()
    assert abs(cond_power_vec(np.array([-1.0]), an["c2"])[0] - FE.conditional_power(-1.0, 182 / 730)) < 1e-9
    res = {"seed": SEED, "n_size": N_SIZE, "n_power": N_POWER, "analytic": an}
    for key, fn in (("size_corr", size_and_corr), ("power_gs", power_gs), ("gaps", gaps_effect), ("days_for_80", days_for_80)):
        t1 = time.time()
        res[key] = fn(an)
        res[f"seconds_{key}"] = time.time() - t1
        out.write_text(json.dumps(res, indent=1))              # incremental: nothing lost on interruption
        print(key, "done", round(time.time() - t1), "s", flush=True)
    res["seconds"] = time.time() - t0
    out.write_text(json.dumps(res, indent=1))
    print(json.dumps({"analytic": {k: an[k] for k in ("alpha1", "c1", "c2", "alpha_total")}, "seconds": res["seconds"]}))


if __name__ == "__main__":
    main()
