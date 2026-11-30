"""Audit 2 (amendment 1, C1-C4): re-run of the calibration with the AMENDED boundaries (nominal alpha 0.035).
Reuses the independent generators / HAC statistic / Gauss-Legendre integration of forward_audit_sim.py.
Run: python3 research_log/forward_audit/audit2_sim.py -> research_log/forward_audit/audit2_results.json
Seeds: SEED + 20000 + offsets (disjoint from audit 1). No market data, no network."""

from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import forward_audit_sim as A  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from crypto_ai.research import forward_eval as FE  # noqa: E402

ALPHA = 0.035
SEED = A.SEED + 20_000
N_SIZE, N_POWER = 40_000, 8_000


def independent_bounds(alpha=ALPHA, rho=math.sqrt(0.5), t1=0.5):
    a1 = 2 - 2 * A.Phi(A.Phi_inv(1 - alpha / 2) / math.sqrt(t1))
    c1 = A.Phi_inv(1 - a1)
    lo, hi = 0.0, 5.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if A.biv_cont_cross(c1, mid, rho) > alpha - a1:
            lo = mid
        else:
            hi = mid
    c2 = 0.5 * (lo + hi)
    return {"alpha1": a1, "c1": c1, "c2": c2, "alpha_total": a1 + A.biv_cont_cross(c1, c2, rho)}


def wilson(p, n, z=1.959964):
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [centre - half, centre + half]


def cp_vec(z, c2, t=182 / 730):
    theta = FE.SR_ALT * math.sqrt(2)
    x = (c2 - z * math.sqrt(t) - theta * (1 - t)) / math.sqrt(1 - t)
    return 1 - 0.5 * (1 + np.vectorize(math.erf)(x / math.sqrt(2)))


def main():
    t0 = time.time()
    out = Path(__file__).parent / "audit2_results.json"
    ib = independent_bounds()
    fb = FE.boundaries()
    res = {"seed": SEED, "alpha_nominal": ALPHA, "independent": ib,
           "forward_eval": {"c1": fb["c1"], "c2": fb["c2"], "alpha_total": fb["alpha_total"]},
           "no_look1_c2": {"independent": A.Phi_inv(1 - ALPHA), "forward_eval": FE.boundaries(first_look_held=False)["c2"]}}
    c1, c2 = fb["c1"], fb["c2"]
    assert abs(cp_vec(np.array([-1.0]), c2)[0] - FE.conditional_power(-1.0, 182 / 730)) < 1e-9

    size = {}
    for i, dgp in enumerate(A.DGPS):
        X = A.simulate(dgp, N_SIZE, 730, 0.0, np.random.default_rng(SEED + 100 + i))
        row = {}
        for rule in A.LAG_RULES:
            z1, z2, zi = A.hac_z(X[:, :365], rule), A.hac_z(X, rule), A.hac_z(X[:, :182], rule)
            p = float(A.gs_decision(z1, z2, c1, c2).mean())
            ph = float((zi <= FE.HARM_Z).mean())
            pf = float(((zi > FE.HARM_Z) & (cp_vec(zi, c2) < FE.FUTILITY_CP)).mean())
            row[rule] = {"size_gs": p, "ci95": wilson(p, N_SIZE), "size_look1": float((z1 >= c1).mean()),
                         "size_final_only_no_look1": float((z2 >= A.Phi_inv(1 - ALPHA)).mean()),
                         "corr_z1_z2": float(np.corrcoef(z1, z2)[0, 1]),
                         "interim_false_harm_H0": ph, "interim_futility_stop_H0": pf}
        size[dgp] = row
    res["size"] = size
    out.write_text(json.dumps(res, indent=1))
    print("size done", flush=True)

    pw = {}
    for i, dgp in enumerate(A.DGPS):
        for j, sr in enumerate((1.0, 1.5, 2.0)):
            X = A.simulate(dgp, N_POWER, 730, sr, np.random.default_rng(SEED + 1000 + 10 * i + j))
            z1, z2, zi = A.hac_z(X[:, :365], "nw_auto"), A.hac_z(X, "nw_auto"), A.hac_z(X[:, :182], "nw_auto")
            succ = A.gs_decision(z1, z2, c1, c2)
            harm = zi <= FE.HARM_Z
            fut = (~harm) & (cp_vec(zi, c2) < FE.FUTILITY_CP)
            pw[f"{dgp}|SR{sr}"] = {"p_12m": float((z1 >= c1).mean()), "p_by_24m": float(succ.mean()),
                                   "p_by_24m_with_interim_rules": float((succ & ~harm & ~fut).mean()),
                                   "false_harm": float(harm.mean()), "false_futility": float(fut.mean())}
    res["power"] = pw
    out.write_text(json.dumps(res, indent=1))
    print("power done", flush=True)

    grid = (365, 548, 730, 1095, 1460, 1825, 2190, 2555, 2920, 3650)
    zc = A.Phi_inv(1 - ALPHA)
    d80 = {}
    for i, dgp in enumerate(A.DGPS):
        for j, sr in enumerate((1.0, 1.5, 2.0)):
            X = A.simulate(dgp, 3000, grid[-1], sr, np.random.default_rng(SEED + 5000 + 10 * i + j))
            p = {T: float((A.hac_z(X[:, :T], "nw_auto") >= zc).mean()) for T in grid}
            d80[f"{dgp}|SR{sr}"] = {"power_by_T": p, "first_T_with_80pct": next((T for T in grid if p[T] >= 0.80), None),
                                   "analytic_iid_days": FE.days_needed(sr)}
    res["days_for_80_single_look_alpha035"] = d80
    out.write_text(json.dumps(res, indent=1))
    print("days done", flush=True)

    gaps = {}
    for i, dgp in enumerate(("iid", "garch", "ar1_03")):
        rng = np.random.default_rng(SEED + 9000 + i)
        X = A.simulate(dgp, 20_000, 730, 0.0, rng)
        keep = np.ones(730, bool)
        for s in rng.choice(727, size=18, replace=False):
            keep[s:s + rng.integers(1, 4)] = False
        Xk = X[:, keep]
        n1, n2 = int(keep[:365].sum()), int(keep.sum())
        b = FE.boundaries(FE.information(n1), rho=math.sqrt(n1 / n2))           # C2: actual schedule
        z1, z2 = A.hac_z(Xk[:, :n1], "nw_auto"), A.hac_z(Xk, "nw_auto")
        p = float(A.gs_decision(z1, z2, b["c1"], b["c2"]).mean())
        gaps[dgp] = {"T1_obs": n1, "T2_obs": n2, "rho": math.sqrt(n1 / n2), "c1": b["c1"], "c2": b["c2"],
                     "size_gs": p, "ci95": wilson(p, 20_000)}
    res["gaps_actual_schedule"] = gaps
    res["seconds"] = time.time() - t0
    out.write_text(json.dumps(res, indent=1))
    print("done", round(res["seconds"]), "s", flush=True)


if __name__ == "__main__":
    main()
