"""Amendment 2 of the forward protocol (research_log/forward_protocol_ensemble_div10_amendment_2.md):
R1-R9 of the final review behave exactly as written, the earlier protocol artefacts are byte-identical
(LITERAL hashes, not only the mutable registry note), the boundaries are unchanged and the frozen
candidate/benchmark are untouched. Synthetic data only; no network, no forward data."""

import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from crypto_ai.research import forward_eval as FE
from crypto_ai.research import forward_eval_a2 as A2

ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "research_log"

# ---- R2: literal SHA-256 pins ---------------------------------------------------------------------------------
# Earlier artefacts (frozen before Amendment 2; must never change).
PINNED_EARLIER = {
    "research_log/forward_protocol_ensemble_div10.md": "152c21c4bc91e4c24c7d16794634099d0d935235a65dff796039b146d8b277da",
    "research_log/forward_protocol_ensemble_div10.json": "0dc9852d83c376693729114fb79ca62207b370ad63fda50d53b1af642ed70aa2",
    "research_log/forward_protocol_ensemble_div10_amendment_1.md": "dc495b4381248c609d8fa1b80452a6807733620279044bf32fa5c427d3107cf3",
    "research_log/forward_protocol_ensemble_div10_v2.json": "829dcf7d7c61df6ee6106cc5c93b3b4a0689b613e908b87215197880c71feaf4",
    "crypto_ai/research/forward_eval.py": "1f2e2999c448d2dd5094dabfbfbbe86702801774bd90517cfd19e63a1b1f0eb7",
    "research_log/forward_audit/audit2_results.json": "d8331da418fc29fb7fd35bd3d5a4e953837abdc292cc4ea394f1d3816e848faf",
    "research_log/forward_audit/audit2_gap_precision.json": "b2c2b05c8f1aceedd27410afaa45fd81f7f7b336a7537a0f0ce9b46f3dd185c0",
}
# Amendment-2 artefacts (filled at registration; see PINNED_A2_FILE).
PINNED_A2_FILE = LOG / "forward_amendment2" / "PINNED_SHA256.json"


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _reg():
    return [json.loads(l) for l in (LOG / "experiments.jsonl").read_text().splitlines() if l.strip()]


def test_r2_earlier_artefacts_pinned_literally():
    for rel, h in PINNED_EARLIER.items():
        got = _sha(ROOT / rel)
        assert got.startswith(h), rel


def test_r2_amendment2_artefacts_pinned_literally():
    pins = json.loads(PINNED_A2_FILE.read_text())
    assert set(pins) >= {"research_log/forward_protocol_ensemble_div10_amendment_2.md",
                         "research_log/forward_protocol_ensemble_div10_v3.json",
                         "crypto_ai/research/forward_eval_a2.py",
                         "research_log/forward_amendment2/a2_validation.py",
                         "research_log/forward_amendment2/a2_validation_results.json",
                         "research_log/forward_protocol_final_independent_review.md"}
    for rel, h in pins.items():
        assert _sha(ROOT / rel) == h, rel
    # the pin file itself is pinned by a literal in this test file AND in the registry line
    assert _sha(PINNED_A2_FILE) == PINNED_A2_FILE_SHA256


PINNED_A2_FILE_SHA256 = "99c43fe65db4673fc3de6646848ee4115cb6e74c5d2acd42c6f0502d1c4ea216"


def test_r2_registry_append_only_and_amendment2_registered():
    reg = _reg()
    runs = [e["run"] for e in reg]
    i1 = runs.index("forward-protocol-ensemble-div10-20261130")
    i2 = runs.index("forward-protocol-ensemble-div10-amendment-1-20261130")
    i3 = runs.index("forward-protocol-ensemble-div10-amendment-2-20261130")
    assert i1 < i2 < i3 and runs.count("forward-protocol-ensemble-div10-amendment-2-20261130") == 1
    e = reg[i3]
    assert e["n_trials"] == 0 and _sha(PINNED_A2_FILE) in e["note"]
    # the registry up to and including the Amendment-1 line is byte-identical to its registered state
    lines = (LOG / "experiments.jsonl").read_bytes().splitlines(keepends=True)
    assert hashlib.sha256(b"".join(lines[:i2 + 1])).hexdigest() == REGISTRY_PREFIX_SHA256


REGISTRY_PREFIX_SHA256 = "c06df186984306946312eb001e9ada32306b283240c8f03bcaacfc9fae9a34ac"


def test_v3_criteria_file_equals_code():
    v3 = json.loads((LOG / "forward_protocol_ensemble_div10_v3.json").read_text())
    assert v3 == json.loads(json.dumps(A2.criteria_dict(), sort_keys=True))


