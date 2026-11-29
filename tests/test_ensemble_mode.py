"""Phase B: ensemble mode of the Portfolio Manager (core/ensemble.py)."""

import math

import numpy as np
import pandas as pd
import pytest

from crypto_ai.config import EnsembleConfig, load_config
from crypto_ai.core import ensemble as ENS
from crypto_ai.core.portfolio import EnsemblePortfolioManager, PortfolioManager
from crypto_ai.core.venue import SimSpotVenue
from crypto_ai.data import synthetic_ohlcv
from crypto_ai.orchestrator import Orchestrator
from crypto_ai.research import ensembles as research_ensembles
from crypto_ai.research.league import V2_FROZEN_DEFAULTS
from crypto_ai.strategies import build_strategy

NAMES = ["momentum", "breakout", "mean_reversion", "rsi_reversion", "obv", "macd", "turn_of_month", "squeeze"]


def _run(weighting, ensemble=None, names=NAMES, seed=11):
    cfg = load_config()
    cfg.portfolio.weighting = weighting
    if ensemble is not None:
        cfg.portfolio.ensemble = ensemble
    o = Orchestrator(cfg, venue=SimSpotVenue(10_000, 10, 5), strategies=[build_strategy(n) for n in names])
    hist = {"A": synthetic_ohlcv(900, seed=seed), "B": synthetic_ohlcv(900, seed=seed + 1)}
    o.asset = "A"
    targets = []
    o.bus.subscribe("target", lambda m: targets.append((str(m.timestamp), m.payload["asset"], m.payload["exposure"])))
    states = o.run(hist, start=0)
    return o, states, targets


# 1. mean == existing equal weighting, bit for bit ---------------------------------------------------
def test_mean_is_bitwise_equal_to_equal_weighting():
    _, s_eq, t_eq = _run("equal")
    _, s_en, t_en = _run("ensemble", EnsembleConfig(method="mean"))
    assert [s["equity"] for s in s_eq] == [s["equity"] for s in s_en]
    assert [s["exposure"] for s in s_eq] == [s["exposure"] for s in s_en]
    assert t_eq == t_en                                    # every approved target, every asset, every bar
    _, s_m, _ = _run("ensemble", EnsembleConfig(method="mean", members=[build_strategy(n).label for n in NAMES]))
    assert [s["equity"] for s in s_eq] == [s["equity"] for s in s_m]


def test_mean_raw_exposure_identical_to_equal_manager_on_random_inputs():
    rng = np.random.default_rng(0)
    eq, en = PortfolioManager(weighting="equal"), EnsemblePortfolioManager(EnsembleConfig())
    for _ in range(500):
        sig = {f"a{i}": float(x) for i, x in enumerate(rng.uniform(-1, 1, rng.integers(1, 80)))}
        r = float(rng.normal(0, 0.02))
        assert eq.combine("X", sig, {}, "trend", r)[0] == en.combine("X", sig, {}, "trend", r)[0]


# 2. every method on its own -----------------------------------------------------------------------
SIG = {"a": 1.0, "b": 0.5, "c": -1.0, "d": 0.2, "e": 0.3}
CL = {"a": 0, "b": 0, "c": 0, "d": 1, "e": 1}


def _pm(**kw):
    return EnsemblePortfolioManager(EnsembleConfig(**kw))


def test_method_mean_weighted():
    exp, w = _pm(member_weights={"a": 3.0}).combine("X", SIG, {}, "trend", 0.0)
    assert exp == pytest.approx((3 * 1.0 + 0.5 - 1.0 + 0.2 + 0.3) / 7)
    assert w["a"] == pytest.approx(3 / 7) and sum(w.values()) == pytest.approx(1.0)


def test_method_trimmed_mean():
    assert _pm(method="trimmed_mean", trim=0.2).combine("X", SIG, {}, "trend", 0.0)[0] == pytest.approx(np.mean([0.2, 0.3, 0.5]))


