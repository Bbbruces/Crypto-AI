"""Execution Manager: turns approved exposures into orders on a venue."""

from __future__ import annotations

from .types import Fill
from .venue import Venue


class ExecutionManager:
    def __init__(self, rebalance_threshold: float = 0.15, max_gross: float | None = None,
                 gross_tolerance: float = 0.02, band_mode: str = "absolute", band_k: float = 2.0,
                 cost: float = 0.0015, vol_ref: float = 0.40):
        """No-trade band per asset (half-width h in units of equity weight):

        absolute  h = rebalance_threshold (default; frozen candidates use this)
        relative  h = rebalance_threshold x max(|target|, |current|)
        dynamic   h = band_k x (cost x w^2 (1-w)^2)^(1/3) x (vol / vol_ref)^(2/3), w = max(|target|, |current|)
                  Whalley & Wilmott (1997) asymptotic band for proportional costs (risk aversion
                  absorbed in band_k); the volatility term is a heuristic scaling: wider when the
                  asset is volatile (signals are noisier), narrower when it is calm.
        """
        if band_mode not in ("absolute", "relative", "dynamic"):
            raise ValueError(f"unknown band_mode {band_mode!r}")
        self.threshold = rebalance_threshold
        self.max_gross = max_gross
        self.gross_tolerance = gross_tolerance
        self.band_mode, self.band_k, self.cost, self.vol_ref = band_mode, band_k, cost, vol_ref

    def band(self, target: float, current: float, vol: float | None = None) -> float:
        if self.band_mode == "absolute":
            return self.threshold
        w = min(max(abs(target), abs(current)), 1.0)
        if self.band_mode == "relative":
            return self.threshold * w
        scale = (vol / self.vol_ref) ** (2 / 3) if vol and self.vol_ref > 0 else 1.0
        return self.band_k * (self.cost * w * w * (1 - w) ** 2) ** (1 / 3) * scale

    def execute(self, timestamp: str, approved: dict[str, float], prices: dict[str, float],
                venue: Venue, vols: dict[str, float] | None = None) -> tuple[list[Fill], list[str]]:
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
            if abs(target - cur) < self.band(target, cur, (vols or {}).get(asset)) and not must:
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
