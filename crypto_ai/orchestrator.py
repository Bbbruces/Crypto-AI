"""Wires the agent network together and runs one decision cycle per closed bar.

    bar ──► signal agents (one per strategy) ──┐
        └─► regime agent ──────────────────────┤
                                               ▼
    combine ─────────────────────────────► portfolio agent ──► allocation
                                                                  │
                              LLM analyst (optional) ◄────────────┤
                                       │ advice                   ▼
                                       └──────────────────► risk agent ──► target
                                                                              │
                                                     execution agent ◄────────┘ ──► fill
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from .agents import (ExecutionAgent, LLMAnalystAgent, Message, MessageBus, NotifierAgent, PortfolioAgent,
                     RegimeAgent, RiskAgent, SignalAgent)
from .config import Config, bars_per_year
from .execution import Broker, PaperBroker
from .strategies import build_strategies


class Orchestrator:
    def __init__(self, cfg: Config, broker: Broker | None = None,
                 journal_path: Path | None = None, llm_client: Any | None = None,
                 notifier: Any | None = None):
        self.cfg = cfg
        self.bus = MessageBus(journal_path=journal_path)
        self.broker = broker or PaperBroker(cfg.execution.initial_cash, cfg.execution.fee_bps,
                                            cfg.execution.slippage_bps)
        specs: list = list(cfg.strategies.enabled)
        weighting = cfg.portfolio.weighting
        if cfg.strategies.champion_file:
            champ = json.loads(Path(cfg.strategies.champion_file).read_text())
            specs, weighting = champ["strategies"], champ.get("weighting", weighting)
        self.strategies = build_strategies(specs)
        self.signal_agents = [SignalAgent(self.bus, s, cfg.strategies.lookback_window)
                              for s in self.strategies]
        self.regime = RegimeAgent(self.bus)
        self.portfolio = PortfolioAgent(self.bus, cfg.portfolio.perf_halflife,
                                        cfg.portfolio.min_weight, cfg.portfolio.regime_tilt, weighting)
        # The analyst subscribes to "allocation" before the risk agent, so fresh
        # advice is available when the risk agent sizes the same bar.
        self.llm: LLMAnalystAgent | None = None
        if cfg.llm.enabled:
            self.llm = LLMAnalystAgent(self.bus, cfg.llm.model, cfg.llm.effort,
                                       cfg.llm.interval_bars, client=llm_client)
            self.llm.history_provider = lambda: self._history
        r = cfg.risk
        self.risk = RiskAgent(self.bus, bars_per_year(cfg.market.timeframe), r.target_annual_vol,
                              r.max_leverage, r.allow_short, r.max_drawdown, r.cooldown_bars)
        self.execution = ExecutionAgent(self.bus, self.broker, r.rebalance_threshold)
        self.notifier: NotifierAgent | None = None
        if notifier is not None and getattr(notifier, "enabled", False) and cfg.notifications.enabled:
            n = cfg.notifications
            self.notifier = NotifierAgent(self.bus, notifier, cfg.market.symbol,
                                          n.on_regime_change, n.summary_every_bars)
        self._history: pd.DataFrame | None = None

    @property
    def warmup(self) -> int:
        return max(s.warmup for s in self.strategies) + 1

    def step(self, history: pd.DataFrame) -> dict[str, Any]:
        """Run one cycle on all data up to and including the latest closed bar."""
        self._history = history
        ts = history.index[-1]
        price = float(history["close"].iloc[-1])
        prev = float(history["close"].iloc[-2]) if len(history) > 1 else price
        bar_return = price / prev - 1

        self.risk.observe(bar_return, self.broker.equity(price))
        self.execution.price = price
        self.bus.publish(Message("bar", "orchestrator", {"history": history}, ts))
        self.bus.publish(Message("combine", "orchestrator", {"bar_return": bar_return}, ts))

        target = self.bus.collect("target").get("risk")
        alloc = self.bus.collect("allocation").get("portfolio")
        equity = self.broker.equity(price)
        state = {
            "timestamp": ts,
            "price": price,
            "equity": equity,
            "exposure": self.broker.position * price / equity if equity else 0.0,
            "target": target.payload["exposure"] if target else 0.0,
            "raw": alloc.payload["raw_exposure"] if alloc else 0.0,
            "regime": alloc.payload["regime"] if alloc else None,
        }
        self.bus.publish(Message("status", "orchestrator", state, ts))
        return state
