"""Phase C: frozen registration with hashes, config snapshot and benchmark comparison."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from crypto_ai.data import synthetic_ohlcv
from crypto_ai.research import league as L

ROOT = Path(__file__).resolve().parents[1]
SPEC = json.loads((ROOT / "candidates" / "ensemble_div10.json").read_text())


def test_existing_entries_are_written_back_unchanged(tmp_path):
    original = (ROOT / "forward" / "league.json").read_text()
    entries = L.load_league(ROOT / "forward" / "league.json")
    L.save_league(entries, tmp_path / "l.json")
    old = json.loads(original)
    new = json.loads((tmp_path / "l.json").read_text())
    assert new[:len(old)] == old or new == old          # no field added to older entries


def test_register_engine_freezes_everything(tmp_path):
    path = tmp_path / "league.json"
    hist = {"BTC": synthetic_ohlcv(400, seed=1), "ETH": synthetic_ohlcv(400, seed=2)}
    L.register(L.Entry("bench", "engine", {"strategies": ["momentum"], "symbols": ["BTCUSDT"]}, [], "4h",
                       str(hist["BTC"].index[-1]), engine_version=2), path)
    e = L.register_engine("cand", SPEC, "test", "bench", path=path, histories=hist)
    assert e.registered_at == str(min(d.index[-1] for d in hist.values()))
    assert e.spec_hash == L.spec_hash(SPEC) and e.code_hash == L.code_hash()
    assert e.config_snapshot["portfolio"]["weighting"] == "ensemble"
    assert e.config_snapshot["_code_manifest"] and L.verify_entry(e) == {"spec_unchanged": True, "code_unchanged": True}
    stored = json.loads(path.read_text())[-1]
    assert stored["benchmark"] == "bench" and stored["spec_hash"] == e.spec_hash
    with pytest.raises(ValueError):
        L.register_engine("cand", SPEC, "again", "bench", path=path, histories=hist)
    with pytest.raises(ValueError):
        L.register_engine("other", SPEC, "x", "does-not-exist", path=path, histories=hist)
    tampered = L.Entry(**{**stored, "spec": {**SPEC, "target_vol": 0.5}})
    assert L.verify_entry(tampered)["spec_unchanged"] is False


def test_same_risk_and_execution_as_all_70_except_target_vol():
    base = [e for e in L.load_league(ROOT / "forward" / "league.json") if e.name == "BIN alle 70 gelijk (spot)"][0]
    a, b = L.config_snapshot(base.spec), L.config_snapshot(SPEC)
    assert a["execution"] == b["execution"] and a["perps"] == b["perps"] and a["market"] == b["market"]
    diff = {k for k in a["risk"] if a["risk"][k] != b["risk"][k]}
    assert diff == {"target_annual_vol"} and b["risk"]["target_annual_vol"] == 0.25
    assert b["portfolio"]["ensemble"]["members"] == SPEC["strategies"] and len(SPEC["strategies"]) == 10


def test_vol_normalised_is_a_rescaling_of_the_candidate_only():
    idx = pd.date_range("2027-01-01", periods=500, freq="4h", tz="UTC")
    rng = np.random.default_rng(0)
    bench = pd.Series(rng.normal(0.0005, 0.02, 500), index=idx)
    cand = pd.Series(rng.normal(0.0003, 0.01, 500), index=idx)
    vn = L.vol_normalised(cand, bench, 2190)
    scaled = cand * (bench.std() / cand.std())
    assert vn["volnorm_return"] == pytest.approx(float((1 + scaled).prod() - 1))
    act = L._actual(cand, 2190)
    assert act["realized_vol"] == pytest.approx(cand.std(ddof=0) * np.sqrt(2190))   # same convention as the league metrics


def test_engine_run_reports_costs_after_registration_only():
    hist = {"BTC": synthetic_ohlcv(600, seed=3)}
    spec = {"strategies": ["momentum", "breakout"], "symbols": ["BTCUSDT"], "target_vol": 0.4}
    early = L.engine_run(L.Entry("x", "engine", spec, [], "4h", str(hist["BTC"].index[200]), engine_version=2), hist)
    late = L.engine_run(L.Entry("x", "engine", spec, [], "4h", str(hist["BTC"].index[-1]), engine_version=2), hist)
    assert early["traded"] > 0 and early["costs"] > 0
    assert late["traded"] == 0 and late["costs"] == 0
