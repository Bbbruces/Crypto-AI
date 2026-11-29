"""Ensemble research helpers: meta-agent parity with the core, combination rules, selection rules."""

import numpy as np
import pandas as pd
import pytest

from crypto_ai.config import load_config
from crypto_ai.core.venue import SimSpotVenue
from crypto_ai.data import synthetic_ohlcv
from crypto_ai.orchestrator import Orchestrator
from crypto_ai.research.ensembles import (EnsembleSignal, agent_metrics, clusters, combine, composite_score,
                                          diversified_greedy, dynamic_schedule, perf_div_weights, regime_schedule)
from crypto_ai.strategies import build_strategy

NAMES = ("momentum", "breakout", "mean_reversion", "rsi_reversion", "obv", "macd")


def _equity(strategies, df):
    cfg = load_config()
    cfg.portfolio.weighting = "equal"          # as in the registered candidates
    o = Orchestrator(cfg, venue=SimSpotVenue(10_000, 10, 5), strategies=strategies)
    o.asset = "A"
    return [s["equity"] for s in o.run({"A": df}, start=0)]


def test_mean_ensemble_reproduces_the_core_equal_weighting():
    df = synthetic_ohlcv(900, seed=5)
    members = [build_strategy(n) for n in NAMES]
    direct = _equity([build_strategy(n) for n in NAMES], df)
    meta = _equity([EnsembleSignal(members, "mean")], df)
    assert meta == pytest.approx(direct, rel=1e-12)


def test_combination_rules():
    S = np.array([[1.0, 0.5, -1.0, 0.2, 0.3]])
    assert combine(S, "mean")[0] == pytest.approx(0.2)
    assert combine(S, "median")[0] == pytest.approx(0.3)
    assert combine(S, "trimmed", trim=0.2)[0] == pytest.approx(np.mean([0.2, 0.3, 0.5]))
    # two clusters: {0,1,2} votes mean 1/6, {3,4} votes 0.25; equal cluster votes
    assert combine(S, "cluster", cluster_ids=np.array([0, 0, 0, 1, 1]))[0] == pytest.approx((1 / 6 + 0.25) / 2)
    W = np.array([[1, 1, 0, 0, 0]])                      # inactive members are ignored by every rule
    for rule in ("mean", "median", "trimmed"):
        assert combine(S, rule, W)[0] == pytest.approx(0.75)


def _sleeves(n=4000, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2018-01-01", periods=n, freq="4h", tz="UTC")
    mkt = rng.normal(0.0003, 0.01, n)
    d = {f"t{i}": 0.9 * mkt + rng.normal(0, 0.003, n) for i in range(6)}       # one crowded cluster
    d.update({f"r{i}": -0.3 * mkt + rng.normal(0.0002, 0.006, n) for i in range(3)})
    d.update({f"x{i}": rng.normal(0.0001, 0.008, n) for i in range(4)})
    return pd.DataFrame(d, index=idx)


def test_diversified_greedy_caps_a_crowded_cluster():
    s = _sleeves()
    met = agent_metrics(s)
    score = composite_score(met)
    lab = clusters(s.corr(), 0.7)
    assert len({lab[f"t{i}"] for i in range(6)}) == 1
    chosen = diversified_greedy(s, score, lab, n=6, cluster_cap=2)
    assert sum(c.startswith("t") for c in chosen) <= 2
    w = perf_div_weights(s, chosen, met, cap=0.3)
    assert sum(w.values()) == pytest.approx(1.0) and max(w.values()) <= 0.3 + 1e-9


def test_dynamic_schedule_is_causal_and_needs_history():
    s = _sleeves(6000)
    W1, log = dynamic_schedule(s, None, s.index[3000], every=1000, window=2000, min_history=1500, n=5)
    s2 = s.copy()
    s2.iloc[4000:] = s2.iloc[4000:] * -5                  # change the future only
    W2, _ = dynamic_schedule(s2, None, s.index[3000], every=1000, window=2000, min_history=1500, n=5)
    pd.testing.assert_frame_equal(W1.iloc[:4001], W2.iloc[:4001])   # selection at bar 4000 used bars < 4000
    assert (W1.iloc[:3000] == 0).all().all() and W1.iloc[3000].sum() == 5
    late = s.copy()
    late.iloc[:2500, late.columns.get_loc("x0")] = 0.0     # x0 'listed' late: too little history at bar 3000
    W3, _ = dynamic_schedule(late, None, s.index[3000], every=1000, window=2000, min_history=1500, n=5)
    assert W3.iloc[3000]["x0"] == 0.0


def test_regime_schedule():
    idx = pd.date_range("2020-01-01", periods=4, freq="4h", tz="UTC")
    reg = pd.Series(["bull", "bear", None, "sideways"], index=idx)
    W = regime_schedule({"bull": ["a"], "bear": ["b"], "sideways": ["c"]}, reg, ["a", "b", "c"], ["a", "b", "c"])
    assert W.iloc[0].tolist() == [1, 0, 0] and W.iloc[1].tolist() == [0, 1, 0]
    assert W.iloc[2].tolist() == [1, 1, 1] and W.iloc[3].tolist() == [0, 0, 1]
