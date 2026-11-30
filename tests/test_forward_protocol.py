"""Pre-registered forward evaluation (research_log/forward_protocol_ensemble_div10.md, v1) as amended by
forward_protocol_ensemble_div10_amendment_1.md (C1-C4). The registered criteria cannot change unnoticed,
the boundaries and alpha allocation are correct, the C2/C3/C4 rules behave exactly as written, and the
frozen candidate is untouched. Synthetic data only."""

import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from crypto_ai.research import forward_eval as FE

ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "research_log"
PROTO_V1 = LOG / "forward_protocol_ensemble_div10.md"
CRIT_V1 = LOG / "forward_protocol_ensemble_div10.json"
AMEND = LOG / "forward_protocol_ensemble_div10_amendment_1.md"
CRIT_V2 = LOG / "forward_protocol_ensemble_div10_v2.json"
CODE = ROOT / "crypto_ai" / "research" / "forward_eval.py"


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _reg():
    return [json.loads(l) for l in (LOG / "experiments.jsonl").read_text().splitlines() if l.strip()]


# ---- registration and integrity ------------------------------------------------------------------------
def test_v2_criteria_file_equals_code():
    assert json.loads(CRIT_V2.read_text()) == json.loads(json.dumps(FE.criteria_dict(), sort_keys=True))


def test_v1_files_unchanged_and_still_registered():
    e = [x for x in _reg() if x["run"] == "forward-protocol-ensemble-div10-20261130"]
    assert len(e) == 1
    assert _sha(PROTO_V1) == "152c21c4bc91e4c24c7d16794634099d0d935235a65dff796039b146d8b277da" and _sha(PROTO_V1) in e[0]["note"]
    assert _sha(CRIT_V1) == "0dc9852d83c376693729114fb79ca62207b370ad63fda50d53b1af642ed70aa2" and _sha(CRIT_V1) in e[0]["note"]


def test_amendment_registered_with_current_hashes():
    e = [x for x in _reg() if x["run"] == "forward-protocol-ensemble-div10-amendment-1-20261130"]
    assert len(e) == 1 and e[0]["n_trials"] == 0
    for p in (AMEND, CRIT_V2, CODE):
        assert _sha(p) in e[0]["note"], p.name


def test_frozen_candidate_and_benchmark_untouched():
    from crypto_ai.research import league
    entries = {e.name: e for e in league.load_league()}
    c = entries[FE.CANDIDATE]
    assert c.code_hash == FE.CODE_HASH and c.spec_hash == FE.SPEC_HASH
    assert str(c.registered_at).startswith("2026-11-28 20:00") and c.benchmark == FE.BENCHMARK
    for name in (FE.CANDIDATE, FE.BENCHMARK):
        assert league.verify_entry(entries[name]) == {"spec_unchanged": True, "code_unchanged": True}
    assert not any(Path(p).name == "forward_eval.py" for p in league.CODE_FILES)   # outside the code manifest
    assert c.spec["initial_cash"] == 10000.0


# ---- C1: boundaries and alpha allocation ---------------------------------------------------------------
def test_c1_boundaries_and_alpha_allocation():
    b = FE.boundaries()
    assert FE.ALPHA == 0.035 and FE.ALPHA_TARGET == 0.05 and FE.ALPHA_V1 == 0.05
    assert round(b["c1"], 3) == 2.763 and round(b["c2"], 3) == 1.824
    assert b["alpha1"] == pytest.approx(0.0028668, abs=1e-6)
    assert b["alpha1"] + b["alpha2_incremental"] == pytest.approx(0.035, abs=1e-12)
    assert b["alpha_total"] == pytest.approx(0.035, abs=1e-6)
    nl = FE.boundaries(first_look_held=False)
    assert nl["c2"] == pytest.approx(1.8119, abs=1e-4) and nl["alpha_total"] == 0.035
    assert FE.spend(1.0) == pytest.approx(0.035, abs=1e-12)


def test_c1_type_one_error_of_the_boundaries_by_simulation():
    b = FE.boundaries()
    rng = np.random.default_rng(11)
    n = 1_000_000
    z1 = rng.standard_normal(n)
    z2 = math.sqrt(0.5) * z1 + math.sqrt(0.5) * rng.standard_normal(n)
    a = np.mean((z1 >= b["c1"]) | ((z1 < b["c1"]) & (z2 >= b["c2"])))
    assert abs(a - 0.035) < 4 * math.sqrt(0.035 * 0.965 / n)


def test_c1_recorded_calibration_upper_bounds_below_target():
    d = FE.SIM_DIAGNOSTICS
    assert set(d["type1_gs_by_scenario"]) == {"iid", "ar1_01", "ar1_03", "garch", "t3", "combo"}
    assert all(v["ci95_upper"] < FE.ALPHA_TARGET for v in d["type1_gs_by_scenario"].values())
    assert d["type1_ar03_with_5pct_missing_days"]["ci95_upper"] < FE.ALPHA_TARGET
    res = json.loads((LOG / "forward_audit" / "audit2_results.json").read_text())
    assert res["alpha_nominal"] == 0.035 and abs(res["forward_eval"]["c2"] - FE.boundaries()["c2"]) < 1e-9


