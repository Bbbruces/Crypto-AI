"""Signal agents: one per quant strategy. Topic flow: bar -> signal."""

from __future__ import annotations

from ..strategies import Strategy
from .base import Agent, Message, MessageBus


class SignalAgent(Agent):
    subscribes = ("bar",)

    def __init__(self, bus: MessageBus, strategy: Strategy, lookback: int):
        self.strategy = strategy
        self.lookback = lookback
        self.name = f"signal:{strategy.label}"
        super().__init__(bus)

    def handle(self, msg: Message) -> None:
        history = msg.payload["history"].iloc[-self.lookback:]
        self.emit("signal", {"strategy": self.strategy.label,
                             "value": self.strategy.latest(history),
                             "affinity": self.strategy.regime_affinity}, msg.timestamp)
