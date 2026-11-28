"""Execution venues behind one interface.

SimSpotVenue  multi-asset paper venue (same fill/fee maths as the legacy PaperBroker)
BrokerVenue   adapter exposing an existing single-asset Broker (Paper / Solana) as a venue
"""

from __future__ import annotations

from typing import Any, Protocol

import numpy as np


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
        self.slippage_paid = 0.0        # cost of filling away from the mark price
        self.traded_notional = 0.0      # sum of |trade value| at the mark price (for turnover)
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
        self.slippage_paid += abs(delta) * price * self.slippage
        self.traded_notional += abs(delta) * price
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
                 maintenance_margin: float = 0.05, liquidation_fee: float = 0.01, funding_schedule=None):
        self.funding_schedule = funding_schedule  # historical funding (signed); falls back to the constant
        self._last_ts = None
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
               highs: dict[str, float] | None = None, timestamp=None) -> list[dict[str, Any]]:
        """Called once per bar before any decision. Returns events (funding, liquidation)."""
        prev_ts, self._last_ts = self._last_ts, timestamp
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
            hist = (self.funding_schedule.rate(a, prev_ts, timestamp)
                    if self.funding_schedule is not None and prev_ts is not None and timestamp is not None else None)
            if hist is not None:  # actual historical funding: longs pay positive rates, shorts receive them
                f += u * prices[a] * hist
            elif self.funding_mode == "pessimistic":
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


