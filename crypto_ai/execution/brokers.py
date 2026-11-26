"""Brokers: a simulated paper broker and a live ccxt broker (spot)."""

from __future__ import annotations

import os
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


class CcxtBroker(Broker):
    """Live spot trading through ccxt using market orders.

    Requires API keys in env vars ``<EXCHANGE>_API_KEY`` / ``<EXCHANGE>_API_SECRET``.
    Use exchange testnets (``sandbox=True``) before ever going live.
    """

    def __init__(self, exchange: str, symbol: str, sandbox: bool = True):
        import ccxt  # optional dependency

        prefix = exchange.upper()
        self.ex = getattr(ccxt, exchange)({
            "apiKey": os.environ[f"{prefix}_API_KEY"],
            "secret": os.environ[f"{prefix}_API_SECRET"],
            "enableRateLimit": True,
        })
        if sandbox:
            self.ex.set_sandbox_mode(True)
        self.ex.load_markets()
        self.symbol = symbol
        self.base, self.quote = symbol.split("/")

    def _balances(self) -> tuple[float, float]:
        bal = self.ex.fetch_balance()
        return float(bal["total"].get(self.base, 0.0)), float(bal["total"].get(self.quote, 0.0))

    @property
    def position(self) -> float:  # type: ignore[override]
        return self._balances()[0]

    def equity(self, price: float) -> float:
        base, quote = self._balances()
        return quote + base * price

    def rebalance(self, target_units: float, price: float) -> dict[str, Any] | None:
        delta = target_units - self.position
        amount = float(self.ex.amount_to_precision(self.symbol, abs(delta)))
        market = self.ex.market(self.symbol)
        min_amount = (market.get("limits", {}).get("amount", {}) or {}).get("min") or 0.0
        if amount <= 0 or amount < min_amount:
            return None
        order = self.ex.create_order(self.symbol, "market", "buy" if delta > 0 else "sell", amount)
        return {"side": order["side"], "qty": amount, "price": order.get("average") or price,
                "id": order["id"]}
