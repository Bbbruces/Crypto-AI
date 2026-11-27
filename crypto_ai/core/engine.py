"""The single decision engine: portfolio -> risk -> execution, one bar at a time.

Backtest, paper, dry-run and live all call ``Engine.step`` with the same inputs; only
the venue differs. Signals come from a SignalBook (full-history, causal).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from ..config import Config, bars_per_year
from .execution import ExecutionManager
from .portfolio import PortfolioManager
from .risk import RiskManager
from .types import Fill, RiskDecision, TargetPortfolio
from .venue import Venue


@dataclass
class StepResult:
    timestamp: str
    prices: dict[str, float]
    target: TargetPortfolio
    decision: RiskDecision
    fills: list[Fill] = field(default_factory=list)
    rejected: list[str] = field(default_factory=list)
    equity: float = 0.0
    exposures: dict[str, float] = field(default_factory=dict)

    @property
    def gross_exposure(self) -> float:
        return sum(abs(v) for v in self.exposures.values())


class Engine:
    def __init__(self, cfg: Config, venue: Venue, weighting: str | None = None):
        r, p = cfg.risk, cfg.portfolio
        self.venue = venue
        self.portfolio = PortfolioManager(p.perf_halflife, p.min_weight, p.regime_tilt, weighting or p.weighting)
        self.risk = RiskManager(bars_per_year(cfg.market.timeframe), r.target_annual_vol, r.max_leverage,
                                r.allow_short, r.max_drawdown, r.cooldown_bars,
                                high_vol_haircut=r.high_vol_haircut)
        self.execution = ExecutionManager(r.rebalance_threshold, max_gross=self.risk.max_gross,
                                          gross_tolerance=r.gross_drift_tolerance)

    def step(self, timestamp: str, prices: dict[str, float], bar_returns: dict[str, float],
             signals: dict[str, dict[str, float]], regimes: dict[str, str],
             affinities: dict[str, dict[str, float]],
             advisor: Callable[[TargetPortfolio], float | None] | None = None,
             trade: bool = True) -> StepResult:
        # 1. observe the bar that just closed
        for a, r in bar_returns.items():
            self.risk.observe(a, r)
        self.risk.observe_equity(self.venue.equity(prices))
        # 2. portfolio: combine agent signals per asset
        target = TargetPortfolio(str(timestamp), {})
        for a in prices:
            exp, w = self.portfolio.combine(a, signals.get(a, {}), affinities, regimes.get(a, "range"),
                                            bar_returns.get(a, 0.0))
            target.exposures[a] = exp
            target.weights = w
            target.contributions[a] = dict(signals.get(a, {}))
        # 3. optional analyst review (can only reduce, enforced by the risk manager)
        advice = advisor(target) if advisor else None
        # 4. risk: final authority
        decision = self.risk.decide(str(timestamp), target.exposures, regimes, advice)
        # 5. execution
        fills, rejected = (self.execution.execute(str(timestamp), decision.approved, prices, self.venue)
                           if trade else ([], []))
        equity = self.venue.equity(prices)
        exposures = {a: (self.venue.position(a) * prices[a] / equity if equity else 0.0) for a in prices}
        return StepResult(str(timestamp), prices, target, decision, fills, rejected, equity, exposures)

    def state(self) -> dict[str, Any]:
        return {"risk": self.risk.state(), "portfolio": self.portfolio.state()}
