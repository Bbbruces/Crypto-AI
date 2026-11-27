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


class SimPerpVenue:
    """Cross-margined perpetual futures account (simulation).

    * signed positions (long / short) on USDC collateral, leverage = gross notional / equity
    * taker fee on the slipped fill price, like SimSpotVenue
    * funding accrued every bar on the notional held (pessimistic: both sides pay)
    * maintenance check against the bar's adverse extreme (low for longs, high for shorts):
      if equity would fall below maintenance_margin x gross notional the whole account is
      liquidated at the liquidation price, minus a liquidation fee; equity never goes below 0
    """

    name = "sim_perp"

    def __init__(self, collateral: float = 10_000.0, fee_bps: float = 5.0, slippage_bps: float = 5.0,
                 funding_rate_annual: float = 0.10, bars_per_year: int = 2190, funding_mode: str = "pessimistic",
                 maintenance_margin: float = 0.05, liquidation_fee: float = 0.01):
        self.cash = collateral          # collateral minus cost basis of open positions (can be < 0)
        self.units: dict[str, float] = {}
        self.fee = fee_bps / 1e4
        self.slippage = slippage_bps / 1e4
        self.funding_per_bar = funding_rate_annual / bars_per_year
        self.funding_mode = funding_mode
        self.mm = maintenance_margin
        self.liq_fee = liquidation_fee
        self.fees_paid = 0.0
        self.funding_paid = 0.0
        self.liquidations = 0
        self.trades = 0
        self.rejections: list[str] = []
        self._last: dict[str, float] = {}  # previous bar's closes

    def equity(self, prices: dict[str, float]) -> float:
        return max(0.0, self.cash + sum(u * prices[a] for a, u in self.units.items() if u and a in prices))

    def position(self, asset: str) -> float:
        return self.units.get(asset, 0.0)

    def gross_notional(self, prices: dict[str, float]) -> float:
        return sum(abs(u) * prices[a] for a, u in self.units.items() if u and a in prices)

    def accrue(self, prices: dict[str, float], lows: dict[str, float] | None = None,
               highs: dict[str, float] | None = None) -> list[dict[str, Any]]:
        """Called once per bar before any decision. Returns events (funding, liquidation)."""
        events: list[dict[str, Any]] = []
        lows, highs = lows or {}, highs or {}
        start = {a: self._last.get(a, prices[a]) for a in prices}
        self._last = dict(prices)
        # 1. liquidation check at the adverse extreme of the bar
        if any(self.units.values()):
            adverse = {a: (lows.get(a, prices[a]) if u > 0 else highs.get(a, prices[a]))
                       for a, u in self.units.items() if u and a in prices}
            eq_adv = self.cash + sum(self.units[a] * p for a, p in adverse.items())
            gross_adv = sum(abs(self.units[a]) * p for a, p in adverse.items())
            if eq_adv <= self.mm * gross_adv:
                # path from the previous close to the adverse extreme: equity minus maintenance
                # is linear in the move, so solve exactly for where it reaches zero
                eq0 = self.equity_at(start)
                g0 = eq0 - self.mm * self.gross_notional(start)
                gx = eq_adv - self.mm * gross_adv
                w = g0 / (g0 - gx) if g0 > gx else 0.0
                w = min(max(w, 0.0), 1.0)
                liq_prices = {a: start[a] + w * (adverse[a] - start[a]) for a in adverse}
                notional = sum(abs(self.units[a]) * p for a, p in liq_prices.items())
                eq_liq = self.cash + sum(self.units[a] * p for a, p in liq_prices.items())
                remaining = max(0.0, eq_liq - self.liq_fee * notional)
                events.append({"type": "liquidation", "equity_before": eq0, "equity_after": remaining,
                               "notional": notional, "prices": liq_prices})
                self.units = {}
                self.cash = remaining
                self.liquidations += 1
                return events
        # 2. funding on the notional held over the bar
        f = 0.0
        for a, u in self.units.items():
            if not u or a not in prices:
                continue
            notional = abs(u) * prices[a]
            if self.funding_mode == "pessimistic":
                f += notional * self.funding_per_bar
            else:  # signed: longs pay positive funding, shorts receive it
                f += u * prices[a] * self.funding_per_bar
        if f:
            self.cash -= f
            self.funding_paid += f
            events.append({"type": "funding", "amount": f})
        return events

    def equity_at(self, prices: dict[str, float]) -> float:
        return self.cash + sum(u * prices[a] for a, u in self.units.items() if u and a in prices)

    def rebalance(self, asset: str, target_units: float, price: float) -> dict[str, Any] | None:
        held = self.units.get(asset, 0.0)
        delta = target_units - held
        if abs(delta) * price < 1e-6:
            return None
        fill_price = price * (1 + self.slippage if delta > 0 else 1 - self.slippage)
        notional = delta * fill_price
        fee = abs(notional) * self.fee
        self.cash -= notional + fee
        self.units[asset] = target_units
        self.fees_paid += fee
        self.trades += 1
        return {"asset": asset, "side": "buy" if delta > 0 else "sell", "qty": abs(delta),
                "price": fill_price, "notional": abs(notional), "fee": fee, "mode": "paper_perp"}
