import numpy as np
import pandas as pd
import pytest

from crypto_ai.data import synthetic_ohlcv
from crypto_ai.research.league import Entry, register, load_league, standings
from crypto_ai.research.simulate import SimConfig
from crypto_ai.research.xs_tournament import XSTournament
from crypto_ai.research.xsection import (PORTFOLIO_DEFAULTS, XS_REGISTRY, Panel, combined_score,
                                         simulate_xs)


@pytest.fixture(scope="module")
def universe():
    return {f"T{i}": synthetic_ohlcv(1500, "4h", seed=10 + i) for i in range(6)}


@pytest.mark.parametrize("name", sorted(XS_REGISTRY))
def test_xs_factor_is_causal(universe, name):
    full = Panel.from_universe(universe)
    cut = 900
    part = Panel(full.close.iloc[:cut], full.volume.iloc[:cut])
    f = XS_REGISTRY[name]()
    a = f.score(part).replace([np.inf, -np.inf], np.nan)
    b = f.score(full).replace([np.inf, -np.inf], np.nan).iloc[:cut]
    pd.testing.assert_frame_equal(a.fillna(0), b.fillna(0), atol=1e-9)
    assert theory_ok(XS_REGISTRY[name])


def theory_ok(cls):
    return bool(cls.theory) and set(cls.space) <= set(cls.defaults)


def test_simulate_xs_long_only_and_costs(universe):
    panel = Panel.from_universe(universe)
    score = combined_score([XS_REGISTRY["xs_momentum"]()], panel)
    ret, gross = simulate_xs(score, panel, {**PORTFOLIO_DEFAULTS, "top_k": 2}, 2190)
    assert gross.max() <= 1.0 + 1e-9 and gross.min() >= 0
    free, _ = simulate_xs(score, panel, {**PORTFOLIO_DEFAULTS, "top_k": 2}, 2190, cost_bps=0)
    assert free.sum() > ret.sum()  # costs are charged


def test_market_filter_reduces_exposure(universe):
    panel = Panel.from_universe(universe)
    score = combined_score([XS_REGISTRY["xs_low_vol"]()], panel)
    _, g0 = simulate_xs(score, panel, PORTFOLIO_DEFAULTS, 2190)
    _, g1 = simulate_xs(score, panel, {**PORTFOLIO_DEFAULTS, "market_ma": 200}, 2190)
    assert g1.mean() < g0.mean()


def test_xs_tournament_keeps_test_unseen(universe, tmp_path):
    t = XSTournament(universe, 2190, tmp_path, generations=2, elites=4, teams=3, immigrants=3, mutations=1)
    champ = t.run()
    final = t.finalize(champ, include_test=False)
    assert "test" not in final and final["n_trials"] > len(XS_REGISTRY)
    assert (tmp_path / "champion.json").exists()


def test_league_scores_only_after_registration(universe, tmp_path):
    path = tmp_path / "league.json"
    tokens = list(universe)
    mid = str(universe["T0"].index[1200])
    register(Entry("bench", "benchmark", {"type": "equal_weight"}, tokens, "4h", mid), path)
    register(Entry("cash", "benchmark", {"type": "cash"}, tokens, "4h", mid), path)
    register(Entry("ts", "timeseries", {"strategies": [{"name": "momentum", "params": {}}]}, tokens, "4h", mid), path)
    register(Entry("xs", "cross_sectional", {"factors": [{"name": "xs_momentum", "params": {}}],
                                             "portfolio": PORTFOLIO_DEFAULTS}, tokens, "4h", mid), path)
    with pytest.raises(ValueError):
        register(Entry("ts", "timeseries", {}, tokens, "4h", mid), path)
    table = standings(load_league(path), universe, SimConfig())
    assert set(table["bars"]) == {299}  # 1500 bars, registered at bar 1200
    assert table.loc[table["name"] == "cash", "return"].item() == 0
    close = pd.DataFrame({s: d["close"] for s, d in universe.items()})
    ew = (1 + close.pct_change().mean(axis=1).iloc[1201:]).prod() - 1
    assert abs(table.loc[table["name"] == "bench", "return"].item() - ew) < 1e-9
