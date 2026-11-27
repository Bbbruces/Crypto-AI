"""Guards principle 10: frozen forward-league candidates must never be re-scored
with different rules. Every registered candidate is replayed on fixed synthetic
data with its frozen engine and must reproduce the recorded golden numbers exactly.

If this test fails, something changed in engine v1, in a strategy/factor used by a
frozen candidate, or in the synthetic data generator. Do not update the golden file
to make it pass: put the change in a new engine version or a new strategy instead.
"""

import json
from pathlib import Path

import numpy as np
import pytest

from crypto_ai.data import synthetic_ohlcv
from crypto_ai.research.engines import v1
from crypto_ai.research.league import entry_returns, load_league

GOLDEN = Path(__file__).parent / "golden" / "league_v1.json"
LEAGUE = Path(__file__).resolve().parents[1] / "forward" / "league.json"


def _universe(tokens):
    return {t: synthetic_ohlcv(1400, "4h", seed=100 + i) for i, t in enumerate(sorted(tokens))}


def replay():
    out = {}
    sim = v1.SimConfig(bars_per_year=2190, target_vol=0.4, band=0.15, cost_bps=15.0)
    for e in load_league(LEAGUE):
        ret, expo = entry_returns(e, _universe(e.tokens), sim)
        out[e.name] = {"engine": e.engine_version, "sum_ret": float(np.nansum(ret.to_numpy())),
                       "sum_abs_expo": float(np.nansum(np.abs(expo.to_numpy()))), "n": int(len(ret))}
    return out


def test_frozen_candidates_reproduce_golden_results():
    golden = json.loads(GOLDEN.read_text())
    current = replay()
    assert set(golden) <= set(current), "a frozen league entry disappeared"
    for name, g in golden.items():
        c = current[name]
        assert c["engine"] == g["engine"] and c["n"] == g["n"], name
        assert c["sum_ret"] == pytest.approx(g["sum_ret"], rel=1e-9, abs=1e-12), name
        assert c["sum_abs_expo"] == pytest.approx(g["sum_abs_expo"], rel=1e-9, abs=1e-12), name


def test_registrations_are_unchanged():
    entries = {e.name: e for e in load_league(LEAGUE)}
    golden = json.loads(GOLDEN.read_text())
    for name in golden:
        assert entries[name].registered_at == "2026-11-26 16:00:00+00:00"
