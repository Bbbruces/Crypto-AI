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
                 vol_halflife: int = 48, high_vol_haircut: float = 0.5, max_gross: float | None = None,
                 maintenance_margin: float | None = None, min_liq_distance_vol: float = 3.0,
                 halt_drawdown: float = 1.0):
        self.bpy = bars_per_year
        self.target_vol = target_annual_vol
        self.max_leverage = max_leverage
        self.allow_short = allow_short
        self.max_drawdown = max_drawdown
        self.cooldown_bars = cooldown_bars
        self.vol_alpha = 1 - math.exp(math.log(0.5) / vol_halflife)
        self.high_vol_haircut = high_vol_haircut
        self.max_gross = max_gross if max_gross is not None else max_leverage
        # perps: keep the liquidation price at least `min_liq_distance_vol` daily st.devs away
        self.mm = maintenance_margin
        self.min_liq_distance_vol = min_liq_distance_vol
        self.leverage_cap = max_leverage  # can be lowered at runtime (evidence ladder)
        self.halt_drawdown = halt_drawdown
        self.all_time_high = 0.0
        self.halted = False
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
        self.all_time_high = max(self.all_time_high, equity)

    def realized_vol(self, asset: str) -> float:
        return math.sqrt(self.ewma_var.get(asset, 0.0) * self.bpy)

    def decide(self, timestamp: str, raw: dict[str, float], regimes: dict[str, str],
               advice_multiplier: float | None = None) -> RiskDecision:
        drawdown = 1 - self.equity / self.peak_equity if self.peak_equity > 0 else 0.0
        vols = {a: self.realized_vol(a) for a in raw}
        account_dd = 1 - self.equity / self.all_time_high if self.all_time_high > 0 else 0.0
        if not self.halted and account_dd >= self.halt_drawdown:
            self.halted = True
        if self.halted:
            why = [f"HARD STOP: account drawdown {account_dd:.1%} >= {self.halt_drawdown:.0%} "
                   "from all-time high; manual reset required"]
            return RiskDecision(timestamp, {a: 0.0 for a in raw}, {a: list(why) for a in raw},
                                True, account_dd, vols)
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
        cap = min(self.max_leverage, self.leverage_cap)
        lo = -cap if self.allow_short else 0.0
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
            approved[a] = max(lo, min(cap, e))
            reasons[a] = why
        gross_cap = min(self.max_gross, cap)
        gross = sum(abs(v) for v in approved.values())
        if self.mm is not None and gross > 0:
            # uniform adverse move that liquidates at gross leverage G: (1 - mm G) / (G (1 - mm));
            # require it to be >= k daily st.devs  =>  G <= 1 / (k sd (1 - mm) + mm)
            sd = sum(abs(approved[a]) * vols[a] for a in approved) / gross / math.sqrt(365)
            liq_cap = 1 / (self.min_liq_distance_vol * sd * (1 - self.mm) + self.mm)
            if liq_cap < gross_cap:
                gross_cap = liq_cap
                tag = f"liquidation buffer: gross <= {liq_cap:.2f}x"
            else:
                tag = None
        else:
            tag = None
        if gross > gross_cap + 1e-12:
            k = gross_cap / gross
            approved = {a: v * k for a, v in approved.items()}
            for a in reasons:
                reasons[a].append(tag or f"gross exposure capped at {gross_cap:.2f}")
        return RiskDecision(timestamp, approved, reasons, False, drawdown, vols)

    def intrabar_check(self, equity: float) -> str | None:
        """Same stop rules as ``decide``, evaluated on an intrabar equity mark (opt-in intrabar
        stops). Returns "halt" or "breaker" when a stop fires (state updated as in ``decide``),
        None otherwise. Peaks are NOT raised by intrabar marks (conservative)."""
        if self.halted or self.cooldown > 0:
            return None
        account_dd = 1 - equity / self.all_time_high if self.all_time_high > 0 else 0.0
        if account_dd >= self.halt_drawdown:
            self.halted = True
            self.equity = equity
            return "halt"
        dd = 1 - equity / self.peak_equity if self.peak_equity > 0 else 0.0
        if dd >= self.max_drawdown:
            # +1 because decide() at this bar's close consumes one cooldown bar
            self.cooldown = self.cooldown_bars + 1
            self.peak_equity = equity
            self.equity = equity
            return "breaker"
        return None

    def reset_halt(self) -> None:
        """Human decision only: re-arm trading after a hard stop (the all-time high is kept)."""
        self.halted = False
        self.all_time_high = self.equity

    def state(self) -> dict:
        return {"ewma_var": dict(self.ewma_var), "equity": self.equity, "peak_equity": self.peak_equity,
                "cooldown": self.cooldown, "leverage_cap": self.leverage_cap,
                "all_time_high": self.all_time_high, "halted": self.halted}

    def load_state(self, s: dict) -> None:
        self.ewma_var = dict(s.get("ewma_var", {}))
        self.equity = s.get("equity", 0.0)
        self.peak_equity = s.get("peak_equity", 0.0)
        self.cooldown = s.get("cooldown", 0)
        self.leverage_cap = s.get("leverage_cap", self.leverage_cap)
        self.all_time_high = s.get("all_time_high", self.all_time_high)
        self.halted = s.get("halted", self.halted)
