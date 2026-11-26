"""Broker interface and the simulated paper broker. The Solana DEX broker lives in crypto_ai.solana."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class Broker(ABC):
    position: float = 0.0  # base-asset units

    @abstractmethod
    def equity(self, price: float) -> float: ...

    @abstractmethod
    def rebalance(self, target_units: float, price: float) -> dict[str, Any] | None: ...


class PaperBroker(Broker):
    """Fills instantly at price +/- slippage and charges a proportional fee."""

    def __init__(self, cash: float = 10_000.0, fee_bps: float = 10.0, slippage_bps: float = 5.0):
        self.cash = cash
        self.position = 0.0
        self.fee = fee_bps / 1e4
        self.slippage = slippage_bps / 1e4
        self.fees_paid = 0.0
        self.trades = 0

    def equity(self, price: float) -> float:
        return self.cash + self.position * price

    def rebalance(self, target_units: float, price: float) -> dict[str, Any] | None:
        delta = target_units - self.position
        if abs(delta) * price < 1e-6:
            return None
        fill_price = price * (1 + self.slippage if delta > 0 else 1 - self.slippage)
        notional = delta * fill_price
        fee = abs(notional) * self.fee
        self.cash -= notional + fee
        self.position = target_units
        self.fees_paid += fee
        self.trades += 1
        return {"side": "buy" if delta > 0 else "sell", "qty": abs(delta), "price": fill_price, "fee": fee}
