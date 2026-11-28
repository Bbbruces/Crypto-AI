"""Hierarchical clustering and Hierarchical Risk Parity in plain numpy.

López de Prado (2016), "Building Diversified Portfolios that Outperform Out of Sample":
cluster assets (here: agents) by correlation distance, order them so similar ones sit
together, then split risk top-down by inverse cluster variance. Unlike mean-variance it
needs no matrix inversion, so it stays stable with many, highly correlated agents.
"""

from __future__ import annotations

import numpy as np


def corr_distance(corr: np.ndarray) -> np.ndarray:
    return np.sqrt(np.clip(0.5 * (1.0 - corr), 0.0, 1.0))


def average_linkage(dist: np.ndarray) -> list[tuple[int, int, float, int]]:
    """Agglomerative clustering (average linkage, Lance-Williams update, O(n^3) with numpy).
    Returns merges (a, b, distance, size) with new cluster ids n, n+1, ... (scipy order)."""
    n = len(dist)
    D = np.array(dist, dtype=float, copy=True)
    np.fill_diagonal(D, np.inf)
    ids = list(range(n))            # cluster id held by each active row
    size = [1] * n
    active = np.ones(n, dtype=bool)
    merges = []
    for k in range(n - 1):
        masked = np.where(np.outer(active, active), D, np.inf)
        i, j = divmod(int(np.argmin(masked)), n)
        if i > j:
            i, j = j, i
        d_ij = float(D[i, j])
        si, sj = size[i], size[j]
        new_row = (si * D[i] + sj * D[j]) / (si + sj)
        D[i, :], D[:, i] = new_row, new_row
        D[i, i] = np.inf
        active[j] = False
        D[j, :] = D[:, j] = np.inf
        merges.append((ids[i], ids[j], d_ij, si + sj))
        ids[i], size[i] = n + k, si + sj
    return merges


def leaf_order(merges: list[tuple[int, int, float, int]], n: int) -> list[int]:
    if n == 1:
        return [0]
    children = {n + k: (a, b) for k, (a, b, _, _) in enumerate(merges)}

    def walk(node):
        if node < n:
            return [node]
        a, b = children[node]
        return walk(a) + walk(b)

    return walk(n + len(merges) - 1)


def clusters_at(merges: list[tuple[int, int, float, int]], n: int, threshold: float) -> np.ndarray:
    """Flat cluster labels: merge only while the linkage distance is <= threshold."""
    parent = list(range(n + len(merges)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for k, (a, b, dist, _) in enumerate(merges):
        if dist <= threshold:
            parent[find(a)] = n + k
            parent[find(b)] = n + k
    roots = [find(i) for i in range(n)]
    labels = {r: i for i, r in enumerate(dict.fromkeys(roots))}
    return np.array([labels[r] for r in roots])


def _cluster_var(cov: np.ndarray, idx: list[int]) -> float:
    sub = cov[np.ix_(idx, idx)]
    ivp = 1.0 / np.maximum(np.diag(sub), 1e-18)
    ivp /= ivp.sum()
    return float(ivp @ sub @ ivp)


def hrp_weights(cov: np.ndarray) -> np.ndarray:
    """HRP with bisection along the dendrogram (each merge splits risk between its two child
    clusters by inverse cluster variance), so a cluster is never cut in half - a known
    weakness of bisecting the ordered list in the original algorithm."""
    n = len(cov)
    if n == 1:
        return np.ones(1)
    sd = np.sqrt(np.maximum(np.diag(cov), 1e-18))
    corr = np.clip(cov / np.outer(sd, sd), -1, 1)
    merges = average_linkage(corr_distance(corr))
    children = {n + k: (a, b) for k, (a, b, _, _) in enumerate(merges)}

    def leaves(node):
        if node < n:
            return [node]
        a, b = children[node]
        return leaves(a) + leaves(b)

    w = np.ones(n)
    stack = [n + len(merges) - 1]
    while stack:
        node = stack.pop()
        if node < n:
            continue
        a, b = children[node]
        la, lb = leaves(a), leaves(b)
        va, vb = _cluster_var(cov, la), _cluster_var(cov, lb)
        alpha = 1 - va / (va + vb) if (va + vb) > 0 else 0.5
        w[la] *= alpha
        w[lb] *= 1 - alpha
        stack += [a, b]
    return w / w.sum()


def cap_weights(w: np.ndarray, cap: float, groups: np.ndarray | None = None, group_cap: float | None = None,
                iters: int = 200) -> np.ndarray:
    """Cap single weights at `cap` (always enforced when feasible) and group sums at `group_cap`
    (enforced only as far as the other groups can absorb the excess within their own caps)."""
    w = np.asarray(w, dtype=float).copy()
    w /= w.sum()
    n = len(w)
    cap = max(cap, 1.0 / n)

    def fill(w, fixed):
        """Water-filling: clip at cap, hand the excess to the unfixed weights below the cap."""
        for _ in range(iters):
            over = (w > cap + 1e-12) & ~fixed
            if not over.any():
                break
            excess = (w[over] - cap).sum()
            w[over] = cap
            room = ~fixed & (w < cap - 1e-12)
            if not room.any() or w[room].sum() <= 0:
                break
            w[room] += excess * w[room] / w[room].sum()
        return w

    w = fill(w, np.zeros(n, dtype=bool))
    if groups is not None and group_cap:
        for _ in range(iters):
            moved = False
            for g in np.unique(groups):
                m = groups == g
                s = w[m].sum()
                if s <= group_cap + 1e-9:
                    continue
                others = ~m
                capacity = float(np.clip(cap - w[others], 0, None).sum())
                cut = min(s - group_cap, capacity)
                if cut <= 1e-12:
                    continue
                w[m] *= (s - cut) / s
                room = others & (w < cap - 1e-12)
                w[room] += cut * np.clip(cap - w[room], 0, None) / np.clip(cap - w[room], 0, None).sum()
                moved = True
            if not moved:
                break
    return w / w.sum()
