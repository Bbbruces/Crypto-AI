"""Risk Manager: deterministic final authority on exposure.

Volatility targeting per asset, leverage and long/short limits, gross exposure cap,
high-vol haircut, analyst reductions (never increases) and a portfolio drawdown
circuit breaker with cooldown. State is serialisable for crash recovery.
"""

from __future__ import annotations

import math

from .types import RiskDecision


class RiskManager:
    def __init__(self, bars_per_year: int, target_annual_vol: float = 0.4, max_leverage: float = 1.0,
                 allow_short: bool = False, max_drawdown: float = 0.25, cooldown_bars: int = 48,
                 vol_halflife: int = 48, high_vol_haircut: float = 0.5, max_gross: float | None = None):
        self.bpy = bars_per_year
        self.target_vol = target_annual_vol
        self.max_leverage = max_leverage
        self.allow_short = allow_short
        self.max_drawdown = max_drawdown
        self.cooldown_bars = cooldown_bars
        self.vol_alpha = 1 - math.exp(math.log(0.5) / vol_halflife)
        self.high_vol_haircut = high_vol_haircut
        self.max_gross = max_gross if max_gross is not None else max_leverage
        self.ewma_var: dict[str, float] = {}
        self.equity = 0.0
        self.peak_equity = 0.0
        self.cooldown = 0

    def observe(self, asset: str, bar_return: float) -> None:
        r2 = bar_return ** 2
        v = self.ewma_var.get(asset)
        self.ewma_var[asset] = r2 if v is None else (1 - self.vol_alpha) * v + self.vol_alpha * r2

    def observe_equity(self, equity: float) -> None:
        self.equity = equity
        self.peak_equity = max(self.peak_equity, equity)

    def realized_vol(self, asset: str) -> float:
        return math.sqrt(self.ewma_var.get(asset, 0.0) * self.bpy)

    def decide(self, timestamp: str, raw: dict[str, float], regimes: dict[str, str],
               advice_multiplier: float | None = None) -> RiskDecision:
        drawdown = 1 - self.equity / self.peak_equity if self.peak_equity > 0 else 0.0
        vols = {a: self.realized_vol(a) for a in raw}
        if self.cooldown > 0:
            self.cooldown -= 1
            why = [f"circuit breaker cooldown ({self.cooldown} bars left)"]
            return RiskDecision(timestamp, {a: 0.0 for a in raw}, {a: list(why) for a in raw},
                                True, drawdown, vols)
        if drawdown >= self.max_drawdown:
            self.cooldown = self.cooldown_bars
            self.peak_equity = self.equity  # reset the high-water mark after a stop-out
            why = [f"drawdown {drawdown:.1%} >= {self.max_drawdown:.0%}: flatten"]
            return RiskDecision(timestamp, {a: 0.0 for a in raw}, {a: list(why) for a in raw},
                                True, drawdown, vols)

        approved, reasons = {}, {}
        lo = -self.max_leverage if self.allow_short else 0.0
        for a, x in raw.items():
            why: list[str] = []
            scale = self.target_vol / vols[a] if vols[a] > 1e-9 else 0.0
            e = x * scale
            if regimes.get(a) == "high_vol":
                e *= self.high_vol_haircut
                why.append("high-vol haircut")
            if advice_multiplier is not None:
                mult = max(0.0, min(1.0, float(advice_multiplier)))  # analyst can only reduce risk
                e *= mult
                if mult < 1.0:
                    why.append(f"LLM analyst x{mult:.2f}")
            approved[a] = max(lo, min(self.max_leverage, e))
            reasons[a] = why
        gross = sum(abs(v) for v in approved.values())
        if gross > self.max_gross + 1e-12:
            k = self.max_gross / gross
            approved = {a: v * k for a, v in approved.items()}
            for a in reasons:
                reasons[a].append(f"gross exposure capped at {self.max_gross:.2f}")
        return RiskDecision(timestamp, approved, reasons, False, drawdown, vols)

    def state(self) -> dict:
        return {"ewma_var": dict(self.ewma_var), "equity": self.equity, "peak_equity": self.peak_equity,
                "cooldown": self.cooldown}

    def load_state(self, s: dict) -> None:
        self.ewma_var = dict(s.get("ewma_var", {}))
        self.equity = s.get("equity", 0.0)
        self.peak_equity = s.get("peak_equity", 0.0)
        self.cooldown = s.get("cooldown", 0)