def test_candidate_and_benchmark_untouched():
    from crypto_ai.research import league
    entries = {e.name: e for e in league.load_league()}
    c = entries[FE.CANDIDATE]
    assert c.code_hash == FE.CODE_HASH and c.spec_hash == FE.SPEC_HASH
    assert str(c.registered_at).startswith("2026-11-28 20:00")
    for name in (FE.CANDIDATE, FE.BENCHMARK):
        assert league.verify_entry(entries[name]) == {"spec_unchanged": True, "code_unchanged": True}
    assert not any(Path(p).name.startswith("forward_eval") for p in league.CODE_FILES)


def test_boundaries_and_alpha_family_unchanged():
    v2 = json.loads((LOG / "forward_protocol_ensemble_div10_v2.json").read_text())
    b = FE.boundaries()
    assert FE.ALPHA == 0.035 and round(b["c1"], 4) == v2["c1"] and round(b["c2"], 4) == v2["c2"]
    assert A2.criteria_dict()["unchanged_from_v2"]["c1"] == v2["c1"]
    assert A2.criteria_dict()["unchanged_from_v2"]["start"] == "2026-11-28 20:00:00+00:00"


# ---- helpers ------------------------------------------------------------------------------------------------
def _iid(T, mu=0.0, seed=1):
    return np.random.default_rng(seed).standard_normal(T) * 0.01 + mu


def _ar(T, phi, mu=0.0, seed=2):
    rng = np.random.default_rng(seed)
    u = rng.standard_normal(T + 500)
    x = np.zeros_like(u)
    for t in range(1, len(u)):
        x[t] = phi * x[t - 1] + u[t]
    return x[500:] * 0.01 + mu


NO_DAMAGE = {"triggered": False, "consistent": True}


# ---- R1 / R5: interim ---------------------------------------------------------------------------------------
def test_r1_harm_z_is_warning_only():
    d = _iid(182, mu=-0.004)                                         # strongly negative: z << -2.326
    assert FE.hac_z(d)["z"] <= A2.HARM_Z_WARNING
    r = A2.decide_interim(d, n_trades=40, missing_share=0.0, damage=NO_DAMAGE)
    assert r["harm_warning_z"] and r["decision"] != A2.STOP_HARD and "harm" not in r["decision"]
    assert FE.decide_interim(FE.hac_z(d)["z"], FE.information(182), False) == "stop: harm"   # A1 behaviour kept for traceability
    rec = A2.evaluation_record("interim", d, 182, 40, 0.0, NO_DAMAGE)
    assert rec["harm_warning_z"] and rec["decision"] == r["decision"]
    assert rec["amendment_1_record"]["decision"] == "stop: harm"      # the A1 record is preserved, not operative


def test_r1_hard_stop_is_the_only_binding_harm_stop_and_ignores_r5():
    d = _iid(182, mu=0.002)
    for trades, miss in ((0, 0.0), (40, 0.5), (40, 0.0)):
        r = A2.decide_interim(d, trades, miss, {"triggered": True, "consistent": False})
        assert r["decision"] == A2.STOP_HARD and r["hard_stop"]


def test_r5_interim_requires_15_trades_and_5pct_missing():
    d = _iid(182, mu=-0.004)                                          # would be futile and a warning
    assert A2.decide_interim(d, 14, 0.0, NO_DAMAGE)["decision"] == A2.CONTINUE_NOT_INFORMATIVE
    assert A2.decide_interim(d, 15, 0.051, NO_DAMAGE)["decision"] == A2.CONTINUE_NOT_INFORMATIVE
    r = A2.decide_interim(d, 15, 0.05, NO_DAMAGE)
    assert r["informative"] and r["decision"] == A2.STOP_FUTILITY
    assert A2.decide_interim(d, 14, 0.0, NO_DAMAGE)["harm_warning_z"]   # the warning is still reported
    good = _iid(182, mu=0.003)
    assert A2.decide_interim(good, 20, 0.0, NO_DAMAGE)["decision"] == A2.CONTINUE


def test_r5_futility_uses_unchanged_conditional_power():
    d = _iid(182, mu=-0.0005, seed=7)
    r = A2.decide_interim(d, 30, 0.0, NO_DAMAGE)
    assert r["conditional_power"] == pytest.approx(FE.conditional_power(FE.hac_z(d)["z"], FE.information(182)))


