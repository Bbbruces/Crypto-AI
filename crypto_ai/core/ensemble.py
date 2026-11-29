"""Ensemble aggregation: one target signal in [-1, 1] per asset from many agent signals.

The SAME functions serve the core (``EnsemblePortfolioManager``) and research
(``research/ensembles.py``), so a research result and a live decision are computed identically.

Methods (registry ``AGGREGATORS``; add new rules with ``register_aggregator``):

  mean                  weighted mean. With equal weights it is bit-for-bit the existing
                        ``PortfolioManager(weighting="equal")``: np.dot(1/n, values) in input order
  trimmed_mean          mean after dropping the ``trim`` share of members at each end
  median                median of the active members
  cluster_vote          mean within each cluster, then the (weighted) mean of the cluster votes:
                        every cluster gets one vote however many members it has
  quality_cluster_vote  cluster_vote with cluster weights from ``cluster_weights`` (fixed in the
                        configuration before use) or, if none are given, from each cluster's
                        trailing performance computed online from information up to the bar
                        (see ``ClusterQuality``)

Input matrix S: bars x members; W: bars x members (or one row) of member weights, 0 = inactive.
"""

from __future__ import annotations

import math
from typing import Callable

import numpy as np

Aggregator = Callable[..., np.ndarray]
AGGREGATORS: dict[str, Aggregator] = {}
ALIASES = {"trimmed": "trimmed_mean", "cluster": "cluster_vote"}  # names used in earlier research


def register_aggregator(name: str):
    def deco(fn: Aggregator) -> Aggregator:
        AGGREGATORS[name] = fn
        return fn
    return deco


def _weights(S: np.ndarray, W) -> np.ndarray:
    T, N = S.shape
    if W is None:
        return np.ones((T, N))
    W = np.asarray(W, dtype=float)
    return np.broadcast_to(W, (T, N)) if W.ndim == 1 else W


@register_aggregator("mean")
def agg_mean(S: np.ndarray, W=None, **_) -> np.ndarray:
    W = _weights(S, W)
    out = np.zeros(S.shape[0])
    for t in range(S.shape[0]):
        tot = W[t].sum()
        if tot > 0:
            out[t] = np.dot(W[t] / tot, S[t])      # same operation as the equal-weight manager
    return out


@register_aggregator("trimmed_mean")
def agg_trimmed(S: np.ndarray, W=None, trim: float = 0.2, **_) -> np.ndarray:
    W = _weights(S, W)
    out = np.zeros(S.shape[0])
    for t in range(S.shape[0]):
        vals = np.sort(S[t][W[t] > 0])
        m = len(vals)
        if m == 0:
            continue
        cut = int(math.floor(trim * m))
        kept = vals[cut:m - cut] if m - 2 * cut > 0 else vals
        out[t] = float(np.mean(kept))
    return out


@register_aggregator("median")
def agg_median(S: np.ndarray, W=None, **_) -> np.ndarray:
    W = _weights(S, W)
    out = np.zeros(S.shape[0])
    for t in range(S.shape[0]):
        vals = S[t][W[t] > 0]
        if len(vals):
            out[t] = float(np.median(vals))
    return out


@register_aggregator("cluster_vote")
def agg_cluster(S: np.ndarray, W=None, cluster_ids=None, cluster_weights=None, **_) -> np.ndarray:
    if cluster_ids is None:
        raise ValueError("cluster voting needs cluster ids for every member")
    W = _weights(S, W)
    cluster_ids = np.asarray(cluster_ids)
    clusters = list(dict.fromkeys(cluster_ids.tolist()))           # first-seen order, deterministic
    out = np.zeros(S.shape[0])
    for t in range(S.shape[0]):
        cw = (cluster_weights[t] if isinstance(cluster_weights, list) else cluster_weights) or {}
        votes, wts = [], []
        for c in clusters:
            m = cluster_ids == c
            tot = W[t, m].sum()
            if tot <= 0:
                continue
            votes.append(np.dot(W[t, m] / tot, S[t, m]))
            wts.append(float(cw.get(c, 1.0)))
        wts = np.array(wts)
        if len(votes) and wts.sum() > 0:
            out[t] = np.dot(wts / wts.sum(), np.array(votes))
    return out