def test_method_median():
    assert _pm(method="median").combine("X", SIG, {}, "trend", 0.0)[0] == pytest.approx(0.3)


def test_method_cluster_vote():
    exp, w = _pm(method="cluster_vote", clusters=CL).combine("X", SIG, {}, "trend", 0.0)
    assert exp == pytest.approx((np.mean([1.0, 0.5, -1.0]) + np.mean([0.2, 0.3])) / 2)
    assert w["a"] == pytest.approx(1 / 6) and w["d"] == pytest.approx(1 / 4)   # 3 members share one vote


def test_method_quality_cluster_vote_static_weights():
    exp, _ = _pm(method="quality_cluster_vote", clusters=CL, cluster_weights={"0": 1.0, "1": 3.0}).combine(
        "X", SIG, {}, "trend", 0.0)
    assert exp == pytest.approx((1 * np.mean([1.0, 0.5, -1.0]) + 3 * np.mean([0.2, 0.3])) / 4)


def test_method_quality_cluster_vote_online_falls_back_to_equal_votes_until_evidence():
    pm = _pm(method="quality_cluster_vote", clusters=CL, quality_min_obs=50)
    exp, _ = pm.combine("X", SIG, {}, "trend", 0.0)
    assert pm.last_diagnostics["X"]["quality_fallback"] is True
    assert exp == pytest.approx((np.mean([1.0, 0.5, -1.0]) + np.mean([0.2, 0.3])) / 2)


# 3. no look-ahead in online quality weights ---------------------------------------------------------
def test_online_quality_uses_only_past_information():
    rng = np.random.default_rng(1)
    sigs = [{k: float(v) for k, v in zip("abcde", rng.uniform(-1, 1, 5))} for _ in range(400)]
    rets = rng.normal(0, 0.02, 400)

    def path(returns):
        pm = _pm(method="quality_cluster_vote", clusters=CL, quality_min_obs=30, quality_halflife=20)
        return [pm.combine("X", s, {}, "trend", float(r))[0] for s, r in zip(sigs, returns)]

    base = path(rets)
    fut = rets.copy()
    fut[251:] = -fut[251:] * 5                               # change returns AFTER bar 250
    alt = path(fut)
    assert base[:251] == alt[:251]                           # decisions up to 250 unchanged
    assert base[251:] != alt[251:]
    # the bar's own return only updates the record of votes made BEFORE it
    q = ENS.ClusterQuality(halflife=10, min_obs=1)
    q.record_votes("X", {0: 1.0})
    q.update("X", 0.05)
    assert q.mean[("X", 0)] > 0 and q.n[("X", 0)] == 1


# 4. reproducibility --------------------------------------------------------------------------------
@pytest.mark.parametrize("method", ["mean", "trimmed_mean", "median", "cluster_vote", "quality_cluster_vote"])
def test_reproducible(method):
    kw = {"method": method}
    if "cluster" in method:
        kw["clusters"] = {build_strategy(n).label: i % 3 for i, n in enumerate(NAMES)}
        kw["members"] = [build_strategy(n).label for n in NAMES]
    _, a, ta = _run("ensemble", EnsembleConfig(**kw))
    _, b, tb = _run("ensemble", EnsembleConfig(**kw))
    assert [s["equity"] for s in a] == [s["equity"] for s in b] and ta == tb


def test_input_order_does_not_change_the_decision():
    rng = np.random.default_rng(2)
    sig = {f"a{i}": float(v) for i, v in enumerate(rng.uniform(-1, 1, 40))}
    rev = dict(reversed(list(sig.items())))
    for method in ("mean", "trimmed_mean", "median"):
        a = _pm(method=method).combine("X", sig, {}, "t", 0.0)[0]
        b = _pm(method=method).combine("X", rev, {}, "t", 0.0)[0]
        assert a == pytest.approx(b, abs=1e-15)


