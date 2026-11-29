"""The single decision engine: portfolio -> risk -> execution, one bar at a time.

Backtest, paper, dry-run and live all call ``Engine.step`` with the same inputs; only
the venue differs. Signals come from a SignalBook (full-history, causal).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from ..config import Config, bars_per_year
from .execution import ExecutionManager
from .portfolio import PortfolioManager, RobustPortfolioManager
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
    events: list[dict[str, Any]] = field(default_factory=list)

    @property
    def gross_exposure(self) -> float:
        return sum(abs(v) for v in self.exposures.values())


class Engine:
    def __init__(self, cfg: Config, venue: Venue, weighting: str | None = None):
        r, p, pp = cfg.risk, cfg.portfolio, cfg.perps
        self.venue = venue
        weighting = weighting or p.weighting
        if weighting == "ensemble":
            from .portfolio import EnsemblePortfolioManager
            self.portfolio = EnsemblePortfolioManager(p.ensemble, bars_per_year(cfg.market.timeframe))
        elif weighting == "robust":
            self.portfolio = RobustPortfolioManager(bars_per_year=bars_per_year(cfg.market.timeframe),
                                                    long_only=not (r.allow_short or pp.enabled),
                                                    cost_bps=(pp.taker_fee_bps + pp.slippage_bps) if pp.enabled
                                                    else cfg.execution.fee_bps + cfg.execution.slippage_bps)
        else:
            self.portfolio = PortfolioManager(p.perf_halflife, p.min_weight, p.regime_tilt, weighting)
        if pp.enabled:
            if pp.leverage > pp.max_leverage:
                raise ValueError(f"perps.leverage {pp.leverage} exceeds the ceiling {pp.max_leverage}")
            self.risk = RiskManager(bars_per_year(cfg.market.timeframe), r.target_annual_vol, pp.leverage,
                                    True, r.max_drawdown, r.cooldown_bars, high_vol_haircut=r.high_vol_haircut,
                                    maintenance_margin=pp.maintenance_margin,
                                    min_liq_distance_vol=pp.min_liq_distance_vol, halt_drawdown=r.halt_drawdown)
        else:
            self.risk = RiskManager(bars_per_year(cfg.market.timeframe), r.target_annual_vol, r.max_leverage,
                                    r.allow_short, r.max_drawdown, r.cooldown_bars,
                                    high_vol_haircut=r.high_vol_haircut, halt_drawdown=r.halt_drawdown)
        cost = ((pp.taker_fee_bps + pp.slippage_bps) if pp.enabled
                else cfg.execution.fee_bps + cfg.execution.slippage_bps) / 1e4
        self.execution = ExecutionManager(r.rebalance_threshold, max_gross=self.risk.max_gross,
                                          gross_tolerance=r.gross_drift_tolerance, band_mode=r.band_mode,
                                          band_k=r.band_k, cost=cost, vol_ref=r.target_annual_vol)
        # last known price per asset: a held asset without a bar (data gap, oracle outage) is
        # marked at its last price instead of being dropped from equity (which showed up as a
        # phantom loss and tripped the hard stop). Past information only; no trading in it.
        self.last_marks: dict[str, float] = {}
        self.intrabar_stops = r.intrabar_stops
        self.forced_exit_slip = r.forced_exit_slippage_bps / 1e4

    def _intrabar_stops(self, path, timestamp) -> list[dict[str, Any]]:
        """Walk the sub-bars of the bar that just closed (in time order). On each sub-bar every held
        asset is marked at its ADVERSE extreme (low for longs, high for shorts) at the same time,
        which is conservative. If a drawdown stop fires, everything is closed at those prices
        worsened by the forced-exit slippage. Runs after the venue's own liquidation check, so
        a liquidation within the bar always takes precedence (also conservative)."""
        for j, sub in enumerate(path):
            held = {a: self.venue.position(a) for a in sub if self.venue.position(a) != 0}
            if not held:
                return []
            adverse = {a: (sub[a][0] if u > 0 else sub[a][1]) for a, u in held.items()}
            marks = {**self.last_marks, **adverse}
            eq = self.venue.equity(marks)
            why = self.risk.intrabar_check(eq)
            if why:
                for a, u in held.items():
                    px = adverse[a] * (1 - self.forced_exit_slip if u > 0 else 1 + self.forced_exit_slip)
                    self.venue.rebalance(a, 0.0, px)
                return [{"type": "intrabar_stop", "reason": why, "sub_bar": j, "equity_mark": eq,
                         "equity_after": self.venue.equity(marks), "timestamp": str(timestamp)}]
        return []

    def _marks(self, prices: dict[str, float]) -> dict[str, float]:
        self.last_marks.update(prices)
        stale = {a: px for a, px in self.last_marks.items() if a not in prices and self.venue.position(a) != 0}
        return {**stale, **prices}

    def step(self, timestamp: str, prices: dict[str, float], bar_returns: dict[str, float],
             signals: dict[str, dict[str, float]], regimes: dict[str, str],
             affinities: dict[str, dict[str, float]],
             advisor: Callable[[TargetPortfolio], float | None] | None = None,
             trade: bool = True, lows: dict[str, float] | None = None,
             highs: dict[str, float] | None = None,
             path: list[dict[str, tuple[float, float]]] | None = None) -> StepResult:
        # 0. venue housekeeping for the bar that just closed (perps: liquidation check, funding)
        events = self.venue.accrue(prices, lows, highs, timestamp=timestamp) if hasattr(self.venue, "accrue") else []
        # 0b. opt-in intrabar stops on sub-bars (path = [{asset: (low, high)}, ...] in time order)
        if self.intrabar_stops and path:
            events += self._intrabar_stops(path, timestamp)
        # 1. observe the bar that just closed
        for a, r in bar_returns.items():
            self.risk.observe(a, r)
        marks = self._marks(prices)
        self.risk.observe_equity(self.venue.equity(marks))
        # 2. portfolio: combine agent signals per asset
        if hasattr(self.portfolio, "begin_bar"):
            self.portfolio.begin_bar(timestamp, bar_returns, signals)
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
        fills, rejected = (self.execution.execute(str(timestamp), decision.approved, marks, self.venue,
                                                   vols=decision.realized_vol)
                           if trade else ([], []))
        equity = self.venue.equity(marks)
        exposures = {a: (self.venue.position(a) * marks[a] / equity if equity else 0.0) for a in marks}
        return StepResult(str(timestamp), prices, target, decision, fills, rejected, equity, exposures, events)

    def state(self) -> dict[str, Any]:
        return {"risk": self.risk.state(), "portfolio": self.portfolio.state(), "last_marks": dict(self.last_marks)}
