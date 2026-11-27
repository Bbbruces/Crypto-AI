"""Portfolio Manager: combines agent signals into a target exposure per asset."""

from __future__ import annotations

import math

import numpy as np


class PortfolioManager:
    """Weights agents by recent risk-adjusted performance (EWMA Sharpe of each agent's
    own hypothetical PnL) blended with regime affinity, or equally.

    Performance is tracked per (asset, agent)."""

    def __init__(self, halflife: int = 168, min_weight: float = 0.05, regime_tilt: float = 0.5,
                 weighting: str = "adaptive"):
        if weighting not in ("adaptive", "equal"):
            raise ValueError("weighting must be 'adaptive' or 'equal'")
        self.alpha = 1 - math.exp(math.log(0.5) / halflife)
        self.min_weight = min_weight
        self.regime_tilt = regime_tilt
        self.weighting = weighting
        self.prev: dict[tuple[str, str], float] = {}
        self.mean: dict[tuple[str, str], float] = {}
        self.var: dict[tuple[str, str], float] = {}

    def sharpe(self, asset: str, agent: str) -> float:
        k = (asset, agent)
        return self.mean.get(k, 0.0) / math.sqrt(self.var.get(k, 1e-8) + 1e-12)

    def _update(self, k: tuple[str, str], bar_return: float) -> None:
        if k not in self.prev:
            return
        pnl = self.prev[k] * bar_return
        m = self.mean.get(k, 0.0)
        v = self.var.get(k, 1e-8)
        m_new = (1 - self.alpha) * m + self.alpha * pnl
        self.var[k] = (1 - self.alpha) * (v + self.alpha * (pnl - m) ** 2)
        self.mean[k] = m_new

    def combine(self, asset: str, signals: dict[str, float], affinities: dict[str, dict[str, float]],
                regime: str, bar_return: float) -> tuple[float, dict[str, float]]:
        """Update agent performance with the last bar's return, then combine the new signals.
        Returns (raw exposure in [-1, 1], agent weights)."""
        names = list(signals)
        if not names:
            return 0.0, {}
        perf, affinity = [], []
        for n in names:
            k = (asset, n)
            self._update(k, bar_return)
            perf.append(max(self.sharpe(asset, n), 0.0))
            affinity.append(affinities.get(n, {}).get(regime, 1.0))
            self.prev[k] = signals[n]
        values = np.array([signals[n] for n in names], dtype=float)
        if self.weighting == "equal":
            w = np.full(len(names), 1 / len(names))
        else:
            perf_w = np.array(perf)
            perf_w = perf_w / perf_w.sum() if perf_w.sum() > 0 else np.full(len(names), 1 / len(names))
            aff_w = np.array(affinity) / np.sum(affinity)
            w = (1 - self.regime_tilt) * perf_w + self.regime_tilt * aff_w
            w = np.maximum(w, self.min_weight)
            w = w / w.sum()
        return float(np.clip(np.dot(w, values), -1, 1)), dict(zip(names, map(float, w)))

    def state(self) -> dict:
        return {"prev": {f"{a}|{n}": v for (a, n), v in self.prev.items()},
                "mean": {f"{a}|{n}": v for (a, n), v in self.mean.items()},
                "var": {f"{a}|{n}": v for (a, n), v in self.var.items()}}