# 5. missing, invalid, extreme signals ---------------------------------------------------------------
def test_missing_invalid_extreme_are_reported_and_handled_per_policy():
    members = ["a", "b", "c", "d"]
    sig = {"a": 0.5, "b": float("nan"), "d": 7.0, "zz": 1.0}      # c missing, b invalid, d extreme, zz unknown
    pm = _pm(members=members, on_missing="zero")
    exp, w = pm.combine("X", sig, {}, "t", 0.0)
    d = pm.last_diagnostics["X"]
    assert d["missing"] == ["c"] and d["invalid"] == ["b"] and d["clipped"] == ["d"] and d["ignored"] == ["zz"]
    assert exp == pytest.approx((0.5 + 0 + 0 + 1.0) / 4)          # weights unchanged, neutral 0 for b and c
    assert all(v == pytest.approx(0.25) for v in w.values()) and d["weights_changed"] is False
    pm2 = _pm(members=members, on_missing="exclude")
    exp2, w2 = pm2.combine("X", sig, {}, "t", 0.0)
    assert exp2 == pytest.approx((0.5 + 1.0) / 2)
    assert w2["b"] == 0.0 and w2["c"] == 0.0 and w2["a"] == pytest.approx(0.5)
    assert pm2.last_diagnostics["X"]["weights_changed"] is True
    assert pm2.anomalies == {"missing": 1, "invalid": 1, "clipped": 1, "ignored": 1}
    for bad in (None, "0.5", float("inf"), True):
        p = _pm(members=["a"])
        assert p.combine("X", {"a": bad}, {}, "t", 0.0)[0] == 0.0 and p.last_diagnostics["X"]["invalid"] == ["a"]


def test_configuration_errors_are_loud():
    with pytest.raises(ValueError):
        _pm(method="nope")
    with pytest.raises(ValueError):
        _pm(method="cluster_vote", members=["a", "b"], clusters={"a": 0})
    with pytest.raises(ValueError):
        _pm(on_missing="ignore")


# 6. research and core use the same functions ------------------------------------------------------------
def test_research_uses_the_core_aggregation():
    assert research_ensembles.combine is ENS.combine
    assert set(ENS.AGGREGATORS) >= {"mean", "trimmed_mean", "median", "cluster_vote", "quality_cluster_vote"}


def test_new_rules_can_be_registered():
    @ENS.register_aggregator("test_max")
    def _max(S, W=None, **_):
        return S.max(axis=1)
    try:
        assert _pm(method="test_max").combine("X", SIG, {}, "t", 0.0)[0] == 1.0
    finally:
        ENS.AGGREGATORS.pop("test_max")


# 7. the Risk Manager keeps the last word ---------------------------------------------------------------
def test_risk_manager_still_decides():
    cfg = load_config()
    cfg.portfolio.weighting = "ensemble"
    cfg.risk.max_leverage, cfg.risk.target_annual_vol = 0.3, 10.0
    o = Orchestrator(cfg, venue=SimSpotVenue(10_000), strategies=[build_strategy("momentum")])
    o.asset = "A"
    o.engine.portfolio.combine = lambda *a, **k: (1.0, {"x": 1.0})     # ensemble says: fully long
    states = o.run({"A": synthetic_ohlcv(300, seed=3)}, start=0)
    assert max(s["target"] for s in states) <= 0.3 + 1e-12
    o.engine.risk.halted = True
    assert o.engine.risk.decide("t", {"A": 1.0}, {"A": "trend"}).approved["A"] == 0.0


# 8./9. defaults and frozen candidates untouched ---------------------------------------------------------
def test_defaults_unchanged():
    assert load_config().portfolio.weighting == "adaptive"
    assert V2_FROZEN_DEFAULTS["portfolio"]["weighting"] == "equal"
    assert "ensemble" not in V2_FROZEN_DEFAULTS["portfolio"]