# ---- R3: Rule R ---------------------------------------------------------------------------------------------
def test_r3_statistics_match_definitions():
    d = _ar(365, 0.4)
    assert A2.hac_z_lags(d, FE.nw_lags(365)) == pytest.approx(FE.hac_z(d)["z"], rel=1e-12)
    w = A2.weekly_sums(d)
    assert len(w) == 52 and w[0] == pytest.approx(d[:7].sum()) and w[-1] == pytest.approx(d[357:364].sum())
    e = d - d.mean()
    rho = float(e[1:] @ e[:-1]) / float(e @ e)
    a1 = 4 * rho ** 2 / ((1 - rho) ** 2 * (1 + rho) ** 2)
    assert A2.andrews_lags(d) == min(math.floor(1.1447 * (a1 * 365) ** (1 / 3)), 365 // 4)
    assert A2.acf1(d) == pytest.approx(rho)


def test_r3_inactive_at_low_dependence():
    d = _iid(365)
    rr = A2.rule_r(d)
    assert not rr["rule_active"] and rr["z_used"] == FE.hac_z(d)["z"] and rr["z_andrews"] is None


def test_r3_active_takes_minimum_of_three():
    d = _ar(730, 0.45, mu=0.002)
    rr = A2.rule_r(d)
    assert 0.30 < rr["acf1"] <= 0.60 and rr["rule_active"] and not rr["dependence_out_of_range"]
    assert rr["z_used"] == min(rr["z_nw_auto"], rr["z_andrews"], rr["z_weekly"])
    assert rr["z_weekly"] == pytest.approx(FE.hac_z(A2.weekly_sums(d))["z"])


def test_r3_out_of_range_is_not_decidable_at_every_look():
    d = _ar(730, 0.85, mu=0.01)                                       # huge mean, but ACF(1) > 0.6
    assert A2.rule_r(d)["dependence_out_of_range"]
    l1 = A2.decide_look(1, d[:365], 365, 100, 0.0, NO_DAMAGE)
    assert l1["decision"] == A2.NOT_DECIDABLE_LOOK1 and l1["not_decidable_reason"] == A2.NOT_DECIDABLE_DEPENDENCE
    l2 = A2.decide_look(2, d, 730, 100, 0.0, NO_DAMAGE, first_look_held=False, t1_obs=365)
    assert l2["decision"] == A2.INCONCLUSIVE


def test_r3_boundaries_unchanged_in_look_decisions():
    """Amendment 2 decisions use exactly FE.decide_look (registered boundaries) applied to z_used."""
    for seed, mu in ((11, 0.0), (12, 0.0015), (13, 0.003)):
        d1 = _iid(365, mu=mu, seed=seed)
        rr = A2.rule_r(d1)
        assert A2.decide_look(1, d1, 365, 100, 0.0, NO_DAMAGE)["decision"] == FE.decide_look(1, rr["z_used"], 365, 100, 0.0, t1_obs=365)
        d2 = _iid(730, mu=mu, seed=seed)
        rr2 = A2.rule_r(d2)
        for held in (True, False):
            assert A2.decide_look(2, d2, 730, 100, 0.0, NO_DAMAGE, first_look_held=held, t1_obs=365)["decision"] == \
                FE.decide_look(2, rr2["z_used"], 730, 100, 0.0, held, t1_obs=365, t2_obs=730)


# ---- R6: final undecidable -> inconclusive -----------------------------------------------------------------------
def test_r6_final_not_decidable_is_inconclusive():
    d = _iid(730, mu=0.01)
    assert A2.decide_look(2, d, 730, 29, 0.0, NO_DAMAGE, t1_obs=365)["decision"] == A2.INCONCLUSIVE
    assert A2.decide_look(2, d, 730, 100, 0.06, NO_DAMAGE, t1_obs=365)["decision"] == A2.INCONCLUSIVE
    assert A2.decide_look(2, d, 729, 100, 0.0, NO_DAMAGE, t1_obs=365)["decision"] == A2.INCONCLUSIVE
    assert A2.decide_look(2, d, 730, 100, 0.0, NO_DAMAGE, t1_obs=365, freeze_ok=False)["decision"] == A2.INCONCLUSIVE
    assert A2.decide_look(2, d, 730, 100, 0.0, NO_DAMAGE, t1_obs=365)["decision"] == "success"
    rec = A2.evaluation_record("look2", d, 730, 29, 0.0, NO_DAMAGE, t1_obs=365)
    assert rec["decision"] == A2.INCONCLUSIVE
    assert rec["final_outcome_rules"] == {"if_final_not_decidable": "inconclusive", "extension_of_window": False,
                                          "repeat_test_same_window": False, "candidate_or_benchmark_reselection": False}
    assert A2.decide_look(1, d[:365], 365, 29, 0.0, NO_DAMAGE)["decision"] == A2.NOT_DECIDABLE_LOOK1


def test_hard_stop_ends_formal_evaluation():
    d = _iid(730, mu=0.01)
    assert A2.decide_look(2, d, 730, 100, 0.0, {"triggered": True, "consistent": False}, t1_obs=365)["decision"] == A2.STOP_HARD


# ---- R7: data freeze ----------------------------------------------------------------------------------------
def test_r7_freeze_times():
    assert str(A2.freeze_timestamp(182)) == "2027-06-06 00:00:00+00:00"
    assert str(A2.freeze_timestamp(365)) == "2027-12-06 00:00:00+00:00"
    assert str(A2.freeze_timestamp(730)) == "2028-12-05 00:00:00+00:00"


def test_r7_manifest_rules(tmp_path):
    f = tmp_path / "BTCUSDT-4h-2027-11-28.zip"
    f.write_bytes(b"synthetic")
    ok = A2.freeze_manifest(365, [f], "2027-12-06 00:00", acquired_at={str(f): "2027-12-01 10:00"})
    assert ok["look_end"] == "2027-11-29 00:00:00+00:00" and ok["data_freeze"] == "2027-12-06 00:00:00+00:00"
    assert ok["files"][0]["sha256"] == hashlib.sha256(b"synthetic").hexdigest() and A2.verify_freeze(ok)
    with pytest.raises(ValueError, match="precedes the data freeze"):
        A2.freeze_manifest(365, [f], "2027-12-05 23:59", acquired_at={str(f): "2027-12-01"})
    with pytest.raises(ValueError, match="after the data freeze"):
        A2.freeze_manifest(365, [f], "2027-12-10", acquired_at={str(f): "2027-12-06 00:00:01"})
    f.write_bytes(b"synthetic + data added later")                  # never add data to an evaluated window
    assert not A2.verify_freeze(ok)


def test_r7_freeze_recorded_in_evaluation_record(tmp_path):
    f = tmp_path / "x.zip"
    f.write_bytes(b"x")
    m = A2.freeze_manifest(365, [f], "2027-12-07", acquired_at={str(f): "2027-12-02"})
    rec = A2.evaluation_record("look1", _iid(365), 365, 100, 0.01, NO_DAMAGE, freeze=m)
    assert rec["data_freeze"]["look_end"] and rec["data_freeze"]["evaluated_at"] and rec["missing_bar_share"] == 0.01
    assert A2.evaluation_record("look1", _iid(365), 365, 100, 0.0, NO_DAMAGE, freeze_ok=False)["decision"] == A2.NOT_DECIDABLE_LOOK1


# ---- R8: hard-stop semantics --------------------------------------------------------------------------------
def test_r8_semantics_and_mismatch_does_not_cancel():
    s = A2.HARD_STOP_SEMANTICS
    assert s["permanent"] is True and "OR" in s["trigger"] and "overshoot" in s and "4h" in s["detection"]
    idx = pd.date_range("2026-11-28 16:00", periods=4, freq="4h", tz="UTC")
    eq = pd.Series([10_000.0] * 4, index=idx)
    dmg = FE.damage_check(eq, 10_000, halted_bars=[str(idx[3])])         # engine flag only
    assert dmg["triggered"] and not dmg["consistent"]
    assert A2.decide_interim(_iid(182), 50, 0.0, dmg)["decision"] == A2.STOP_HARD
    over = pd.Series([10_000, 12_000, 8_400.0], index=idx[1:])           # 30% at detection: overshoot reported
    d2 = FE.damage_check(over, 10_000)
    assert d2["triggered"] and d2["max_drawdown_forward"] == pytest.approx(0.30)


# ---- R4 / R9 ------------------------------------------------------------------------------------------------
def test_r4_operating_characteristics_labelled_and_old_kept():
    oc = A2.OPERATING_CHARACTERISTICS
    assert set(oc) == {"historical_amendment_1_synthetic", "real_data_bootstrap_amendment_1_rules", "expected_amendment_2"}
    assert oc["real_data_bootstrap_amendment_1_rules"]["SR1.0"]["interim_futility"] == pytest.approx(0.172, abs=1e-3)
    assert FE.SIM_DIAGNOSTICS["SR1.0"]["false_futility"] == [0.077, 0.116]      # historical values not overwritten
    assert A2.EXPECTED_OC_A2 and A2.EXPECTED_OC_A2["source"].endswith("a2_validation_results.json")


def test_r9_disclosure_present():
    txt = (LOG / "forward_protocol_ensemble_div10_amendment_2.md").read_text()
    for s in ("2026-11-29 00:00 UTC", "data_cache/velocity", "not used by the candidate", "superseded"):
        assert s in txt, s
