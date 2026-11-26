"""Risk agent: has the final say on position size.

Applies volatility targeting, leverage and long-only limits, a regime-based
haircut, any reduction requested by the LLM analyst, and a drawdown circuit
breaker. Topic flow: allocation (+ advice) -> target.
"""

from __future__ import annotations

import math

from .base import Agent, Message, MessageBus


class RiskAgent(Agent):
    name = "risk"
    subscribes = ("allocation",)

    def __init__(self, bus: MessageBus, bars_per_year: int, target_annual_vol: float = 0.4,
                 max_leverage: float = 1.0, allow_short: bool = False, max_drawdown: float = 0.25,
                 cooldown_bars: int = 48, vol_halflife: int = 48, high_vol_haircut: float = 0.5):
        self.bars_per_year = bars_per_year
        self.target_vol = target_annual_vol
        self.max_leverage = max_leverage
        self.allow_short = allow_short
        self.max_drawdown = max_drawdown
        self.cooldown_bars = cooldown_bars
        self.vol_alpha = 1 - math.exp(math.log(0.5) / vol_halflife)
        self.high_vol_haircut = high_vol_haircut
        self.ewma_var: float | None = None
        self.peak_equity = 0.0
        self.cooldown = 0
        self.equity = 0.0
        super().__init__(bus)

    def observe(self, bar_return: float, equity: float) -> None:
        r2 = bar_return ** 2
        self.ewma_var = r2 if self.ewma_var is None else (1 - self.vol_alpha) * self.ewma_var + self.vol_alpha * r2
        self.equity = equity
        self.peak_equity = max(self.peak_equity, equity)

    def handle(self, msg: Message) -> None:
        p = msg.payload
        equity = self.equity
        drawdown = 1 - equity / self.peak_equity if self.peak_equity > 0 else 0.0
        reasons: list[str] = []

        if self.cooldown > 0:
            self.cooldown -= 1
            reasons.append(f"circuit breaker cooldown ({self.cooldown} bars left)")
            self.emit("target", {"exposure": 0.0, "reasons": reasons, "drawdown": drawdown}, msg.timestamp)
            return
        if drawdown >= self.max_drawdown:
            self.cooldown = self.cooldown_bars
            self.peak_equity = equity  # reset the high-water mark after a stop-out
            reasons.append(f"drawdown {drawdown:.1%} >= {self.max_drawdown:.0%}: flatten")
            self.emit("target", {"exposure": 0.0, "reasons": reasons, "drawdown": drawdown}, msg.timestamp)
            return

        realized = math.sqrt((self.ewma_var or 0.0) * self.bars_per_year)
        scale = self.target_vol / realized if realized > 1e-9 else 0.0
        exposure = p["raw_exposure"] * scale
        if p.get("regime") == "high_vol":
            exposure *= self.high_vol_haircut
            reasons.append("high-vol haircut")

        advice = self.bus.collect("advice").get("llm_analyst")
        if advice is not None:
            mult = float(advice.payload.get("exposure_multiplier", 1.0))
            exposure *= max(0.0, min(1.0, mult))  # the LLM can only reduce risk
            if mult < 1.0:
                reasons.append(f"LLM analyst x{mult:.2f}")

        lo = -self.max_leverage if self.allow_short else 0.0
        exposure = max(lo, min(self.max_leverage, exposure))
        self.emit("target", {"exposure": exposure, "realized_vol": realized,
                             "drawdown": drawdown, "reasons": reasons}, msg.timestamp)
