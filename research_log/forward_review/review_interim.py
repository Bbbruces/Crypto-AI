"""Final review, point E: interim harm / futility and overall operating characteristics on the candidate's OWN
return structure (stationary bootstrap, mean block 20, of demeaned development daily returns, re-centred to an
annualised Sharpe of 0 / 1 / 2 using the sample sd). Conditional power vectorised with the registered formula
and checked against forward_eval.conditional_power and a Monte Carlo of the B-process. No performance of the
candidate is reported (only the demeaned shape is used). Writes review_interim_results.json."""
import dataclasses, json, math, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[2])); sys.path.insert(0, str(Path(__file__).resolve().parent))
from crypto_ai.research import forward_eval as FE, league
from review_realdata import load
from review_stats import hac, gs, ncdf
from review_bootstrap_h0 import stationary_bootstrap, PSEUDO

SEED = 777_002_000


def main():
    b = FE.boundaries(); c1, c2 = b["c1"], b["c2"]
    t = 182 / 730; theta = FE.SR_ALT * math.sqrt(2)
    cpv = lambda z: 1 - ncdf((c2 - z * math.sqrt(t) - theta * (1 - t)) / math.sqrt(1 - t))
    out = {"cp_check": {}}
    rng = np.random.default_rng(SEED)
    for z in (-1.5, -1.0, -0.5, 0.0, 0.5, 1.0):
        mc = float(((z * math.sqrt(t) + theta * (1 - t) + math.sqrt(1 - t) * rng.standard_normal(2_000_000)) >= c2).mean())
        out["cp_check"][str(z)] = {"vectorised": float(cpv(np.array([z]))[0]), "forward_eval": FE.conditional_power(z, t), "mc": mc}
    # futility threshold on the z scale
    lo, hi = -5.0, 5.0
    for _ in range(80):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if FE.conditional_power(mid, t) < FE.FUTILITY_CP else (lo, mid)
    out["z_futility_threshold"] = hi
    out["interim_sharpe_equivalent_of_threshold"] = hi / math.sqrt(182) * math.sqrt(365)

    H = load()
    base = {e.name: e for e in league.load_league()}[FE.CANDIDATE]
    x = FE._extract(dataclasses.replace(base, registered_at=PSEUDO), H)
    o = FE.START; FE.START = PSEUDO
    try:
        d = FE.daily_returns(x["equity"]).to_numpy()
    finally:
        FE.START = o
    d0 = d - d.mean(); sd = d.std(ddof=1)
    out["oc_bootstrap_block20"] = {}
    for k, sr in enumerate((0.0, 1.0, 2.0)):
        X = stationary_bootstrap(d0, 20_000, 730, 20, np.random.default_rng(SEED + 10 + k)) + sr / math.sqrt(365) * sd
        zi, _ = hac(X[:, :182]); z1, _ = hac(X[:, :365]); z2, _ = hac(X)
        harm = zi <= FE.HARM_Z
        fut = (~harm) & (cpv(zi) < FE.FUTILITY_CP)
        succ = gs(z1, z2, c1, c2)
        out["oc_bootstrap_block20"][f"SR{sr}"] = {
            "interim_harm": float(harm.mean()), "interim_futility": float(fut.mean()),
            "success_without_interim": float(succ.mean()), "success_with_interim": float((succ & ~harm & ~fut).mean()),
            "success_look1": float((z1 >= c1).mean())}
        print(sr, out["oc_bootstrap_block20"][f"SR{sr}"], flush=True)
    (Path(__file__).parent / "review_interim_results.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out["cp_check"]), out["z_futility_threshold"], flush=True)


main()
