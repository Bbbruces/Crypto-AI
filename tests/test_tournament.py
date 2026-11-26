import json

import numpy as np
import pandas as pd

from crypto_ai.backtest import run_backtest
from crypto_ai.data import synthetic_ohlcv
from crypto_ai.research.simulate import SimConfig, metrics, pnl, positions
from crypto_ai.research.stats import deflated_sharpe, expected_max_sharpe, sharpe_pvalue
from crypto_ai.research.tournament import Tournament, TournamentConfig, null_universe
from crypto_ai.strategies import REGISTRY


def test_zoo_has_at_least_50_theory_based_agents():
    assert len(REGISTRY) >= 50
    for name, cls in REGISTRY.items():
        assert cls.theory, f"{name} has no theory reference"
        assert set(cls.space) <= set(cls.defaults), name


def test_positions_long_only_band_and_costs():
    close = np.linspace(100, 120, 300)
    sig = np.ones(300)
    pos = positions(sig, close, SimConfig(band=0.15, max_leverage=1.0))
    assert pos.min() >= 0 and pos.max() <= 1.0
    assert (np.abs(np.diff(pos))[np.abs(np.diff(pos)) > 0] >= 0.15 - 1e-12).all()
    short = positions(-sig, close, SimConfig())
    assert (short == 0).all()
    r = pnl(np.array([0, 1, 1, 0.0]), np.array([100, 100, 110, 110.0]), cost_bps=10)
    assert np.allclose(r, [0, -0.001, 0.10, -0.001])


def test_expected_max_sharpe_grows_with_trials():
    assert expected_max_sharpe(1000, 0.01) > expected_max_sharpe(10, 0.01) > 0


def test_deflated_sharpe_separates_luck_from_skill():
    rng = np.random.default_rng(0)
    noise = rng.normal(0, 0.01, 2000)
    skill = rng.normal(0.003, 0.01, 2000)
    assert deflated_sharpe(noise, 500, 0.001) < 0.5
    assert deflated_sharpe(skill, 500, 0.001) > 0.95
    assert sharpe_pvalue(skill) < 0.01


def test_null_universe_keeps_volatility_but_removes_drift():
    df = synthetic_ohlcv(2000, "4h", seed=1)
    fake = null_universe({"X": df})["X"]
    r_real = np.log(df["close"]).diff().dropna()
    r_fake = np.log(fake["close"]).diff().dropna()
    assert abs(r_real.std() - r_fake.std()) / r_real.std() < 0.01
    assert abs(r_fake.mean()) < 1e-12
    assert (fake["high"] >= fake["low"]).all()


def _small_tournament(tmp_path):
    universe = {f"S{i}": synthetic_ohlcv(1500, "4h", seed=i) for i in range(3)}
    t = Tournament(universe, SimConfig(), TournamentConfig(generations=2, workers=1, elites=5,
                                                           teams=5, immigrants=5), tmp_path)
    return t, t.run()


def test_tournament_never_looks_at_test_period_during_evolution(tmp_path):
    t, champ = _small_tournament(tmp_path)
    assert len(t.evaluated) > len(REGISTRY)
    assert all("test" not in c.scores for c in t.evaluated.values())
    final = t.finalize(champ)
    assert "test" in final["champion"]["scores"]
    assert set(final["verdict"]) >= {"profitable_system", "validation_survives_deflation"}


def test_champion_file_runs_in_the_live_agent_network(tmp_path, cfg):
    t, champ = _small_tournament(tmp_path)
    t.save(t.finalize(champ))
    spec = json.loads((tmp_path / "champion.json").read_text())
    assert spec["weighting"] == "equal" and spec["strategies"]
    cfg.strategies.champion_file = str(tmp_path / "champion.json")
    result = run_backtest(synthetic_ohlcv(1200, "4h", seed=9), cfg)
    assert len(result.curve) > 100
    for f in ("leaderboard.csv", "generations.csv", "theories.csv", "result.json"):
        assert (tmp_path / f).exists()
