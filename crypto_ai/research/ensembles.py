"""Ensemble research (no change to the live system): which combination of the 70 agents makes the
best single decision per asset?

An ensemble is wrapped as ONE meta-agent (``EnsembleSignal``) whose signal in [-1, 1] combines the
members' signals bar by bar. It then runs through the unchanged core engine (equal weighting of a
single agent = its signal), so every model gets exactly the same Portfolio/Risk/Execution path.

Selection uses agent "sleeves" (per-agent net returns from the fast simulator with core parity),
only from data before the point of use: development for static selections, a trailing window for
dynamic selection.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from ..core.hrp import average_linkage, clusters_at, corr_distance
from ..strategies import Strategy

BPY = 2190


# ---- per-agent metrics ---------------------------------------------------------------------------
def _sharpe(r: np.ndarray) -> float:
    r = np.asarray(r, float)
    sd = r.std()
    return float(r.mean() / sd * math.sqrt(BPY)) if sd > 0 else 0.0


def _sortino(r: np.ndarray) -> float:
    r = np.asarray(r, float)
    dn = np.sqrt(np.mean(np.minimum(r, 0) ** 2))
    return float(r.mean() / dn * math.sqrt(BPY)) if dn > 0 else 0.0


def _maxdd(r: np.ndarray) -> float:
    eq = np.cumprod(1 + np.asarray(r, float))
    return float((1 - eq / np.maximum.accumulate(eq)).max()) if len(eq) else 0.0


def agent_metrics(sleeves: pd.DataFrame, regimes: pd.Series | None = None, half_year: int = 1095,
                  min_regime_bars: int = 500) -> pd.DataFrame:
    """Net return, Sharpe, Sortino, max DD, Calmar, stability over half-years and per-regime Sharpe."""
    rows = {}
    reg = regimes.reindex(sleeves.index) if regimes is not None else None
    for n in sleeves.columns:
        r = sleeves[n].to_numpy()
        years = len(r) / BPY
        total = float(np.prod(1 + r) - 1)
        cagr = (1 + total) ** (1 / years) - 1 if years > 0 and total > -1 else -1.0
        mdd = _maxdd(r)
        halves = [_sharpe(r[i:i + half_year]) for i in range(0, len(r) - half_year // 2, half_year)]
        row = {"return": total, "cagr": cagr, "sharpe": _sharpe(r), "sortino": _sortino(r), "max_drawdown": mdd,
               "calmar": cagr / mdd if mdd > 0 else 0.0, "share_positive_halves": float(np.mean([h > 0 for h in halves])),
               "worst_half_sharpe": float(min(halves)) if halves else 0.0, "active": float(np.mean(r != 0))}
        if reg is not None:
            per = {}
            for k in ("bull", "bear", "sideways"):
                m = (reg == k).to_numpy()
                if m.sum() >= min_regime_bars:
                    per[k] = _sharpe(r[m])
                    row[f"sharpe_{k}"] = per[k]
            row["worst_regime_sharpe"] = min(per.values()) if per else 0.0
        rows[n] = row
    return pd.DataFrame(rows).T


COMPOSITE = ("sharpe", "sortino", "calmar", "share_positive_halves", "worst_regime_sharpe")


def composite_score(metrics: pd.DataFrame, criteria=COMPOSITE) -> pd.Series:
    """Mean percentile rank over several criteria: no single number (e.g. return) decides."""
    cols = [c for c in criteria if c in metrics.columns]
    return metrics[cols].astype(float).rank(pct=True).mean(axis=1).sort_values(ascending=False)


# ---- correlation structure ------------------------------------------------------------------------
def effective_bets(corr: np.ndarray) -> float:
    eig = np.clip(np.linalg.eigvalsh(np.nan_to_num(corr)), 0, None)
    return float(eig.sum() ** 2 / (eig ** 2).sum()) if eig.sum() > 0 else 0.0


def clusters(corr: pd.DataFrame, min_corr: float = 0.7) -> dict[str, int]:
    """Average-linkage clusters: members of a cluster correlate >= ~min_corr on average."""
    names = list(corr.columns)
    t = math.sqrt(0.5 * (1 - min_corr))          # distance sqrt(0.5 (1 - rho))
    labels = clusters_at(average_linkage(corr_distance(np.nan_to_num(corr.to_numpy()))), len(names), t)
    return {n: int(l) for n, l in zip(names, labels)}


def cluster_summary(labels: dict[str, int], family_of: dict[str, str]) -> list[dict[str, Any]]:
    groups: dict[int, list[str]] = {}
    for n, l in labels.items():
        groups.setdefault(l, []).append(n)
    out = []
    for l, members in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        fams = pd.Series([family_of.get(m, "?") for m in members]).value_counts().to_dict()
        out.append({"cluster": l, "size": len(members), "families": fams, "members": sorted(members)})
    return out


# ---- selection rules ----------------------------------------------------------------------------
def top_n(score: pd.Series, n: int) -> list[str]:
    return list(score.index[:n])


def diversified_greedy(sleeves: pd.DataFrame, score: pd.Series, labels: dict[str, int], n: int = 15,
                       pool: int = 40, cluster_cap: int = 2) -> list[str]:
    """Start from the best composite agent; repeatedly add the agent (from the `pool` best) that
    most improves the Sharpe of the equal-weight average, with at most `cluster_cap` agents per
    correlation cluster. A weaker agent wins if it diversifies the set."""
    cand = [c for c in score.index[:pool] if c in sleeves.columns]
    chosen = [cand[0]]
    count = {labels[cand[0]]: 1}
    while len(chosen) < n:
        best, best_s = None, -np.inf
        for c in cand:
            if c in chosen or count.get(labels[c], 0) >= cluster_cap:
                continue
            s = _sharpe(sleeves[chosen + [c]].mean(axis=1).to_numpy())
            if s > best_s:
                best, best_s = c, s
        if best is None:
            break
        chosen.append(best)
        count[labels[best]] = count.get(labels[best], 0) + 1
    return chosen


def perf_div_weights(sleeves: pd.DataFrame, members: list[str], metrics: pd.DataFrame, cap: float = 0.2) -> dict[str, float]:
    """weight ~ shrunk Sharpe x (1 - mean correlation with the other members), capped."""
    c = sleeves[members].corr().to_numpy().copy()
    np.fill_diagonal(c, np.nan)
    mean_c = np.nanmean(c, axis=1)
    raw = np.maximum(metrics.loc[members, "sharpe"].astype(float).to_numpy(), 0.1) * np.clip(1 - mean_c, 0.05, None)
    w = raw / raw.sum()
    for _ in range(20):                       # iterative capping
        over = w > cap
        if not over.any():
            break
        w[over] = cap
        rest = ~over
        w[rest] *= (1 - w[over].sum()) / w[rest].sum()
    return dict(zip(members, map(float, w)))


# ---- combination rules ---------------------------------------------------------------------------
def combine(S: np.ndarray, rule: str, weights: np.ndarray | None = None, cluster_ids: np.ndarray | None = None,
            cluster_weights: dict[int, float] | None = None, trim: float = 0.2) -> np.ndarray:
    """S: bars x members signal matrix (members not selected at a bar carry weight 0).
    Returns one signal in [-1, 1] per bar."""
    T, N = S.shape
    W = np.ones((T, N)) if weights is None else (np.broadcast_to(weights, (T, N)) if np.ndim(weights) == 1 else weights)
    active = W > 0
    if rule == "mean":
        tot = W.sum(axis=1)
        out = np.where(tot > 0, (S * W).sum(axis=1) / np.where(tot > 0, tot, 1), 0.0)
    elif rule == "median":
        X = np.where(active, S, np.nan)
        out = np.nan_to_num(np.nanmedian(X, axis=1)) if N else np.zeros(T)
    elif rule == "trimmed":
        X = np.where(active, S, np.nan)
        Xs = np.sort(X, axis=1)                 # nan sorted last
        k = active.sum(axis=1)
        out = np.zeros(T)
        for t in range(T):
            m = int(k[t])
            if m == 0:
                continue
            cut = int(math.floor(trim * m))
            vals = Xs[t, cut:m - cut] if m - 2 * cut > 0 else Xs[t, :m]
            out[t] = float(np.mean(vals))
    elif rule == "cluster":
        if cluster_ids is None:
            raise ValueError("cluster rule needs cluster_ids")
        votes, cw = [], []
        for c in np.unique(cluster_ids):
            m = cluster_ids == c
            Wc = W[:, m]
            tot = Wc.sum(axis=1)
            v = np.where(tot > 0, (S[:, m] * Wc).sum(axis=1) / np.where(tot > 0, tot, 1), np.nan)
            votes.append(v)
            cw.append((cluster_weights or {}).get(int(c), 1.0))
        V = np.column_stack(votes)
        Wv = np.where(np.isnan(V), 0.0, np.array(cw))
        tot = Wv.sum(axis=1)
        out = np.where(tot > 0, np.nan_to_num(V * Wv).sum(axis=1) / np.where(tot > 0, tot, 1), 0.0)
    else:
        raise ValueError(f"unknown rule {rule!r}")
    return np.clip(out, -1, 1)


class EnsembleSignal(Strategy):
    """Research meta-agent: one signal from many agents. Not in the agent registry.

    ``weights``: fixed {agent: w} or a time x agent DataFrame (dynamic / regime selection; must be
    causal: the row at t may only use information before t)."""

    name, category = "ensemble", "statistical"
    theory = "Ensemble of theory-based agents (research)"
    defaults: dict = {}
    space: dict = {}

    def __init__(self, members: list[Strategy], rule: str = "mean", weights=None,
                 cluster_of: dict[str, int] | None = None, cluster_weights: dict[int, float] | None = None,
                 trim: float = 0.2, tag: str = "ensemble"):
        super().__init__()
        self.members, self.rule, self.weights, self.trim = members, rule, weights, trim
        self.cluster_of, self.cluster_weights, self.tag = cluster_of, cluster_weights, tag

    @property
    def label(self) -> str:
        return self.tag

    @property
    def warmup(self) -> int:
        return 1                      # members zero themselves during their own warm-up

    def compute(self, df: pd.DataFrame) -> np.ndarray:
        n = np.arange(len(df))
        cols = []
        for m in self.members:
            v = m.signals(df).to_numpy().copy()
            v[n < m.warmup] = 0.0       # same rule as SignalBook / Strategy.latest
            cols.append(v)
        S = np.column_stack(cols) if cols else np.zeros((len(df), 0))
        labels = [m.label for m in self.members]
        if isinstance(self.weights, pd.DataFrame):
            W = self.weights.reindex(columns=labels).reindex(df.index, method="ffill").fillna(0.0).to_numpy()
        elif isinstance(self.weights, dict):
            W = np.array([self.weights.get(l, 0.0) for l in labels])
        else:
            W = None
        cid = np.array([self.cluster_of[l] for l in labels]) if self.cluster_of else None
        return combine(S, self.rule, W, cid, self.cluster_weights, self.trim)


# ---- dynamic selection (walk-forward, causal) ---------------------------------------------------
def dynamic_schedule(sleeves: pd.DataFrame, regimes: pd.Series | None, start, every: int = 546,
                     window: int = 2 * BPY, min_history: int = BPY, n: int = 15, keep_rank: int = 25,
                     min_corr: float = 0.7) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Every `every` bars from `start`: score agents on the trailing `window` of sleeves that END
    BEFORE the rebalance bar, keep incumbents still ranked <= `keep_rank` (hysteresis), fill up with
    the diversified greedy rule. Agents need `min_history` bars of activity (no selection on a short
    burst). Returns a time x agent 0/1 weight frame (effective from the rebalance bar) and a log."""
    idx = sleeves.index
    pos0 = int(idx.searchsorted(pd.Timestamp(start)))
    W = pd.DataFrame(0.0, index=idx, columns=sleeves.columns)
    log, current = [], []
    for p in range(pos0, len(idx), every):
        hist = sleeves.iloc[max(0, p - window):p]                  # strictly before bar p
        active = hist.columns[(hist != 0).sum() >= min(min_history, len(hist))]
        hist = hist[active]
        if hist.shape[1] < n:
            continue
        met = agent_metrics(hist, regimes.reindex(hist.index) if regimes is not None else None)
        score = composite_score(met)
        rank = {a: i + 1 for i, a in enumerate(score.index)}
        lab = clusters(hist.corr(), min_corr)
        keep = [a for a in current if a in rank and rank[a] <= keep_rank]
        chosen = list(keep)
        count: dict[int, int] = {}
        for a in chosen:
            count[lab[a]] = count.get(lab[a], 0) + 1
        for a in diversified_greedy(hist, score, lab, n=n + len(keep), pool=40):
            if len(chosen) >= n:
                break
            if a not in chosen and count.get(lab[a], 0) < 2:
                chosen.append(a)
                count[lab[a]] = count.get(lab[a], 0) + 1
        added, removed = sorted(set(chosen) - set(current)), sorted(set(current) - set(chosen))
        current = chosen
        W.iloc[p:, :] = 0.0
        W.iloc[p:, [W.columns.get_loc(a) for a in current]] = 1.0
        log.append({"at": str(idx[p]), "members": sorted(current), "added": added, "removed": removed})
    return W, log


def regime_schedule(selections: dict[str, list[str]], regimes: pd.Series, columns: list[str],
                    fallback: list[str]) -> pd.DataFrame:
    """time x agent 0/1 weights: the member set of the regime in force at each bar (causal regime
    label: trailing 90-day BTC trend). Unknown regime -> fallback set."""
    W = pd.DataFrame(0.0, index=regimes.index, columns=columns)
    for t_reg, members in list(selections.items()) + [(None, fallback)]:
        mask = regimes.isna() if t_reg is None else (regimes == t_reg)
        W.loc[mask.to_numpy(), [c for c in members if c in columns]] = 1.0
    return W
