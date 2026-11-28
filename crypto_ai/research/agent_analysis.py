"""Agent analysis on the development period: sleeves, correlation, clusters, overlap,
effective number of independent bets and marginal contribution (leave-one-out)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from ..core.hrp import average_linkage, clusters_at, corr_distance, hrp_weights
from ..strategies import REGISTRY
from . import tournament as T


def agent_sleeves(t: "T.Tournament", names: list[str] | None = None, hi=None) -> pd.DataFrame:
    """Return series per agent (default parameters), averaged over the universe, up to `hi`."""
    names = names or sorted(REGISTRY)
    t._evaluate([T.Candidate((T.member(n),), "default", 0) for n in names], periods=("devx",))
    out = {}
    for n in names:
        res = T._simulate((T.member(n),))
        port = pd.DataFrame({s: T._slice(r, None, hi) for s, (r, _) in res.items()}).mean(axis=1, skipna=True)
        out[n] = port
    return pd.DataFrame(out).dropna(how="all").fillna(0.0)


def sharpe(r: pd.Series | np.ndarray, bpy: int) -> float:
    r = np.asarray(r, dtype=float)
    return float(r.mean() / r.std() * math.sqrt(bpy)) if r.std() > 0 else 0.0


def analyse(sleeves: pd.DataFrame, bpy: int, cluster_threshold: float = 0.5, overlap: float = 0.8) -> dict[str, Any]:
    active = sleeves.loc[:, sleeves.std() > 0]
    corr = active.corr().to_numpy()
    names = list(active.columns)
    merges = average_linkage(corr_distance(corr))
    # distance sqrt(0.5 (1 - rho)) <= t  <=>  rho >= 1 - 2 t^2
    labels = clusters_at(merges, len(names), cluster_threshold)
    eig = np.clip(np.linalg.eigvalsh(np.nan_to_num(corr)), 0, None)
    eff_bets = float(eig.sum() ** 2 / (eig ** 2).sum())
    pairs = [(names[i], names[j], float(corr[i, j])) for i in range(len(names)) for j in range(i + 1, len(names))
             if corr[i, j] >= overlap]
    eq = active.mean(axis=1)
    base = sharpe(eq, bpy)
    loo = {n: base - sharpe(active.drop(columns=n).mean(axis=1), bpy) for n in names}
    w = hrp_weights(np.cov(active.to_numpy().T))
    clusters: dict[int, list[str]] = {}
    for n, lab in zip(names, labels):
        clusters.setdefault(int(lab), []).append(n)
    return {
        "agents": len(names), "inactive": [c for c in sleeves.columns if c not in names],
        "effective_independent_bets": round(eff_bets, 1),
        "clusters": sorted(clusters.values(), key=len, reverse=True),
        "cluster_of": {n: int(l) for n, l in zip(names, labels)},
        "overlapping_pairs": sorted(pairs, key=lambda x: -x[2]),
        "equal_weight_sharpe": base,
        "hrp_sharpe": sharpe(active.to_numpy() @ w, bpy),
        "hrp_weights": dict(zip(names, map(float, w))),
        "standalone_sharpe": {n: sharpe(active[n], bpy) for n in names},
        "marginal_contribution": dict(sorted(loo.items(), key=lambda kv: -kv[1])),
        "mean_pairwise_corr": float(corr[np.triu_indices(len(names), 1)].mean()),
    }
