"""Execution Manager: turns approved exposures into orders on a venue."""

from __future__ import annotations

from .types import Fill
from .venue import Venue


class ExecutionManager:
    def __init__(self, rebalance_threshold: float = 0.15, max_gross: float | None = None,
                 gross_tolerance: float = 0.02):
        self.threshold = rebalance_threshold
        self.max_gross = max_gross
        self.gross_tolerance = gross_tolerance

    def execute(self, timestamp: str, approved: dict[str, float], prices: dict[str, float],
                venue: Venue) -> tuple[list[Fill], list[str]]:
        equity = venue.equity(prices)
        fills: list[Fill] = []
        rejected: list[str] = []
        if equity <= 0:
            return fills, rejected
        current = {a: venue.position(a) * prices[a] / equity for a in approved if prices.get(a, 0) > 0}
        gross = sum(abs(v) for v in current.values())
        over_gross = self.max_gross is not None and gross > self.max_gross * (1 + self.gross_tolerance)
        # sells before buys, so freed cash can fund the purchases
        order = sorted(current, key=lambda a: abs(approved[a]) - abs(current[a]))
        for asset in order:
            target, price, cur = approved[asset], prices[asset], current[asset]
            # always allow going flat and shrinking a portfolio that drifted above its gross
            # limit; otherwise skip small rebalances to save costs
            must = (target == 0.0 and cur != 0.0) or (over_gross and abs(cur) > abs(target))
            if abs(target - cur) < self.threshold and not must:
                continue
            n_before = len(venue.rejections)
            f = venue.rebalance(asset, target * equity / price, price)
            if f:
                fills.append(Fill(timestamp, asset, f["side"], f["qty"], f["price"],
                                  f.get("notional", f["qty"] * f["price"]), f.get("fee", 0.0),
                                  getattr(venue, "name", "venue"),
                                  {k: v for k, v in f.items() if k not in
                                   ("asset", "side", "qty", "price", "notional", "fee")}))
            elif len(venue.rejections) > n_before:
                rejected.append(f"{asset}: {venue.rejections[-1]}")
        return fills, rejected
