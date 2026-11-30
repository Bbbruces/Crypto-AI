"""Audit 2 addendum: precision re-run of the worst combined case (AR(1) 0.3 + ~5% missing days, actual-schedule
boundaries) with 4 x 40,000 paths and fresh seeds; both this and the first (20,000-path) run are reported."""
import json, math, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent)); sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import forward_audit_sim as A
from crypto_ai.research import forward_eval as FE
SEED = A.SEED + 30_000
hits = n = 0; runs = []
for k in range(4):
    rng = np.random.default_rng(SEED + k)
    X = A.simulate("ar1_03", 40_000, 730, 0.0, rng)
    keep = np.ones(730, bool)
    for s in rng.choice(727, size=18, replace=False):
        keep[s:s + rng.integers(1, 4)] = False
    Xk = X[:, keep]; n1, n2 = int(keep[:365].sum()), int(keep.sum())
    b = FE.boundaries(FE.information(n1), rho=math.sqrt(n1 / n2))
    d = A.gs_decision(A.hac_z(Xk[:, :n1], "nw_auto"), A.hac_z(Xk, "nw_auto"), b["c1"], b["c2"])
    runs.append({"T1": n1, "T2": n2, "missing_days_share": 1 - n2 / 730, "size": float(d.mean())})
    hits += int(d.sum()); n += len(d)
p = hits / n; z = 1.959964; den = 1 + z*z/n
ci = [(p + z*z/(2*n))/den - z*math.sqrt(p*(1-p)/n + z*z/(4*n*n))/den, (p + z*z/(2*n))/den + z*math.sqrt(p*(1-p)/n + z*z/(4*n*n))/den]
out = {"seed": SEED, "runs": runs, "pooled_size": p, "n": n, "ci95": ci}
(Path(__file__).parent / "audit2_gap_precision.json").write_text(json.dumps(out, indent=1)); print(json.dumps(out, indent=1))
