"""Final review: realised type-I error of the REGISTERED procedure on the candidate's own return structure.
The frozen candidate's daily net returns on the development split (pseudo start 2018-06-30, data < 2023-01-01)
are DEMEANED (H0 imposed) and resampled with a stationary bootstrap (Politis-Romano, mean block 20 days) into
730-day paths; the registered HAC z at days 365/730 is compared with the amended boundaries.
This keeps the zero-inflation, heavy tails, volatility regimes and short-range dependence of the real process.
No performance metric is reported. Writes review_bootstrap_h0_results.json."""

from __future__ import annotations

import dataclasses
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from crypto_ai.research import forward_eval as FE, league  # noqa: E402
from review_realdata import load  # noqa: E402
from review_stats import hac, gs, wilson, acf1  # noqa: E402

SEED = 777_000_900
OUT = Path(__file__).parent / "review_bootstrap_h0_results.json"
PSEUDO = "2018-06-30 20:00:00+00:00"


def stationary_bootstrap(x, n_paths, T, mean_block, rng):
    N = len(x)
    p = 1.0 / mean_block
    idx = np.empty((n_paths, T), dtype=np.int64)
    idx[:, 0] = rng.integers(0, N, n_paths)
    for t in range(1, T):
        new = rng.random(n_paths) < p
        idx[:, t] = np.where(new, rng.integers(0, N, n_paths), (idx[:, t - 1] + 1) % N)
    return x[idx]


def main():
    H = load()
    base = {e.name: e for e in league.load_league()}[FE.CANDIDATE]
    x = FE._extract(dataclasses.replace(base, registered_at=PSEUDO), H)
    o = FE.START
    FE.START = PSEUDO
    try:
        d = FE.daily_returns(x["equity"]).to_numpy()
    finally:
        FE.START = o
    d0 = d - d.mean()                                    # impose H0
    b = FE.boundaries()
    res = {"source_days": int(len(d)), "zero_share_source": float((np.abs(d) < 1e-12).mean())}
    rng = np.random.default_rng(SEED)
    for mb in (5, 20, 60):
        X = stationary_bootstrap(d0, 20_000, 730, mb, rng)
        z1, _ = hac(X[:, :365])
        z2, _ = hac(X)
        rej = gs(z1, z2, b["c1"], b["c2"])
        zi, _ = hac(X[:, :182])
        res[f"mean_block_{mb}"] = {"size": float(rej.mean()), "ci95": wilson(int(rej.sum()), len(rej)),
                                   "look1_only": float((z1 >= b["c1"]).mean()), "corr_z1_z2": float(np.corrcoef(z1, z2)[0, 1]),
                                   "false_harm_interim": float((zi <= FE.HARM_Z).mean()),
                                   "acf1_mean": float(acf1(X).mean()), "z2_sd": float(z2.std()), "z2_q99": float(np.quantile(z2, 0.99))}
        print(mb, res[f"mean_block_{mb}"], flush=True)
    OUT.write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