@register_aggregator("quality_cluster_vote")
def agg_quality_cluster(S: np.ndarray, W=None, cluster_ids=None, cluster_weights=None, **_) -> np.ndarray:
    if cluster_weights is None:
        raise ValueError("quality_cluster_vote needs cluster weights (fixed, or per bar from ClusterQuality)")
    return agg_cluster(S, W, cluster_ids=cluster_ids, cluster_weights=cluster_weights)


def combine(S: np.ndarray, rule: str = "mean", weights=None, cluster_ids=None, cluster_weights=None,
            trim: float = 0.2) -> np.ndarray:
    """Aggregate a bars x members signal matrix with a registered rule; result clipped to [-1, 1]."""
    name = ALIASES.get(rule, rule)
    if name not in AGGREGATORS:
        raise ValueError(f"unknown ensemble method {rule!r}; known: {sorted(AGGREGATORS)}")
    S = np.asarray(S, dtype=float)
    out = AGGREGATORS[name](S, weights, trim=trim, cluster_ids=cluster_ids, cluster_weights=cluster_weights)
    return np.clip(out, -1, 1)


class ClusterQuality:
    """Online cluster weights from information available at each bar only.

    On every bar the PnL proxy of each cluster's PREVIOUS vote times the return of the bar that
    just closed updates an EWMA mean/variance; the weight is max(EWMA Sharpe, 0) once a cluster
    has ``min_obs`` observations. If no cluster qualifies, all clusters get equal votes (flagged).
    """

    def __init__(self, halflife: int = 168, min_obs: int = 500, bars_per_year: int = 2190):
        self.alpha = 1 - math.exp(math.log(0.5) / halflife)
        self.min_obs, self.bpy = min_obs, bars_per_year
        self.prev: dict[tuple[str, object], float] = {}
        self.mean: dict[tuple[str, object], float] = {}
        self.var: dict[tuple[str, object], float] = {}
        self.n: dict[tuple[str, object], int] = {}

    def update(self, asset: str, bar_return: float) -> None:
        for k, v in list(self.prev.items()):
            if k[0] != asset:
                continue
            pnl = v * bar_return
            m, var = self.mean.get(k, 0.0), self.var.get(k, 0.0)
            self.mean[k] = (1 - self.alpha) * m + self.alpha * pnl
            self.var[k] = (1 - self.alpha) * (var + self.alpha * (pnl - m) ** 2)
            self.n[k] = self.n.get(k, 0) + 1

    def weights(self, asset: str, clusters: list) -> tuple[dict, bool]:
        w = {}
        for c in clusters:
            k = (asset, c)
            if self.n.get(k, 0) >= self.min_obs and self.var.get(k, 0.0) > 0:
                w[c] = max(self.mean[k] / math.sqrt(self.var[k]) * math.sqrt(self.bpy), 0.0)
        if not w or sum(w.values()) <= 0:
            return {c: 1.0 for c in clusters}, True
        return {c: w.get(c, 0.0) for c in clusters}, False

    def record_votes(self, asset: str, votes: dict) -> None:
        for c, v in votes.items():
            self.prev[(asset, c)] = v

    def state(self) -> dict:
        key = lambda k: f"{k[0]}|{k[1]}"
        return {"prev": {key(k): v for k, v in self.prev.items()}, "mean": {key(k): v for k, v in self.mean.items()},
                "var": {key(k): v for k, v in self.var.items()}, "n": {key(k): v for k, v in self.n.items()}}


def cluster_votes(values: np.ndarray, weights: np.ndarray, cluster_ids: np.ndarray) -> dict:
    """Per-cluster weighted mean of the members' signals (one bar)."""
    out = {}
    for c in dict.fromkeys(cluster_ids.tolist()):
        m = cluster_ids == c
        tot = weights[m].sum()
        if tot > 0:
            out[c] = float(np.dot(weights[m] / tot, values[m]))
    return out
