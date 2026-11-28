"""Core engine: regression against the pre-refactor engine, multi-asset, live == backtest."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from crypto_ai.backtest import run_backtest
from crypto_ai.config import load_config
from crypto_ai.core.regime import classify, regime_series
from crypto_ai.core.venue import SimSpotVenue
from crypto_ai.data import synthetic_ohlcv
from crypto_ai.orchestrator import Orchestrator

GOLDEN = Path(__file__).parent / "golden" / "backtest_prerefactor.json"
CASES = [("rolling_adaptive", ["breakout", "sma_cross", "mean_reversion", "dow_theory"], "adaptive", False),
         ("rolling_equal", ["breakout", "sma_cross", "mean_reversion", "dow_theory"], "equal", False),
         ("rolling_short", ["breakout", "sma_cross", "dow_theory"], "adaptive", True)]


@pytest.mark.parametrize("name,strategies,weighting,short", CASES)
def test_core_engine_reproduces_pre_refactor_backtests(name, strategies, weighting, short):
    """With strategies whose signals do not depend on history length, the new core engine
    must reproduce the old agent-network backtest exactly."""
    g = json.loads(GOLDEN.read_text())[name]
    cfg = load_config()
    cfg.strategies.enabled = strategies
    cfg.portfolio.weighting = weighting
    cfg.risk.allow_short = short
    cfg.risk.max_drawdown, cfg.risk.cooldown_bars = 0.10, 20
    cfg.risk.gross_drift_tolerance = float("inf")  # rules added after the refactor; off = legacy behaviour
    cfg.risk.halt_drawdown = 1.0
    cfg.risk.rebalance_threshold = 0.15  # the band in force before the refactor
    r = run_backtest(synthetic_ohlcv(2500, "4h", seed=21), cfg)
    assert len(r.curve) == g["n"] and str(r.curve.index[0]) == g["first_ts"]
    assert r.broker.trades == g["trades"]
    assert r.curve["equity"].iloc[-1] == pytest.approx(g["final_equity"], rel=1e-9)
    assert r.broker.fees_paid == pytest.approx(g["fees"], rel=1e-9)


def test_regime_series_matches_pointwise_classification():
    df = synthetic_ohlcv(700, "4h", seed=2)
    series = regime_series(df["close"])
    for i in (10, 200, 450, 699):
        assert series["regime"].iloc[i] == classify(df["close"].to_numpy()[: i + 1])["regime"]


def test_multi_asset_backtest_respects_gross_limit():
    cfg = load_config()
    cfg.strategies.enabled = ["momentum", "breakout", "trend_ma"]
    cfg.risk.target_annual_vol, cfg.risk.max_leverage = 3.0, 1.0  # push targets into the cap
    venue = SimSpotVenue(10_000, 10, 5)
    orch = Orchestrator(cfg, venue=venue)
    hist = {f"T{i}": synthetic_ohlcv(1200, "4h", seed=40 + i) for i in range(3)}
    cash, held = [], []
    states = orch.run(hist, on_step=lambda s: (cash.append(venue.cash),
                                               held.append(sum(1 for u in venue.units.values() if u > 0))))
    assert venue.trades > 0 and max(held) >= 2
    assert max(s["exposure"] for s in states) <= cfg.risk.max_leverage * 1.02 + 0.03  # bar drift only
    assert all(s["target"] <= cfg.risk.max_leverage + 1e-9 for s in states)
    assert min(cash) >= -1e-9  # spot: never borrows


def test_spot_venue_rejects_shorts_and_caps_buys_at_cash():
    v = SimSpotVenue(cash=1000, fee_bps=10, slippage_bps=0)
    assert v.rebalance("A", -5, 100) is None and "short" in v.rejections[-1]
    f = v.rebalance("A", 50, 100)  # wants $5000 with $1000 cash
    assert f["partial"] and v.cash >= -1e-9 and v.units["A"] == pytest.approx(1000 / (100 * 1.001))


def test_live_step_equals_backtest_bar():
    """Principle 4: the live path (warm up, then step on the latest bar) must make the same
    decision as the backtest on that bar."""
    cfg = load_config()
    cfg.strategies.enabled = ["momentum", "rsi_reversion", "kalman_trend", "day_of_week"]
    cfg.risk.max_drawdown = 1.0  # equity paths differ (live warm-up does not trade)
    df = synthetic_ohlcv(1500, "4h", seed=8)
    k = 1300
    bt = Orchestrator(cfg).run(df.iloc[: k + 1])
    live = Orchestrator(cfg)
    live.run(df.iloc[:k], trade=False)
    st = live.step(df.iloc[: k + 1])
    assert st["timestamp"] == bt[-1]["timestamp"]
    assert st["raw"] == pytest.approx(bt[-1]["raw"], abs=1e-12)
    assert st["target"] == pytest.approx(bt[-1]["target"], abs=1e-12)


def test_data_gap_marks_held_asset_at_last_price_not_zero():
    """A missing bar for a held asset must not show up as a loss (it used to drop the position
    from equity, a phantom -50% that tripped the hard stop)."""
    from crypto_ai.research.benchmarks import ConstantSignal
    a = synthetic_ohlcv(400, seed=1)
    b = synthetic_ohlcv(400, seed=2)
    gap = b.index[250:262]
    b_gap = b.drop(gap)
    cfg = load_config()
    cfg.risk.halt_drawdown = 0.25

    def run(bdf):
        o = Orchestrator(cfg, venue=SimSpotVenue(10_000, 10, 5), strategies=[ConstantSignal()])
        o.asset = "A"
        return o, pd.Series({s["timestamp"]: s["equity"] for s in o.run({"A": a, "B": bdf}, start=0)})

    o, eq = run(b_gap)
    held_b = o.venue.position("B")
    assert held_b > 0
    in_gap = eq[gap[0]:gap[-1]]
    assert (in_gap > 0.8 * eq[:gap[0]].iloc[-1]).all()          # no phantom loss
    assert not o.engine.risk.halted
    assert o.engine.last_marks["B"] == pytest.approx(float(b["close"].iloc[-1]))
