"""Portfolio (meta-allocator) agent.

Combines strategy signals into one raw target exposure. Weights blend two views:
  * performance: exponentially weighted Sharpe of each strategy's own
    hypothetical PnL (signal at t-1 times return at t) — rewards what works now;
  * regime: each strategy's affinity for the current regime.
Topic flow: (signal*, regime) on bar -> allocation.
"""

from __future__ import annotations

import math

import numpy as np

from .base import Agent, Message, MessageBus


class PortfolioAgent(Agent):
    name = "portfolio"
    subscribes = ("combine",)

    def __init__(self, bus: MessageBus, halflife: int = 168, min_weight: float = 0.05,
                 regime_tilt: float = 0.5, weighting: str = "adaptive"):
        self.alpha = 1 - math.exp(math.log(0.5) / halflife)
        self.min_weight = min_weight
        self.regime_tilt = regime_tilt
        self.weighting = weighting
        self.prev_signal: dict[str, float] = {}
        self.mean: dict[str, float] = {}
        self.var: dict[str, float] = {}
        super().__init__(bus)

    def _update_performance(self, name: str, bar_return: float) -> None:
        if name not in self.prev_signal:
            return
        pnl = self.prev_signal[name] * bar_return
        m = self.mean.get(name, 0.0)
        v = self.var.get(name, 1e-8)
        m_new = (1 - self.alpha) * m + self.alpha * pnl
        self.var[name] = (1 - self.alpha) * (v + self.alpha * (pnl - m) ** 2)
        self.mean[name] = m_new

    def sharpe(self, name: str) -> float:
        return self.mean.get(name, 0.0) / math.sqrt(self.var.get(name, 1e-8) + 1e-12)

    def handle(self, msg: Message) -> None:
        bar_return = msg.payload["bar_return"]
        signals = self.bus.collect("signal")
        regime_msg = self.bus.collect("regime").get("regime")
        regime = regime_msg.payload["regime"] if regime_msg else "range"

        names, values, perf, affinity = [], [], [], []
        for m in signals.values():
            name = m.payload["strategy"]
            self._update_performance(name, bar_return)
            names.append(name)
            values.append(m.payload["value"])
            perf.append(max(self.sharpe(name), 0.0))
            affinity.append(m.payload["affinity"].get(regime, 1.0))
            self.prev_signal[name] = m.payload["value"]

        if not names:
            return
        if self.weighting == "equal":
            w = np.full(len(names), 1 / len(names))
            combined = float(np.clip(np.dot(w, values), -1, 1))
            self.emit("allocation", {"raw_exposure": combined, "regime": regime,
                                     "weights": dict(zip(names, map(float, w))),
                                     "signals": dict(zip(names, map(float, values))),
                                     "sharpe": {n: float(self.sharpe(n)) for n in names}}, msg.timestamp)
            return
        perf_w = np.array(perf)
        perf_w = perf_w / perf_w.sum() if perf_w.sum() > 0 else np.full(len(names), 1 / len(names))
        aff_w = np.array(affinity) / np.sum(affinity)
        w = (1 - self.regime_tilt) * perf_w + self.regime_tilt * aff_w
        w = np.maximum(w, self.min_weight)
        w = w / w.sum()
        combined = float(np.clip(np.dot(w, values), -1, 1))
        self.emit("allocation", {
            "raw_exposure": combined,
            "regime": regime,
            "weights": dict(zip(names, map(float, w))),
            "signals": dict(zip(names, map(float, values))),
            "sharpe": {n: float(self.sharpe(n)) for n in names},
        }, msg.timestamp)