# ---- C2: information timing ----------------------------------------------------------------------------
def test_c2_calendar_looks_and_observed_information():
    assert str(FE.look_end(182).date()) == "2027-05-30"
    assert str(FE.look_end(365).date()) == "2027-11-29"
    assert str(FE.look_end(730).date()) == "2028-11-28"
    assert FE.information(365) == 0.5 and FE.information(800) == 1.0
    crit = FE.criteria_dict()
    assert crit["looks_calendar_days"] == [365, 730] and "observed" in crit["information"]


def test_c2_final_boundary_uses_actual_correlation():
    planned = FE.boundaries()
    assert planned["rho"] == pytest.approx(math.sqrt(0.5))
    gap = FE.boundaries(FE.information(350), rho=math.sqrt(350 / 690))
    assert gap["c1"] > planned["c1"] and gap["alpha1"] < planned["alpha1"]
    assert gap["alpha1"] + FE.p_cont_then_cross(gap["c1"], gap["c2"], gap["rho"]) == pytest.approx(0.035, abs=1e-6)
    # decide_look uses the actual schedule when given
    c2_gap = gap["c2"]
    assert FE.decide_look(2, c2_gap + 1e-6, 730, 50, 0.01, t1_obs=350, t2_obs=690) == "success"


# ---- C3: trades, missing bars, hard stop ---------------------------------------------------------------
def _synthetic_histories(seed=5, end="2027-01-15", drift=0.0004, vol=0.02):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2026-09-01", end, freq="4h", tz="UTC")
    H = {}
    for s in ("BTC", "ETH", "SOL"):
        c = 100 * np.exp(np.cumsum(rng.normal(drift, vol, len(idx))))
        H[s] = pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1e6}, index=idx)
    return H


def test_c3_extract_matches_engine_run_and_counts_trades():
    from crypto_ai.research import league
    e = {x.name: x for x in league.load_league()}[FE.CANDIDATE]
    H = _synthetic_histories()
    a = league.engine_run(e, H)
    b = FE._extract(e, H)
    assert np.allclose(a["equity"].to_numpy(), b["equity"].to_numpy(), rtol=0, atol=1e-9)   # exact parity
    assert b["trades_at_start"] == 0 and b["trades_forward"] > 0                         # no trading before START
    cut = FE._extract(e, H, end="2026-12-15")
    assert 0 <= cut["trades_forward"] <= b["trades_forward"]
    assert cut["equity"].index.max() < pd.Timestamp("2026-12-15", tz="UTC")


def test_c3_missing_bar_denominator():
    end = pd.Timestamp("2026-12-09", tz="UTC")                                   # 10 calendar days
    H = _synthetic_histories(end="2026-12-08 20:00")
    full = FE.missing_bar_share(H, end)
    assert full["expected"] == 3 * 6 * 10 and full["missing"] == 0
    H["SOL"] = H["SOL"].drop(H["SOL"].index[(H["SOL"].index >= "2026-12-03") & (H["SOL"].index < "2026-12-04")])
    H["ETH"].loc["2026-12-05 08:00", "close"] = np.nan
    part = FE.missing_bar_share(H, end)
    assert part["missing"] == 6 + 1 and part["share"] == pytest.approx(7 / 180)


def test_c3_damage_reference_frequency_and_no_bypass():
    idx = pd.date_range("2026-11-28 12:00", periods=12, freq="4h", tz="UTC")       # 2 pre-start bars
    eq = pd.Series([10_000, 10_000, 11_000, 12_000, 10_500, 9_000, 8_990, 9_500, 9_600, 9_700, 9_800, 9_900.0], index=idx)
    d = FE.damage_check(eq, 10_000)
    assert d["triggered"] and d["first_bar_drawdown"] == str(idx[5])              # 1 - 9000/12000 = 25.0% (>= rule, as the engine)
    assert d["max_drawdown_forward"] == pytest.approx(1 - 8_990 / 12_000)
    assert not FE.damage_check(eq, 10_000, end=idx[5])["triggered"]               # window before the trigger
    # a data gap (missing bars) cannot hide it: the catch-up bar carries the drop (8990 -> 25.08%)
    gap = eq.drop(idx[4:6])
    assert FE.damage_check(gap, 10_000)["triggered"]
    # reference starts at initial cash, not at the first forward equity
    small = pd.Series([9_500, 9_000, 7_600.0], index=idx[3:6])                       # forward bars only
    assert not FE.damage_check(small, 10_000)["triggered"]                        # 24% < 25%
    small = pd.Series([9_500, 9_000, 7_400.0], index=idx[3:6])
    assert FE.damage_check(small, 10_000)["triggered"]                            # 26% from the initial-cash ATH
    # engine flag alone also triggers (and the mismatch is flagged)
    ok = pd.Series([10_000.0] * 4, index=idx[:4])
    r = FE.damage_check(ok, 10_000, halted_bars=[str(idx[3])])
    assert r["triggered"] and not r["consistent"]


