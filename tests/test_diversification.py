"""Q2 diversification analytics."""

import math

import numpy as np
import pandas as pd
import pytest

from crypto_ai.research.diversification import (added_value, adf_stat, carry_decomposition, classify_value,
                                                correlation_structure, drop_harmful, family_sleeves, half_life,
                                                walk_forward_selection, walk_forward_verdict)
from crypto_ai.research.sleeves import carry_sleeve


def _sleeves(n=6000, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2018-01-01", periods=n, freq="4h", tz="UTC")
    market = rng.normal(0.0002, 0.01, n)
    d = {f"trend{i}": 0.8 * market + rng.normal(0, 0.004, n) for i in range(4)}
    d["hedge"] = -0.5 * market + rng.normal(0.0001, 0.004, n)       # pays when trend loses
    d["junk"] = rng.normal(-0.0004, 0.01, n)                          # costs return, adds variance
    return pd.DataFrame(d, index=idx)


FAM = {"trend0": "trend", "trend1": "trend", "trend2": "trend", "trend3": "trend", "hedge": "reversion", "junk": "calendar"}


def test_family_sleeves_and_correlation_structure():
    s = _sleeves()
    fs = family_sleeves(s, FAM)
    assert list(fs.columns) == ["calendar", "reversion", "trend"]
    cs = correlation_structure(s, FAM)
    assert cs["within_family"]["trend"] > 0.7
    assert cs["between_family"]["reversion~trend"] < 0
    assert 1.0 <= cs["effective_family_bets"] <= 3.0


def test_added_value_recognises_hedge_and_junk():
    s = _sleeves()
    av = added_value(s, {c: [c] for c in s.columns})
    assert av.loc["hedge", "d_maxdd"] > 0 and av.loc["hedge", "hedge_bps"] > 0   # lowers drawdown
    assert av.loc["junk", "d_sharpe"] < 0                                          # portfolio better without
    assert classify_value(av.loc["hedge"]).startswith(("adds return and lowers", "diversifier"))
    assert classify_value(av.loc["junk"]) in ("no added value", "adds return, raises drawdown", "diversifier (lowers drawdown, costs Sharpe)")


def test_drop_harmful_and_walk_forward_use_only_the_train_window():
    s = _sleeves()
    assert "junk" not in drop_harmful(s)
    seen = []

    def spy(train):
        seen.append(train.index[-1])
        return list(train.columns)

    wf = walk_forward_selection(s, rule=spy, train_bars=2000, test_bars=1000)
    assert len(wf) == 4
    for end, start in zip(seen, wf["test_start"]):
        assert end < pd.Timestamp(start)                                    # no look-ahead
    assert (wf["sharpe_selected"] == wf["sharpe_all"]).all()                # identical rule -> identical result
    v = walk_forward_verdict(wf)
    assert v["folds"] == 4 and v["adopt"] is False                         # ties never adopt


def test_adf_and_half_life():
    rng = np.random.default_rng(1)
    ar = np.zeros(3000)
    for i in range(1, 3000):
        ar[i] = 0.9 * ar[i - 1] + rng.normal()
    rw = np.cumsum(rng.normal(size=3000))
    assert adf_stat(ar) < -2.86 < adf_stat(rw)
    assert half_life(ar) == pytest.approx(-math.log(2) / math.log(0.9), rel=0.25)


def test_carry_decomposition_adds_up_to_the_sleeve():
    rng = np.random.default_rng(2)
    idx = pd.date_range("2021-01-01", periods=2000, freq="4h", tz="UTC")
    spot = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.01, 2000))), index=idx)
    perp = spot * (1 + rng.normal(0, 0.0005, 2000))
    fund = pd.Series(np.where(np.arange(2000) % 600 < 300, 0.0003, -0.00005), index=idx)
    sl = carry_sleeve(spot, perp, fund)
    d = carry_decomposition(spot, perp, fund, sl)["total"]
    assert d["funding"] + d["basis"] + d["costs"] == pytest.approx(sl["ret"].sum(), abs=1e-9)
    assert d["entries"] >= 1
