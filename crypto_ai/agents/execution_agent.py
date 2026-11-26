"""Execution agent: turns the risk agent's target exposure into orders. Topic flow: target -> fill."""

from __future__ import annotations

from ..execution.brokers import Broker
from .base import Agent, Message, MessageBus


class ExecutionAgent(Agent):
    name = "execution"
    subscribes = ("target",)

    def __init__(self, bus: MessageBus, broker: Broker, rebalance_threshold: float = 0.05):
        self.broker = broker
        self.threshold = rebalance_threshold
        self.price = 0.0
        super().__init__(bus)

    def handle(self, msg: Message) -> None:
        price = self.price
        equity = self.broker.equity(price)
        if equity <= 0 or price <= 0:
            return
        current = self.broker.position * price / equity
        target = msg.payload["exposure"]
        # always allow going fully flat; otherwise skip small rebalances to save fees
        if abs(target - current) < self.threshold and not (target == 0.0 and current != 0.0):
            return
        rejections = getattr(self.broker, "rejections", None)
        n_before = len(rejections) if rejections is not None else 0
        fill = self.broker.rebalance(target * equity / price, price)
        if fill:
            self.emit("fill", fill, msg.timestamp)
        elif rejections is not None and len(rejections) > n_before:
            self.emit("rejected", {"reason": rejections[-1]}, msg.timestamp)
