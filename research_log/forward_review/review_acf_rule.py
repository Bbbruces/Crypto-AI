"""Final review, point A: candidate PRE-SPECIFIED rule for ACF(1) > 0.30 (review proposal, not adopted).
Rule R: at a look, if the sample ACF(1) of the observed daily returns in that look's window exceeds 0.30, the
test statistic is z_R = min(z_NW-auto, z_Andrews-AR(1), z_weekly-sum NW-auto); otherwise the registered z.
Boundaries unchanged (registered c1/c2). Size under AR(1) 0.0-0.6 and the trend-strategy H0; power cost at
iid and AR 0.4. Writes review_acf_rule_results.json."""
import json, math, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[2])); sys.path.insert(0, str(Path(__file__).resolve().parent))
from crypto_ai.research import forward_eval as FE
from review_stats import hac, acf1, weekly, ar1, trend_strategy, gs, wilson

SEED = 777_001_000
N = 40_000


def stats(X):
    z, _ = hac(X); za, _ = hac(X, "andrews_ar1"); zw, _ = hac(weekly(X))
    a = acf1(X)
    return z, np.where(a > 0.30, np.minimum.reduce([z, za, zw]), z), a


def run(X, c1, c2):
    z1, r1, a1 = stats(X[:, :365]); z2, r2, a2 = stats(X)
    reg, rule = gs(z1, z2, c1, c2), gs(r1, r2, c1, c2)
    return {"registered": float(reg.mean()), "registered_ci95": wilson(int(reg.sum()), len(reg)),
            "rule": float(rule.mean()), "rule_ci95": wilson(int(rule.sum()), len(rule)),
            "share_rule_active_final": float((a2 > 0.30).mean())}


def main():
    b = FE.boundaries(); c1, c2 = b["c1"], b["c2"]
    out = {"seed": SEED, "paths": N, "size": {}, "power": {}}
    for k, phi in enumerate((0.0, 0.3, 0.4, 0.5, 0.6)):
        out["size"][f"ar_{phi}"] = run(ar1(N, 730, phi, np.random.default_rng(SEED + k)), c1, c2)
        print(phi, out["size"][f"ar_{phi}"], flush=True)
    out["size"]["trend_H0"] = run(trend_strategy(N // 2, 730, np.random.default_rng(SEED + 50)), c1, c2)
    print(out["size"]["trend_H0"], flush=True)
    for k, (phi, sr) in enumerate(((0.0, 2.0), (0.4, 2.0), (0.0, 1.0))):
        r = run(ar1(N // 4, 730, phi, np.random.default_rng(SEED + 100 + k), sr=sr), c1, c2)
        out["power"][f"ar_{phi}_SR{sr}"] = {"registered": r["registered"], "rule": r["rule"]}
    print(out["power"], flush=True)
    (Path(__file__).parent / "review_acf_rule_results.json").write_text(json.dumps(out, indent=1))


main()
