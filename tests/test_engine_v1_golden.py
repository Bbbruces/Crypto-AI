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
import pandas as pd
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
        if e.engine_version != 1:
            continue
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
    golden = json.loads(GOLDEN.read_text()) | json.loads(GOLDEN_V2.read_text())
    for name in golden:
        assert entries[name].registered_at in ("2026-11-26 16:00:00+00:00", "2026-11-27 20:00:00+00:00")


GOLDEN_V2 = Path(__file__).parent / "golden" / "league_v2.json"


def replay_v2():
    """Engine-v2 entries (core engine) replayed on fixed synthetic data per symbol."""
    from dataclasses import replace

    from crypto_ai.research.league import binance_benchmark_returns, engine_returns
    out = {}
    for e in load_league(LEAGUE):
        if e.kind not in ("engine", "binance_benchmark"):
            continue
        hist = {s.replace("USDT", ""): synthetic_ohlcv(1300, "4h", seed=200 + i)
                for i, s in enumerate(e.spec["symbols"])}
        reg = str(next(iter(hist.values())).index[1000])
        fn = engine_returns if e.kind == "engine" else binance_benchmark_returns
        ret, expo = fn(replace(e, registered_at=reg), hist)
        fwd = ret[ret.index > pd.Timestamp(reg)]
        out[e.name] = {"engine": e.engine_version, "sum_ret_forward": float(np.nansum(fwd.to_numpy())),
                       "sum_abs_expo": float(np.nansum(np.abs(expo.to_numpy()))), "n": int(len(ret))}
    return out


def test_engine_v2_entries_reproduce_golden_results():
    golden = json.loads(GOLDEN_V2.read_text())
    current = replay_v2()
    assert set(golden) <= set(current), "a frozen engine-v2 league entry disappeared"
    for name, g in golden.items():
        c = current[name]
        assert c["n"] == g["n"], name
        assert c["sum_ret_forward"] == pytest.approx(g["sum_ret_forward"], rel=1e-9, abs=1e-12), name
        assert c["sum_abs_expo"] == pytest.approx(g["sum_abs_expo"], rel=1e-9, abs=1e-12), name
