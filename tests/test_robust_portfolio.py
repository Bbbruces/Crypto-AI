"""RobustPortfolioManager: observation period, evidence gate, shrinkage, cluster caps, smoothing."""

import numpy as np
import pytest

from crypto_ai.core.portfolio import RobustPortfolioManager


def drive(pm, n_bars, agents, edge, seed=0, start=0):
    """Agent i is right with probability 0.5 + edge[i] (signal +/-1, return +/-1%)."""
    rng = np.random.default_rng(seed)
    for t in range(start, start + n_bars):
        r = rng.choice([-0.01, 0.01])
        # signals chosen now are judged against the NEXT bar's return; emulate by drawing
        sig = {}
        nxt = rng.choice([-0.01, 0.01])
        for a, e in zip(agents, edge):
            right = rng.random() < 0.5 + e
            sig[a] = float(np.sign(nxt) if right else -np.sign(nxt))
        pm.begin_bar(t, {"X": r}, {"X": sig})
        pm._next = nxt
    return pm


def drive_seq(pm, n_bars, agents, edge, seed=0, copies=None):
    rng = np.random.default_rng(seed)
    rets = rng.choice([-0.01, 0.01], size=n_bars + 1)
    for t in range(n_bars):
        sig = {}
        for a, e in zip(agents, edge):
            right = rng.random() < 0.5 + e
            sig[a] = float(np.sign(rets[t + 1]) if right else -np.sign(rets[t + 1]))
        for c, src in (copies or {}).items():
            sig[c] = sig[src]
        pm.begin_bar(t, {"X": rets[t]}, {"X": sig})
    return pm


def test_equal_weights_during_observation_period():
    pm = RobustPortfolioManager(min_obs=500, rebalance_every=10)
    drive_seq(pm, 300, ["a", "b", "c"], [0.1, 0.0, -0.1])
    assert pm.weights == pytest.approx({"a": 1 / 3, "b": 1 / 3, "c": 1 / 3})


def test_losers_are_excluded_and_winners_weighted():
    pm = RobustPortfolioManager(min_obs=200, rebalance_every=20, shrink_bars=200, smoothing=1.0,
                                max_weight=1.0, max_cluster_weight=1.0, cost_bps=0.0, min_sharpe=0.0)
    drive_seq(pm, 3000, ["good", "meh", "bad"], [0.06, 0.0, -0.06], seed=1)
    w = pm.weights
    assert w["bad"] == pytest.approx(0.0, abs=1e-9)
    assert w["good"] > w["meh"]


def test_a_short_lucky_streak_does_not_dominate():
    pm = RobustPortfolioManager(min_obs=50, rebalance_every=10, shrink_bars=1095, smoothing=1.0,
                                max_weight=1.0, max_cluster_weight=1.0, cost_bps=0.0, min_sharpe=0.0)
    drive_seq(pm, 1500, ["steady", "lucky"], [0.03, 0.0], seed=2)
    before = pm.weights["lucky"]
    rng = np.random.default_rng(3)
    rets = rng.choice([-0.01, 0.01], size=85)
    for t in range(84):                                  # two weeks of perfect calls by "lucky"
        pm.begin_bar(1500 + t, {"X": rets[t]}, {"X": {"steady": 0.0, "lucky": float(np.sign(rets[t + 1]))}})
    assert pm.shrunk_sharpe("lucky") < 3.0               # raw Sharpe of a perfect streak would be enormous
    assert pm.weights["lucky"] < 0.75


def test_copies_of_one_agent_are_capped_as_a_cluster():
    pm = RobustPortfolioManager(min_obs=100, rebalance_every=20, shrink_bars=100, smoothing=1.0,
                                max_weight=0.5, max_cluster_weight=0.4, cost_bps=0.0, min_sharpe=0.0)
    copies = {f"trend_copy{i}": "trend" for i in range(5)}
    drive_seq(pm, 3000, ["trend", "other1", "other2"], [0.05, 0.04, 0.04], seed=4, copies=copies)
    cluster = sum(v for k, v in pm.weights.items() if k.startswith("trend"))
    assert cluster <= 0.4 + 1e-6
    assert max(pm.weights.values()) <= 0.5 + 1e-6


def test_weights_move_gradually():
    pm = RobustPortfolioManager(min_obs=100, rebalance_every=50, shrink_bars=100, smoothing=0.25,
                                max_weight=1.0, max_cluster_weight=1.0, cost_bps=0.0, min_sharpe=0.0)
    drive_seq(pm, 149, ["good", "bad"], [0.08, -0.08], seed=5)
    w_before = dict(pm.weights)
    drive_seq(pm, 1, ["good", "bad"], [0.08, -0.08], seed=6)  # bar 150 -> rebalance
    target = pm.last_rebalance["target"]
    for a in ("good", "bad"):
        assert pm.weights[a] == pytest.approx(0.75 * w_before[a] + 0.25 * target[a], abs=1e-9)
    assert target["bad"] == 0.0 and pm.weights["bad"] > 0  # excluded in the target, faded out gradually


def test_engine_uses_robust_manager():
    from crypto_ai.config import load_config
    from crypto_ai.data import synthetic_ohlcv
    from crypto_ai.orchestrator import Orchestrator
    cfg = load_config()
    cfg.portfolio.weighting = "robust"
    cfg.strategies.enabled = ["momentum", "breakout", "mean_reversion", "rsi_reversion"]
    orch = Orchestrator(cfg)
    assert type(orch.engine.portfolio).__name__ == "RobustPortfolioManager"
    states = orch.run(synthetic_ohlcv(1500, "4h", seed=7))
    assert len(states) > 100 and orch.engine.portfolio.n_obs


def test_trading_costs_count_against_churning_agents():
    """Same hit rate, but one agent flips every bar: net of costs it must rank below the other."""
    pm = RobustPortfolioManager(min_obs=200, rebalance_every=20, shrink_bars=200, smoothing=1.0,
                                max_weight=1.0, max_cluster_weight=1.0, cost_bps=15.0, min_sharpe=-10)
    rng = np.random.default_rng(11)
    trend = np.repeat(rng.choice([-1, 1], size=400), 10)           # regimes of 10 bars
    rets = 0.01 * trend * np.where(rng.random(4000) < 0.6, 1, -1)
    for t in range(3999):
        slow = float(trend[t + 1])                                   # holds through the regime
        fast = float(np.sign(rets[t + 1])) if rng.random() < 0.6 else -float(np.sign(rets[t + 1]))
        pm.begin_bar(t, {"X": rets[t]}, {"X": {"slow": slow, "fast": fast}})
    assert pm.shrunk_sharpe("slow") > pm.shrunk_sharpe("fast")
