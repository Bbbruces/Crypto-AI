"""Execution venues behind one interface.

SimSpotVenue  multi-asset paper venue (same fill/fee maths as the legacy PaperBroker)
BrokerVenue   adapter exposing an existing single-asset Broker (Paper / Solana) as a venue
"""

from __future__ import annotations

from typing import Any, Protocol


class Venue(Protocol):
    trades: int
    rejections: list[str]

    def equity(self, prices: dict[str, float]) -> float: ...

    def position(self, asset: str) -> float: ...

    def rebalance(self, asset: str, target_units: float, price: float) -> dict[str, Any] | None: ...


class SimSpotVenue:
    """Spot: no borrowing (cash never below zero) and no short positions. Buys larger than
    the available cash are partially filled; shorts belong on a perpetuals venue."""

    name = "sim_spot"

    def __init__(self, cash: float = 10_000.0, fee_bps: float = 10.0, slippage_bps: float = 5.0):
        self.cash = cash
        self.units: dict[str, float] = {}
        self.fee = fee_bps / 1e4
        self.slippage = slippage_bps / 1e4
        self.fees_paid = 0.0
        self.trades = 0
        self.rejections: list[str] = []

    def equity(self, prices: dict[str, float]) -> float:
        return self.cash + sum(u * prices[a] for a, u in self.units.items() if u and a in prices)

    def position(self, asset: str) -> float:
        return self.units.get(asset, 0.0)

    def rebalance(self, asset: str, target_units: float, price: float) -> dict[str, Any] | None:
        if target_units < 0:
            self.rejections.append(f"{asset}: short not possible on spot")
            target_units = 0.0
        held = self.units.get(asset, 0.0)
        delta = target_units - held
        if abs(delta) * price < 1e-6:
            return None
        fill_price = price * (1 + self.slippage if delta > 0 else 1 - self.slippage)
        partial = False
        if delta > 0:
            affordable = max(self.cash, 0.0) / (fill_price * (1 + self.fee))
            if affordable < delta:
                if affordable * price < 1e-6:
                    self.rejections.append(f"{asset}: insufficient cash")
                    return None
                delta, partial = affordable, True
        notional = delta * fill_price
        fee = abs(notional) * self.fee
        self.cash -= notional + fee
        self.units[asset] = held + delta
        self.fees_paid += fee
        self.trades += 1
        return {"asset": asset, "side": "buy" if delta > 0 else "sell", "qty": abs(delta),
                "price": fill_price, "notional": abs(notional), "fee": fee, "mode": "paper",
                "partial": partial}


class BrokerVenue:
    """Wraps a legacy single-asset Broker so the engine can drive it."""

    def __init__(self, broker, asset: str):
        self.broker = broker
        self.asset = asset
        self.name = type(broker).__name__

    @property
    def trades(self) -> int:
        return getattr(self.broker, "trades", 0)

    @property
    def fees_paid(self) -> float:
        return getattr(self.broker, "fees_paid", 0.0)

    @property
    def rejections(self) -> list[str]:
        return getattr(self.broker, "rejections", [])

    def equity(self, prices: dict[str, float]) -> float:
        return self.broker.equity(prices[self.asset])

    def position(self, asset: str) -> float:
        return self.broker.position if asset == self.asset else 0.0

    def rebalance(self, asset: str, target_units: float, price: float) -> dict[str, Any] | None:
        if asset != self.asset:
            raise ValueError(f"{self.name} only trades {self.asset}")
        fill = self.broker.rebalance(target_units, price)
        if fill is not None:
            fill = {"asset": asset, **fill}
        return fill
