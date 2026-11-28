"""Wires the platform together: SignalBook -> core Engine -> venue, with every decision
published on the message bus (journal, Discord notifier, Claude analyst).

    histories ─► SignalBook (all agents, all assets, full history, causal)
                    │ AgentSignal per agent/asset          ─► bus "signal", "regime"
                    ▼
                 Engine.step
                    ├ PortfolioManager ─► TargetPortfolio  ─► bus "allocation" ─► Claude analyst
                    ├ RiskManager      ─► RiskDecision     ◄─ advice (may only reduce)
                    │                                       ─► bus "target"
                    └ ExecutionManager ─► Venue            ─► bus "fill" / "rejected" / "status"

Backtest (``run``) and live (``step``) go through exactly the same ``_step``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

from .agents import LLMAnalystAgent, Message, MessageBus, NotifierAgent
from .config import Config
from .core.engine import Engine, StepResult
from .core.signals import SignalBook
from .core.venue import BrokerVenue, JupiterPerpVenue, SimPerpVenue, Venue
from .execution import Broker, PaperBroker
from .strategies import build_strategies


class Orchestrator:
    def __init__(self, cfg: Config, broker: Broker | None = None,
                 journal_path: Path | None = None, llm_client: Any | None = None,
                 notifier: Any | None = None, venue: Venue | None = None, strategies: list | None = None):
        self.cfg = cfg
        self.asset = cfg.market.symbol  # primary asset (single-market mode)
        self.bus = MessageBus(journal_path=journal_path)
        self.broker = broker or PaperBroker(cfg.execution.initial_cash, cfg.execution.fee_bps,
                                            cfg.execution.slippage_bps)
        if venue is None and broker is None and cfg.perps.enabled:
            pp = cfg.perps
            from .config import bars_per_year
            from .core.funding import FundingSchedule
            schedule = FundingSchedule.from_binance_csv(pp.funding_files) if pp.funding_files else None
            if pp.venue == "jupiter":
                venue = JupiterPerpVenue(cfg.execution.initial_cash, 6.0, pp.jupiter_borrow_rate_annual,
                                         bars_per_year(cfg.market.timeframe))
            else:
                venue = SimPerpVenue(cfg.execution.initial_cash, pp.taker_fee_bps, pp.slippage_bps,
                                     pp.funding_rate_annual, bars_per_year(cfg.market.timeframe), pp.funding_mode,
                                     pp.maintenance_margin, pp.liquidation_fee, funding_schedule=schedule)
        self.venue: Venue = venue or BrokerVenue(self.broker, self.asset)
        specs: list = list(cfg.strategies.enabled)
        weighting = cfg.portfolio.weighting
        if cfg.strategies.champion_file:
            champ = json.loads(Path(cfg.strategies.champion_file).read_text())
            specs, weighting = champ["strategies"], champ.get("weighting", weighting)
        # explicit strategy objects (e.g. research benchmarks) bypass the agent registry
        self.strategies = list(strategies) if strategies is not None else build_strategies(specs)
        self.engine = Engine(cfg, self.venue, weighting)
        self.llm: LLMAnalystAgent | None = None
        if cfg.llm.enabled:
            self.llm = LLMAnalystAgent(self.bus, cfg.llm.model, cfg.llm.effort,
                                       cfg.llm.interval_bars, client=llm_client)
            self.llm.history_provider = lambda: self._histories[self.asset]
        self.notifier: NotifierAgent | None = None
        if notifier is not None and getattr(notifier, "enabled", False) and cfg.notifications.enabled:
            n = cfg.notifications
            self.notifier = NotifierAgent(self.bus, notifier, cfg.market.symbol,
                                          n.on_regime_change, n.summary_every_bars)
        self._histories: dict[str, pd.DataFrame] = {}

    # compat accessors -------------------------------------------------------------------
    @property
    def risk(self):
        return self.engine.risk

    @property
    def portfolio(self):
        return self.engine.portfolio

    @property
    def warmup(self) -> int:
        return max(s.warmup for s in self.strategies) + 1

    def _as_dict(self, histories) -> dict[str, pd.DataFrame]:
        return {self.asset: histories} if isinstance(histories, pd.DataFrame) else dict(histories)

    # main entry points --------------------------------------------------------------------
    def set_subbars(self, subbars: dict[str, pd.DataFrame] | None) -> None:
        """Lower-timeframe candles (e.g. 15m) used ONLY for opt-in intrabar stops: for the bar that
        opened at ts, the sub-bars with open time in [ts, ts + timeframe) are replayed in order."""
        self._sub = {}
        if not subbars:
            return
        for a, df in subbars.items():
            df = df.sort_index()
            self._sub[a] = (df.index, df["low"].to_numpy(float), df["high"].to_numpy(float))

    def _path(self, ts) -> list[dict[str, tuple[float, float]]] | None:
        sub = getattr(self, "_sub", None)
        if not sub:
            return None
        end = pd.Timestamp(ts) + pd.Timedelta(self.cfg.market.timeframe)
        by_time: dict = {}
        for a, (idx, lo, hi) in sub.items():
            i, j = idx.searchsorted(pd.Timestamp(ts)), idx.searchsorted(end)
            for k in range(i, j):
                by_time.setdefault(idx[k], {})[a] = (float(lo[k]), float(hi[k]))
        return [by_time[t] for t in sorted(by_time)] or None

    def step(self, histories) -> dict[str, Any]:
        """Live/paper: decide on the latest closed bar given all history up to it."""
        hist = self._as_dict(histories)
        book = SignalBook(self.strategies, hist, self.cfg.market.timeframe)
        return self._step(book, hist, max(df.index[-1] for df in hist.values()))

    def run(self, histories, start: int | None = None, trade: bool = True,
            on_step: Callable[[dict], None] | None = None, trade_after=None) -> list[dict[str, Any]]:
        """Backtest / warm-up: replay every bar from `start` through the same _step.
        With `trade_after`, bars up to that timestamp only warm up the state (no orders)."""
        hist = self._as_dict(histories)
        book = SignalBook(self.strategies, hist, self.cfg.market.timeframe)
        index = sorted(set().union(*[df.index for df in hist.values()]))
        start = self.warmup - 1 if start is None else start
        cutoff = pd.Timestamp(trade_after) if trade_after is not None else None
        out = []
        for ts in index[start:]:
            live = trade and (cutoff is None or ts > cutoff)
            state = self._step(book, hist, ts, trade=live)
            out.append(state)
            if on_step:
                on_step(state)
        return out

    # the one decision cycle -----------------------------------------------------------------
    def _step(self, book: SignalBook, hist: dict[str, pd.DataFrame], ts, trade: bool = True) -> dict[str, Any]:
        self._histories = {a: df[df.index <= ts] for a, df in hist.items()} if self.llm else hist
        prices, rets, signals, regimes, lows, highs = {}, {}, {}, {}, {}, {}
        for a, df in hist.items():
            if ts not in df.index:
                continue
            i = df.index.get_loc(ts)
            prices[a] = float(df["close"].iat[i])
            lows[a], highs[a] = float(df["low"].iat[i]), float(df["high"].iat[i])
            rets[a] = prices[a] / float(df["close"].iat[i - 1]) - 1 if i > 0 else 0.0
            signals[a] = book.row(a, ts)
            reg = book.regime(a, ts)
            regimes[a] = reg["regime"]
            if self.bus.journal_path is not None or self.bus._subs.get("signal"):
                self.bus.publish(Message("signal", "signals", {
                    "asset": a, "signals": [s.to_dict() for s in book.agent_signals(a, ts)]}, ts))
            self.bus.publish(Message("regime", "regime", {"asset": a, **reg}, ts))

        def advisor(target):
            a = self.asset if self.asset in target.exposures else next(iter(target.exposures), None)
            payload = {"raw_exposure": target.exposures.get(a, 0.0), "regime": regimes.get(a),
                       "weights": target.weights, "signals": target.contributions.get(a, {}),
                       "sharpe": {n: self.engine.portfolio.sharpe(a, n) for n in target.contributions.get(a, {})},
                       "asset": a, "per_asset": dict(target.exposures)}
            self.bus.publish(Message("allocation", "portfolio", payload, ts))
            adv = self.bus.collect("advice").get("llm_analyst")
            return adv.payload.get("exposure_multiplier") if adv else None

        res: StepResult = self.engine.step(str(ts), prices, rets, signals, regimes, book.affinities,
                                           advisor=advisor, trade=trade, lows=lows, highs=highs,
                                           path=self._path(ts) if self.engine.intrabar_stops else None)
        for ev in res.events:
            if ev["type"] == "liquidation":
                self.bus.publish(Message("liquidation", "venue", ev, ts))
            elif ev["type"] == "intrabar_stop":
                self.bus.publish(Message("intrabar_stop", "risk", ev, ts))
        d = res.decision
        for a, e in d.approved.items():
            self.bus.publish(Message("target", "risk", {"asset": a, "exposure": e, "reasons": d.reasons.get(a, []),
                                                        "drawdown": d.drawdown,
                                                        "realized_vol": d.realized_vol.get(a, 0.0)}, ts))
        for f in res.fills:
            self.bus.publish(Message("fill", "execution", {"asset": f.asset, "side": f.side, "qty": f.qty,
                                                           "price": f.price, "notional": f.notional,
                                                           "fee": f.fee, **f.extra}, ts))
        for reason in res.rejected:
            self.bus.publish(Message("rejected", "execution", {"reason": reason}, ts))
        a = self.asset if self.asset in prices else next(iter(prices), None)
        state = {
            "timestamp": ts,
            "price": prices.get(a, np.nan),
            "equity": res.equity,
            "exposure": res.exposures.get(a, 0.0) if len(prices) == 1 else res.gross_exposure,
            "target": d.approved.get(a, 0.0) if len(prices) == 1 else sum(abs(v) for v in d.approved.values()),
            "raw": res.target.exposures.get(a, 0.0),
            "regime": regimes.get(a),
            "funding_paid": getattr(self.venue, "funding_paid", 0.0),
            "liquidated": any(ev["type"] == "liquidation" for ev in res.events),
        }
        self.bus.publish(Message("status", "orchestrator", state, ts))
        return state