def test_c3_daily_returns_observed_days():
    idx = pd.date_range("2026-11-28 20:00", "2026-12-02 20:00", freq="4h", tz="UTC")
    eq = pd.Series(np.linspace(10_000, 10_500, len(idx)), index=idx)
    eq = eq.drop(eq.index[(eq.index >= "2026-11-30") & (eq.index < "2026-12-01")])     # one day missing
    d = FE.daily_returns(eq)
    assert list(d.index.strftime("%Y-%m-%d")) == ["2026-11-29", "2026-12-01", "2026-12-02"]   # never filled
    assert d.iloc[0] == pytest.approx(eq.loc["2026-11-29 20:00"] / eq.loc["2026-11-28 20:00"] - 1)
    assert d.iloc[1] == pytest.approx(eq.loc["2026-12-01 20:00"] / eq.loc["2026-11-29 20:00"] - 1)   # catch-up


# ---- decisions -----------------------------------------------------------------------------------------
def test_interim_can_never_declare_success_and_rules():
    assert FE.decide_interim(10.0, 0.25, halted=False) == "continue"
    assert FE.decide_interim(0.5, 0.25, halted=True) == "stop: harm"
    assert FE.decide_interim(-2.4, 0.25, halted=False) == "stop: harm"
    assert FE.decide_interim(-1.0, 0.25, halted=False) == "stop: futility"     # CP 0.073 < 10% at alpha 0.035
    assert FE.conditional_power(-1.0, 182 / 730) == pytest.approx(0.0727, abs=0.001)


def test_decisions_and_decidability_floor():
    assert FE.decide_look(1, 5.0, 364, 100, 0.0).startswith("not decidable")
    assert FE.decide_look(1, 5.0, 365, 29, 0.0).startswith("not decidable")
    assert FE.decide_look(2, 5.0, 730, 100, 0.0501) == "not decidable"
    assert FE.decide_look(2, 5.0, 729, 100, 0.0) == "not decidable"                  # final look needs day 730
    assert FE.decide_look(2, 5.0, 730, 100, 0.0, t1_obs=365, t2_obs=365) == "not decidable"
    assert FE.decide_look(1, 2.763, 365, 30, 0.0) == "success"
    assert FE.decide_look(1, 2.762, 365, 30, 0.0) == "continue"
    assert FE.decide_look(2, 1.825, 730, 30, 0.0) == "success"
    assert FE.decide_look(2, 1.823, 730, 30, 0.0) == "not successful"
    assert FE.decide_look(2, 1.813, 730, 30, 0.0, first_look_held=False) == "success"


def test_hac_statistic_and_lag_rule():
    assert (FE.nw_lags(365), FE.nw_lags(730)) == (5, 6)
    rng = np.random.default_rng(3)
    x = rng.normal(0.001, 0.02, 730)
    r = FE.hac_z(x)
    assert r["T"] == 730 and r["lags"] == 6 and np.isfinite(r["z"]) and np.isfinite(r["lr_var_ratio"])
    ar = np.zeros(730)
    e = rng.normal(0, 0.02, 730)
    for t in range(1, 730):
        ar[t] = 0.5 * ar[t - 1] + e[t]
    ar += 0.001
    iid_z = ar.mean() / (ar.std(ddof=1) / math.sqrt(730))
    assert abs(FE.hac_z(ar)["z"]) < abs(iid_z) and FE.hac_z(ar)["lr_var_ratio"] > 1.5
    assert FE.autocorr(ar)[0] == pytest.approx(0.5, abs=0.1)


# ---- C4: evaluation record -----------------------------------------------------------------------------
def test_c4_evaluation_record_fields():
    rng = np.random.default_rng(9)
    daily = rng.normal(0.0005, 0.02, 365)
    dmg = {"triggered": False}
    need = {"conditional_power", "futility_stop", "harm_stop", "autocorr", "missing_bar_share", "trades",
            "decidable", "sim_diagnostics", "decision", "damage", "T_obs", "information", "lr_var_ratio"}
    for kind in ("interim", "look1", "look2", "monthly"):
        rec = FE.evaluation_record(kind, daily, 365 if kind != "interim" else 182, 40, 0.01, dmg, t1_obs=365)
        assert need <= set(rec), kind
        assert len(rec["autocorr"]) == FE.ACF_LAGS and rec["sim_diagnostics"] == FE.SIM_DIAGNOSTICS
    assert FE.evaluation_record("monthly", daily, 30, 3, 0.0, dmg)["z"] is None          # no z outside looks
    harm = FE.evaluation_record("interim", daily[:182], 182, 10, 0.0, {"triggered": True})
    assert harm["harm_stop"] and harm["decision"] == "stop: harm"
    nd = FE.evaluation_record("look1", daily, 365, 10, 0.0, dmg)
    assert not nd["decidable"] and nd["decision"].startswith("not decidable")
