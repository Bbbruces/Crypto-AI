"""Regime agent (bus adapter around core.regime.classify). Topic flow: bar -> regime."""

from __future__ import annotations

from ..core.regime import classify
from .base import Agent, Message, MessageBus


class RegimeAgent(Agent):
    name = "regime"
    subscribes = ("bar",)

    def __init__(self, bus: MessageBus, **kwargs):
        self.kwargs = kwargs
        super().__init__(bus)

    def handle(self, msg: Message) -> None:
        self.emit("regime", classify(msg.payload["history"]["close"].to_numpy(), **self.kwargs), msg.timestamp)