class JupiterPerpVenue:
    """Simulation of Jupiter Perps JLP markets (SOL, ETH, BTC), per the official docs (Nov 2026):

    * isolated margin: one position per asset/side; the account's equity is split over open
      positions in proportion to their notional
    * open/close fee 6 bps + linear price impact ceil(size / scalar) bps (SOL ~$375k, ETH ~$750k,
      BTC ~$1.5M per bp); the additive impact (minute-level imbalance) is not modelled
    * hourly borrow fee on the full position size, paid by longs AND shorts (utilisation based;
      modelled as a constant annual rate unless a schedule is given)
    * maintenance: position equity must exceed size/500 (+ close fee); a liquidated position
      loses ALL of its collateral
    * execution at the oracle price (no order-book slippage); keeper delay as optional slippage
    """

    name = "sim_jupiter_perps"
    IMPACT_USD_PER_BP = {"SOL": 375_000.0, "ETH": 750_000.0, "BTC": 1_500_000.0}

    def __init__(self, collateral: float = 10_000.0, base_fee_bps: float = 6.0, borrow_rate_annual: float = 0.14,
                 bars_per_year: int = 2190, max_leverage: float = 250.0, protocol_max_leverage: float = 500.0,
                 keeper_slippage_bps: float = 0.0, borrow_schedule=None):
        self.free = collateral                  # collateral not posted to a position
        self.pos: dict[str, dict[str, float]] = {}  # asset -> {units, entry, collateral, borrow}
        self.base_fee = base_fee_bps / 1e4
        self.borrow_per_bar = borrow_rate_annual / bars_per_year
        self.borrow_schedule = borrow_schedule
        self.max_leverage = max_leverage
        self.mm = 1 / protocol_max_leverage
        self.slip = keeper_slippage_bps / 1e4
        self.fees_paid = self.funding_paid = 0.0
        self.trades = self.liquidations = 0
        self.rejections: list[str] = []
        self._last_ts = None
        self._prices: dict[str, float] = {}  # latest marks seen in accrue()

    # ---- accounting ---------------------------------------------------------------------
    def _impact_bps(self, asset: str, size_usd: float) -> float:
        scalar = next((v for k, v in self.IMPACT_USD_PER_BP.items() if asset.upper().startswith(k)), 375_000.0)
        return float(np.ceil(size_usd / scalar)) if size_usd > 0 else 0.0

    def _close_fee(self, asset: str, size_usd: float) -> float:
        return size_usd * (self.base_fee + self._impact_bps(asset, size_usd) / 1e4)

    def _pos_equity(self, asset: str, price: float) -> float:
        p = self.pos[asset]
        return p["collateral"] + p["units"] * (price - p["entry"]) - p["borrow"]

    def equity(self, prices: dict[str, float]) -> float:
        return max(0.0, self.free + sum(self._pos_equity(a, prices[a]) for a in self.pos if a in prices))

    def position(self, asset: str) -> float:
        return self.pos[asset]["units"] if asset in self.pos else 0.0

    # ---- per bar: borrow fees and liquidations ------------------------------------------------
    def accrue(self, prices, lows=None, highs=None, timestamp=None) -> list[dict[str, Any]]:
        lows, highs = lows or {}, highs or {}
        self._prices.update(prices)
        events = []
        for a in list(self.pos):
            if a not in prices:
                continue
            p = self.pos[a]
            size = abs(p["units"]) * prices[a]
            rate = self.borrow_per_bar
            if self.borrow_schedule is not None and self._last_ts is not None and timestamp is not None:
                r = self.borrow_schedule.rate(a, self._last_ts, timestamp)
                rate = abs(r) if r is not None else rate
            fee = size * rate
            p["borrow"] += fee
            self.funding_paid += fee
            adverse = lows.get(a, prices[a]) if p["units"] > 0 else highs.get(a, prices[a])
            adv_size = abs(p["units"]) * adverse
            if self._pos_equity(a, adverse) <= adv_size * self.mm + self._close_fee(a, adv_size):
                events.append({"type": "liquidation", "asset": a, "collateral_lost": p["collateral"],
                               "equity_before": self.equity(prices), "notional": adv_size})
                del self.pos[a]
                self.liquidations += 1
                events[-1]["equity_after"] = self.equity(prices)
        self._last_ts = timestamp
        return events

    # ---- trading -----------------------------------------------------------------------------
    def _close(self, asset: str, price: float) -> float:
        p = self.pos.pop(asset)
        size = abs(p["units"]) * price
        fee = self._close_fee(asset, size)
        fill = price * (1 - self.slip if p["units"] > 0 else 1 + self.slip)
        proceeds = p["collateral"] + p["units"] * (fill - p["entry"]) - p["borrow"] - fee
        self.free += proceeds
        self.fees_paid += fee
        return size

    def _redistribute(self, prices: dict[str, float]) -> None:
        """Spread all equity over the open positions in proportion to their size (collateral
        deposits/withdrawals carry no base fee on Jupiter), so no position is left thin."""
        if not self.pos:
            return
        total = self.equity(prices)
        gross = sum(abs(p["units"]) * prices[a] for a, p in self.pos.items())
        for a, p in self.pos.items():
            share = total * abs(p["units"]) * prices[a] / gross
            upnl = p["units"] * (prices[a] - p["entry"])
            p["collateral"] = share - upnl + p["borrow"]
        self.free = 0.0

    def rebalance(self, asset: str, target_units: float, price: float) -> dict[str, Any] | None:
        held = self.position(asset)
        if abs(target_units - held) * price < 1e-6:
            return None
        prices_now = {a: self._prices.get(a, self.pos[a]["entry"]) for a in self.pos}
        prices_now[asset] = price
        self._prices[asset] = price
        equity_before = self.equity(prices_now)
        traded = 0.0
        same_side = asset in self.pos and target_units * self.pos[asset]["units"] > 0
        if same_side:
            # increase / decrease the existing position: fee on the size change only; borrow
            # fees due are settled from collateral (Jupiter settles them on every modification)
            p = self.pos[asset]
            d_units = target_units - p["units"]
            d_size = abs(d_units) * price
            fee = d_size * (self.base_fee + self._impact_bps(asset, d_size) / 1e4)
            if abs(target_units) < abs(p["units"]):      # partial close realises PnL on the closed part
                p["collateral"] += (abs(d_units) / abs(p["units"])) * p["units"] * (price - p["entry"])
            else:                                         # increase: new average entry
                p["entry"] = (p["entry"] * p["units"] + price * d_units) / target_units
            p["units"] = target_units
            p["collateral"] -= fee + p["borrow"]
            p["borrow"] = 0.0
            self.fees_paid += fee
            traded = d_size
            self._redistribute(prices_now)
        else:
            if asset in self.pos:  # flip or full close: close the position (fees on its full size)
                traded += self._close(asset, price)
            if abs(target_units) * price > 1e-6:
                size = abs(target_units) * price
                self._redistribute(prices_now)          # pool all equity first ...
                total = self.equity(prices_now)
                gross_after = size + sum(abs(q["units"]) * prices_now[a] for a, q in self.pos.items())
                collateral = total * size / gross_after  # ... then give the new position its share
                for a, q in self.pos.items():             # shrink the others' collateral accordingly
                    q["collateral"] -= (self._pos_equity(a, prices_now[a]) - total * abs(q["units"]) * prices_now[a] / gross_after)
                self.free = collateral
                if collateral <= 0 or size / collateral > self.max_leverage:
                    self.rejections.append(f"{asset}: leverage {size / max(collateral, 1e-9):.0f}x above {self.max_leverage:.0f}x")
                    return None
                fee = size * (self.base_fee + self._impact_bps(asset, size) / 1e4)
                fill = price * (1 + self.slip if target_units > 0 else 1 - self.slip)
                self.free = 0.0
                self.pos[asset] = {"units": target_units, "entry": fill, "collateral": collateral - fee, "borrow": 0.0}
                self.fees_paid += fee
                traded += size
        self.trades += 1
        delta = target_units - held
        return {"asset": asset, "side": "buy" if delta > 0 else "sell", "qty": abs(delta), "price": price,
                "notional": traded, "fee": 0.0, "mode": "paper_jupiter", "equity_before": equity_before}
