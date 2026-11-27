"""Execution agent (bus adapter around core.ExecutionManager). Topic flow: target -> fill / rejected."""

from __future__ import annotations

from ..core.execution import ExecutionManager
from ..core.venue import BrokerVenue
from ..execution.brokers import Broker
from .base import Agent, Message, MessageBus

_ASSET = "_"


class ExecutionAgent(Agent):
    name = "execution"
    subscribes = ("target",)

    def __init__(self, bus: MessageBus, broker: Broker, rebalance_threshold: float = 0.05):
        self.broker = broker
        self.manager = ExecutionManager(rebalance_threshold)
        self.price = 0.0
        super().__init__(bus)

    def handle(self, msg: Message) -> None:
        venue = BrokerVenue(self.broker, _ASSET)
        fills, rejected = self.manager.execute(str(msg.timestamp), {_ASSET: msg.payload["exposure"]},
                                               {_ASSET: self.price}, venue)
        for f in fills:
            self.emit("fill", {"side": f.side, "qty": f.qty, "price": f.price, "notional": f.notional,
                               "fee": f.fee, **f.extra}, msg.timestamp)
        for r in rejected:
            self.emit("rejected", {"reason": r.split(": ", 1)[-1]}, msg.timestamp)
