"""Audit addendum: realised type-I error of the registered procedure (HAC nw_auto, normal reference) when
the boundaries are computed for a LOWER nominal one-sided alpha (same O'Brien-Fleming-type spending).
Seeds SEED+100+i as in forward_audit_sim.size_and_corr (identical H0 paths)."""
import json, math, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import forward_audit_sim as A

def bounds(alpha):
    a1 = 2 - 2 * A.Phi(A.Phi_inv(1 - alpha / 2) / math.sqrt(0.5)); c1 = A.Phi_inv(1 - a1)
    lo, hi = 0.0, 5.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if A.biv_cont_cross(c1, mid, math.sqrt(0.5)) > alpha - a1: lo = mid
        else: hi = mid
    return c1, 0.5 * (lo + hi)

out = {}
B = {a: bounds(a) for a in (0.05, 0.045, 0.04, 0.035)}
for i, dgp in enumerate(A.DGPS):
    X = A.simulate(dgp, A.N_SIZE, 730, 0.0, np.random.default_rng(A.SEED + 100 + i))
    z1, z2 = A.hac_z(X[:, :365], "nw_auto"), A.hac_z(X, "nw_auto")
    out[dgp] = {str(a): float(A.gs_decision(z1, z2, c1, c2).mean()) for a, (c1, c2) in B.items()}
out["bounds"] = {str(a): {"c1": c1, "c2": c2} for a, (c1, c2) in B.items()}
(Path(__file__).parent / "calibration_results.json").write_text(json.dumps(out, indent=1))
print(json.dumps(out, indent=1))
