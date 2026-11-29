"""Phase D cost model (research only; research_log/fase_d_protocol.md).

Per order on asset i:  cost = |order| x (fee + half_spread + k x sigma_day x sqrt(|order| / ADV))
* fee: taker fee of the venue leg (perp 5 bps, spot 10 bps on the Binance proxy)
* half_spread: 2 bps
* square-root market impact (Almgren et al. 2005; Toth et al. 2011), k = 1, sigma_day = trailing
  daily return volatility of the asset, ADV = trailing 30-day median daily quote volume
* every order is capped at ``adv_cap`` x ADV (2%); the cut part is not executed and counted
All inputs must be known before the order (caller passes trailing, shifted estimates).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, asdict


@dataclass(frozen=True)
class CostModel:
    fee_bps: float = 5.0          # perp taker (Binance proxy)
    spot_fee_bps: float = 10.0    # spot taker (cash-and-carry spot leg)
    half_spread_bps: float = 2.0
    impact_k: float = 1.0
    adv_cap: float = 0.02

    def describe(self) -> dict:
        return {**asdict(self), "formula": "fee + half_spread + k*sigma_day*sqrt(order/ADV); order <= adv_cap*ADV"}

    def cap(self, order_notional: float, adv: float) -> tuple[float, bool]:
        """Signed order capped at adv_cap x ADV. Unknown/zero ADV: no trade (capped to 0)."""
        if not adv or adv <= 0 or not math.isfinite(adv):
            return 0.0, order_notional != 0.0
        limit = self.adv_cap * adv
        if abs(order_notional) <= limit:
            return order_notional, False
        return math.copysign(limit, order_notional), True

    def cost(self, order_notional: float, adv: float, sigma_day: float, spot: bool = False) -> float:
        """Dollar cost of one (already capped) order."""
        n = abs(order_notional)
        if n == 0:
            return 0.0
        fee = (self.spot_fee_bps if spot else self.fee_bps) / 1e4
        impact = self.impact_k * (sigma_day if math.isfinite(sigma_day) else 0.0) * math.sqrt(n / adv) if adv > 0 else 0.0
        return n * (fee + self.half_spread_bps / 1e4 + impact)
