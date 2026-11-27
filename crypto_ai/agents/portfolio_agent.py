"""Portfolio agent (bus adapter around core.PortfolioManager).

The Orchestrator drives core.Engine directly; this adapter lets you build custom
bus-based agent networks with the same logic. Topic flow: (signal*, regime) on combine -> allocation.
"""

from __future__ import annotations

from ..core.portfolio import PortfolioManager
from .base import Agent, Message, MessageBus

_ASSET = "_"


class PortfolioAgent(Agent):
    name = "portfolio"
    subscribes = ("combine",)

    def __init__(self, bus: MessageBus, halflife: int = 168, min_weight: float = 0.05,
                 regime_tilt: float = 0.5, weighting: str = "adaptive"):
        self.manager = PortfolioManager(halflife, min_weight, regime_tilt, weighting)
        super().__init__(bus)

    def sharpe(self, name: str) -> float:
        return self.manager.sharpe(_ASSET, name)

    def handle(self, msg: Message) -> None:
        sigs = {m.payload["strategy"]: m.payload["value"] for m in self.bus.collect("signal").values()}
        aff = {m.payload["strategy"]: m.payload.get("affinity", {}) for m in self.bus.collect("signal").values()}
        if not sigs:
            return
        regime_msg = self.bus.collect("regime").get("regime")
        regime = regime_msg.payload["regime"] if regime_msg else "range"
        exp, w = self.manager.combine(_ASSET, sigs, aff, regime, msg.payload["bar_return"])
        self.emit("allocation", {"raw_exposure": exp, "regime": regime, "weights": w, "signals": sigs,
                                 "sharpe": {n: self.sharpe(n) for n in sigs}}, msg.timestamp)
