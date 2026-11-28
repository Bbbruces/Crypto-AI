"""Benchmarks run through the SAME core engine, costs and risk rules as the system, so every
comparison is like for like. Periods are evaluated as in the holdout protocol: warm up without
orders on everything before the period, trade only inside it, fresh capital.

Benchmarks
  buy_and_hold        equal weight, bought once at the start, never rebalanced
  exposure_matched    constant gross exposure equal to the system's average exposure
  vol_targeted        always long (+1), sized by the system's own Risk Manager (vol target, stops)
  cash                zero exposure
  trend_long_only     time-series momentum (Moskowitz, Ooi & Pedersen 2012), default parameters
"""

from __future__ import annotations

import copy
from typing import Any

import numpy as np
import pandas as pd

from ..config import Config
from ..core.venue import SimSpotVenue
from ..orchestrator import Orchestrator
from ..strategies import Strategy, build_strategy
from .report_metrics import performance_table_row


class ConstantSignal(Strategy):
    """Research helper (not one of the 70 agents): the same signal on every bar."""

    name, category = "constant", "statistical"
    theory = "Benchmark: constant exposure"
    defaults = {"level": 1.0}
    space = {}

    @property
    def warmup(self) -> int:
        return 1

    def compute(self, df):
        return np.full(len(df), float(self.p["level"]))


def run_period(cfg: Config, histories: dict[str, pd.DataFrame], start, end, strategies: list[Strategy],
               initial_cash: float = 10_000.0, venue: Any | None = None,
               subbars: dict[str, pd.DataFrame] | None = None, on_event=None,
               setup=None) -> dict[str, Any]:
    """Warm up on data before `start`, trade in [start, end); return equity, exposure, venue stats.
    `venue` defaults to the spot simulator; pass a (fresh) perps venue to study perps variants."""
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    tz = next(iter(histories.values())).index.tz
    if tz is not None:  # accept naive dates for tz-aware histories (and vice versa)
        start = start.tz_localize(tz) if start.tzinfo is None else start.tz_convert(tz)
        end = end.tz_localize(tz) if end.tzinfo is None else end.tz_convert(tz)
    hist = {s: d[d.index < end] for s, d in histories.items()}
    warm = max(d.index[d.index < start][-1] for d in hist.values() if (d.index < start).any())
    venue = venue or SimSpotVenue(initial_cash, cfg.execution.fee_bps, cfg.execution.slippage_bps)
    orch = Orchestrator(cfg, venue=venue, strategies=strategies)
    orch.asset = next(iter(hist))
    if subbars:
        orch.set_subbars({a: d[d.index < end] for a, d in subbars.items()})
    if setup is not None:  # e.g. attach a monitoring StateStore to the bus
        setup(orch)
    if on_event is not None:
        for topic in ("intrabar_stop", "liquidation"):
            orch.bus.subscribe(topic, lambda m, t=topic: on_event({"type": t, **m.payload}))
    states = orch.run(hist, start=0, trade_after=warm)
    idx = pd.DatetimeIndex([s["timestamp"] for s in states])
    eq = pd.Series([s["equity"] for s in states], index=idx)
    ex = pd.Series([s["exposure"] for s in states], index=idx)
    tg = pd.Series([s["target"] for s in states], index=idx)
    keep = eq.index >= warm
    return {"equity": eq[keep], "exposure": ex[keep], "target": tg[keep], "venue": venue,
            "halted": orch.engine.risk.halted}


def buy_and_hold(histories: dict[str, pd.DataFrame], start, end, initial_cash: float = 10_000.0,
                 fee_bps: float = 10.0, slippage_bps: float = 5.0) -> dict[str, Any]:
    close = pd.DataFrame({s: d["close"] for s, d in histories.items()}).sort_index()
    close = close[(close.index >= pd.Timestamp(start)) & (close.index < pd.Timestamp(end))].dropna(how="all")
    cost = (fee_bps + slippage_bps) / 1e4
    first = close.apply(lambda c: c.dropna().iloc[0])
    units = (initial_cash * (1 - cost) / close.shape[1]) / first
    eq = (close.ffill() * units).sum(axis=1)
    eq.iloc[0] = initial_cash
    return {"equity": eq, "exposure": pd.Series(1.0, index=eq.index), "traded": initial_cash,
            "costs": initial_cash * cost}


def benchmark_suite(cfg: Config, histories: dict[str, pd.DataFrame], start, end, system_strategies: list[str],
                    initial_cash: float = 10_000.0) -> dict[str, dict[str, float]]:
    rows: dict[str, dict[str, float]] = {}

    def row(res):
        v = res["venue"]
        return performance_table_row(res["equity"], res["exposure"], v.traded_notional, v.fees_paid + v.slippage_paid)

    system = run_period(cfg, histories, start, end, [build_strategy(n) for n in system_strategies], initial_cash)
    rows["systeem"] = row(system)
    te = (system["exposure"] - system["target"]).abs()
    rows["systeem"]["tracking_error_mean"] = float(te.mean())
    avg_expo = float(system["exposure"].mean())

    bh = buy_and_hold(histories, start, end, initial_cash, cfg.execution.fee_bps, cfg.execution.slippage_bps)
    rows["buy & hold"] = performance_table_row(bh["equity"], bh["exposure"], bh["traded"], bh["costs"])

    c = copy.deepcopy(cfg)
    c.risk.target_annual_vol, c.risk.max_leverage = 100.0, max(avg_expo, 1e-6)
    c.risk.max_drawdown = c.risk.halt_drawdown = 1.0
    c.risk.high_vol_haircut = 1.0
    c.risk.rebalance_threshold = 0.02  # the band is absolute per asset: keep it below the per-asset target
    rows[f"buy & hold op {avg_expo:.0%} blootstelling"] = row(run_period(c, histories, start, end, [ConstantSignal()], initial_cash))

    rows["vol-targeted buy & hold"] = row(run_period(cfg, histories, start, end, [ConstantSignal()], initial_cash))

    flat = run_period(cfg, histories, start, end, [ConstantSignal(level=0.0)], initial_cash)
    rows["cash"] = row(flat)

    rows["trend long-only (TSMOM)"] = row(run_period(cfg, histories, start, end, [build_strategy("momentum")], initial_cash))
    return rows
