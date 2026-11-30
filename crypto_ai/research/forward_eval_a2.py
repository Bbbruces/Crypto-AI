"""Amendment 2 of the pre-registered forward evaluation of "BIN ensemble gediversifieerd (10)".

Protocol chain (append-only; earlier artefacts are never edited):
  v1          research_log/forward_protocol_ensemble_div10.md (+ .json)
  Amendment 1 research_log/forward_protocol_ensemble_div10_amendment_1.md (+ _v2.json, forward_eval.py)
  Amendment 2 research_log/forward_protocol_ensemble_div10_amendment_2.md (+ _v3.json, THIS module)

This module does NOT modify `forward_eval.py` (the Amendment-1 code, hash-pinned). It imports the frozen
statistics, boundaries, extraction and damage reconstruction from there and replaces only the DECISION layer,
implementing requirements R1-R9 of research_log/forward_protocol_final_independent_review.md:

  R1  interim HAC-z harm (z <= -2.326) is a reported WARNING only; the 25% hard stop is the only binding harm stop
  R3  Rule R at every formal look (ACF(1) > 0.30 -> z_R = min(z_NW, z_Andrews, z_weekly); ACF(1) > 0.60 ->
      not decidable); alpha-spending boundaries unchanged
  R4  operating characteristics, labelled by source (OPERATING_CHARACTERISTICS)
  R5  interim z-based decisions need >= 15 forward trades and <= 5% missing bars, else
      "continue (interim not informative)"
  R6  final look not decidable -> "inconclusive" (no extension, no re-test, no reselection)
  R7  data freeze: data acquired no later than look end + 7 days; frozen and hash-pinned
  R8  hard-stop semantics (engine flag OR reconstructed drawdown at 4h closes; permanent; may overshoot)

Nothing here downloads data or touches the candidate, the benchmark, the engine or the league.
"""

from __future__ import annotations

import hashlib
import math
from pathlib import Path

import numpy as np

from . import forward_eval as FE

AMENDMENT = 2

# ---- R1 / R5: interim ---------------------------------------------------------------------------------------
HARM_Z_WARNING = FE.HARM_Z                    # -2.326: reported warning only (R1), never a stop
INTERIM_MIN_TRADES = 15                       # R5
INTERIM_MAX_MISSING_BAR_SHARE = FE.MAX_MISSING_BAR_SHARE   # R5 (0.05)

# ---- R3: Rule R ---------------------------------------------------------------------------------------------
ACF_RULE_THRESHOLD = 0.30                     # ACF(1) > 0.30 -> conservative statistic z_R
ACF_UNDECIDABLE = 0.60                        # ACF(1) > 0.60 -> look not decidable (outside the calibrated range)
WEEK = 7                                      # weekly sums: consecutive groups of 7 observed daily returns
ANDREWS_RHO_CLIP = 0.97
ANDREWS_CONST = 1.1447                        # Andrews (1991), Bartlett kernel

# ---- R7: data freeze ----------------------------------------------------------------------------------------
DATA_FREEZE_DAYS = 7

# ---- outcome labels ---------------------------------------------------------------------------------------
CONTINUE_NOT_INFORMATIVE = "continue (interim not informative)"
STOP_HARD = "stop: harm (25% hard stop)"
STOP_FUTILITY = "stop: futility (non-binding)"
CONTINUE = "continue"
INCONCLUSIVE = "inconclusive"
NOT_DECIDABLE_DEPENDENCE = "not decidable (dependence outside the calibrated range)"
NOT_DECIDABLE_LOOK1 = "not decidable (look 1 skipped; alpha carried to the final look)"


# ---- R3: the statistics -------------------------------------------------------------------------------------
def _finite(r) -> np.ndarray:
    r = np.asarray(r, float)
    return r[np.isfinite(r)]


def acf1(daily) -> float:
    """Sample lag-1 autocorrelation of the observed daily returns (same estimator as FE.autocorr)."""
    return FE.autocorr(daily, 1)[0]


def andrews_lags(daily) -> int:
    """Andrews (1991) AR(1) plug-in bandwidth for the Bartlett kernel: floor(1.1447 (a1 T)^(1/3)),
    a1 = 4 rho^2 / ((1-rho)^2 (1+rho)^2), rho = sample ACF(1) clipped to [-0.97, 0.97]; capped at T // 4."""
    r = _finite(daily)
    T = len(r)
    e = r - r.mean()
    g0 = float(e @ e) / T
    rho = float(e[1:] @ e[:-1]) / T / g0 if g0 > 0 else 0.0
    rho = min(max(rho, -ANDREWS_RHO_CLIP), ANDREWS_RHO_CLIP)
    a1 = 4 * rho ** 2 / ((1 - rho) ** 2 * (1 + rho) ** 2)
    return int(min(math.floor(ANDREWS_CONST * (a1 * T) ** (1 / 3)), T // 4))


def hac_z_lags(daily, lags: int) -> float:
    """One-sided HAC z of the mean (Bartlett kernel) with a GIVEN number of lags (same estimator as FE.hac_z)."""
    r = _finite(daily)
    T = len(r)
    if T < 2 or r.std() == 0:
        return float("nan")
    e = r - r.mean()
    s = float(e @ e) / T
    for k in range(1, lags + 1):
        s += 2 * (1 - k / (lags + 1)) * float(e[k:] @ e[:-k]) / T
    return float(r.mean() / math.sqrt(s / T)) if s > 0 else float("nan")


def weekly_sums(daily) -> np.ndarray:
    """Non-overlapping sums of consecutive groups of 7 observed daily returns, starting at the first observed
    day of the window; a trailing remainder of < 7 days is dropped."""
    r = _finite(daily)
    W = len(r) // WEEK
    return r[:W * WEEK].reshape(W, WEEK).sum(axis=1)


def rule_r(daily) -> dict:
    """R3, applied at every formal look to that look's observed daily returns.
    ACF(1) <= 0.30: z_used = registered NW-auto HAC z (FE.hac_z).
    ACF(1)  > 0.30: z_used = min(z_NW-auto, z_Andrews-AR(1), z_weekly-NW-auto).
    ACF(1)  > 0.60: the look is not decidable (dependence outside the calibrated range)."""
    st = FE.hac_z(daily)
    a = acf1(daily)
    out = {"acf1": a, "z_nw_auto": st["z"], "lags_nw_auto": st["lags"], "z_andrews": None, "lags_andrews": None,
           "z_weekly": None, "weeks": None, "rule_active": False, "dependence_out_of_range": False, "z_used": st["z"]}
    if not np.isfinite(a) or not np.isfinite(st["z"]):
        out["z_used"] = float("nan")
        return out
    if a > ACF_RULE_THRESHOLD:
        L = andrews_lags(daily)
        w = weekly_sums(daily)
        zw = FE.hac_z(w)["z"]
        za = hac_z_lags(daily, L)
        out.update(z_andrews=za, lags_andrews=L, z_weekly=zw, weeks=len(w), rule_active=True)
        cands = [z for z in (st["z"], za, zw) if z is not None and np.isfinite(z)]
        out["z_used"] = min(cands) if len(cands) == 3 else float("nan")   # all three required
    if a > ACF_UNDECIDABLE:
        out["dependence_out_of_range"] = True
    return out


# ---- R1 / R5: interim ---------------------------------------------------------------------------------------
def decide_interim(daily, n_trades: int, missing_share: float, damage: dict) -> dict:
    """Interim at calendar day 182 (no efficacy decision ever).
    1. The 25% hard stop (engine flag OR reconstructed drawdown; FE.damage_check) is binding regardless of
       anything else (R1, R5, R8).
    2. z-based decisions only when >= 15 forward trades and <= 5% missing bars (R5); otherwise
       'continue (interim not informative)'.
    3. Futility (conditional power < 0.10 under SR 1.0; non-binding, unchanged) uses the registered NW-auto z.
    4. z <= -2.326 is a reported harm WARNING, never a stop (R1)."""
    st = FE.hac_z(daily)
    z = st["z"]
    t = FE.information(st["T"])
    informative = (n_trades >= INTERIM_MIN_TRADES and missing_share <= INTERIM_MAX_MISSING_BAR_SHARE
                   and bool(np.isfinite(z)))
    cp = FE.conditional_power(z, t) if informative and t < 1 else float("nan")
    warning = bool(np.isfinite(z) and z <= HARM_Z_WARNING)
    if damage.get("triggered"):
        decision = STOP_HARD
    elif not informative:
        decision = CONTINUE_NOT_INFORMATIVE
    elif cp < FE.FUTILITY_CP:
        decision = STOP_FUTILITY
    else:
        decision = CONTINUE
    return {"decision": decision, "z": z, "information": t, "conditional_power": cp, "informative": informative,
            "harm_warning_z": warning, "harm_warning_threshold": HARM_Z_WARNING,
            "hard_stop": bool(damage.get("triggered"))}


# ---- R3 / R6: formal looks ----------------------------------------------------------------------------------
def decide_look(look: int, daily, n_days: int, n_trades: int, missing_share: float, damage: dict,
                first_look_held: bool = True, t1_obs: int | None = None, freeze_ok: bool = True) -> dict:
    """Formal look 1 (calendar day 365) or 2 (calendar day 730, final).
    Order: hard stop (permanent; the candidate is no longer formally evaluated) -> data freeze complete (R7)
    -> Rule R (R3) -> Amendment-1 decidability and boundaries (unchanged, FE.decide_look) -> R6 labelling."""
    rr = rule_r(daily)
    T = len(_finite(daily))
    rec = {"look": look, "rule_r": rr, "T_obs": T, "z_used": rr["z_used"]}
    if damage.get("triggered"):
        rec["decision"] = STOP_HARD
        return rec
    nd = None
    if not freeze_ok:
        nd = "data freeze incomplete"
    elif rr["dependence_out_of_range"]:
        nd = NOT_DECIDABLE_DEPENDENCE
    if nd is None:
        d = FE.decide_look(look, rr["z_used"], n_days, n_trades, missing_share, first_look_held,
                           t1_obs=t1_obs if look == 2 else T, t2_obs=T if look == 2 else None)
        if d.startswith("not decidable"):
            nd = d
        else:
            rec["decision"] = d
            return rec
    rec["not_decidable_reason"] = nd
    rec["decision"] = INCONCLUSIVE if look == 2 else NOT_DECIDABLE_LOOK1
    return rec


def final_outcome_rules() -> dict:
    """R6, recorded verbatim with every final record."""
    return {"if_final_not_decidable": INCONCLUSIVE, "extension_of_window": False, "repeat_test_same_window": False,
            "candidate_or_benchmark_reselection": False}


# ---- R7: data freeze ----------------------------------------------------------------------------------------
def freeze_timestamp(look_days: int):
    """Data-freeze time of a look: look end (exclusive, UTC) + 7 calendar days."""
    import pandas as pd
    return FE.look_end(look_days) + pd.Timedelta(days=DATA_FREEZE_DAYS)


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def freeze_manifest(look_days: int, files, evaluated_at, acquired_at: dict | None = None) -> dict:
    """R7. Builds the frozen-data inventory of an evaluation. `files` are the source files that make up the
    evaluation dataset; `acquired_at` maps a file to the time it was obtained (default: its mtime).
    Every file must have been acquired no later than the freeze time; the evaluation itself must run at or
    after the freeze time. Raises ValueError otherwise (data after the freeze is never used, and an
    evaluation cannot pre-empt the freeze)."""
    import pandas as pd
    look_end = FE.look_end(look_days)
    freeze = freeze_timestamp(look_days)
    ev = FE._ts(evaluated_at)
    if ev < freeze:
        raise ValueError(f"evaluation at {ev} precedes the data freeze {freeze}")
    inv = []
    for f in sorted(Path(x) for x in files):
        acq = (acquired_at or {}).get(str(f))
        acq = FE._ts(acq) if acq is not None else pd.Timestamp(f.stat().st_mtime, unit="s", tz="UTC")
        if acq > freeze:
            raise ValueError(f"{f} acquired at {acq}, after the data freeze {freeze}")
        inv.append({"file": str(f), "sha256": _sha256(f), "bytes": f.stat().st_size, "acquired_at": str(acq)})
    return {"look_days": look_days, "look_end": str(look_end), "data_freeze": str(freeze), "evaluated_at": str(ev),
            "files": inv}


def verify_freeze(manifest: dict) -> bool:
    """R7: a re-evaluation of an already evaluated window must use byte-identical files (no data added later)."""
    for item in manifest["files"]:
        p = Path(item["file"])
        if not p.exists() or _sha256(p) != item["sha256"]:
            return False
    return True


# ---- R8: hard-stop semantics (documentation of FE.damage_check; no change to the engine) --------------------
HARD_STOP_SEMANTICS = {
    "detection": "at 4h candle closes (engine marks; intrabar lows are not used, intrabar_stops = false)",
    "overshoot": "the realised drawdown at detection can exceed 25%",
    "trigger": "engine halted flag OR reconstructed drawdown >= 25% from the all-time-high equity",
    "permanent": True,
    "consistency": "consistent = false does not cancel a trigger; triggered = true with consistent = false is a valid stop",
    "engine_unchanged": "RiskManager / engine risk management are frozen and not modified",
}


# ---- R4: operating characteristics, labelled by source --------------------------------------------------------
OPERATING_CHARACTERISTICS: dict = {
    "historical_amendment_1_synthetic": {
        "source": "research_log/forward_audit/audit2_results.json (synthetic DGPs; Amendment-1 interim rules)",
        "values": "FE.SIM_DIAGNOSTICS (unchanged, kept for traceability)"},
    "real_data_bootstrap_amendment_1_rules": {
        "source": "research_log/forward_review/review_interim_results.json (stationary bootstrap, mean block 20, "
                  "candidate's demeaned development daily returns, re-centred to SR 0/1/2)",
        "SR0.0": {"interim_harm": 0.1788, "interim_futility": 0.22685, "success_with_interim": 0.02485},
        "SR1.0": {"interim_harm": 0.0477, "interim_futility": 0.17185, "success_with_interim": 0.2129},
        "SR2.0": {"interim_harm": 0.0, "interim_futility": 0.02375, "success_with_interim": 0.78545}},
    "expected_amendment_2": {
        "source": "research_log/forward_amendment2/a2_validation_results.json",
        "values": "filled from that run (see EXPECTED_OC_A2)"},
}
EXPECTED_OC_A2: dict = {
    "demean_all_days|SR0.0": {
        "final_no_formal_decision_hard_stop_or_not_decidable": 0.4084,
        "interim_futility_stop": 0.2828,
        "interim_harm_warning": 0.0975,
        "interim_not_informative_lt15_trades": 0.1621,
        "look1_not_decidable": 0.1396,
        "no_formal_decision_hard_stop_by_730": 0.4084,
        "success_if_futility_followed": 0.0239,
        "success_ignoring_futility": 0.0253
    },
    "demean_all_days|SR1.0": {
        "final_no_formal_decision_hard_stop_or_not_decidable": 0.0243,
        "interim_futility_stop": 0.1433,
        "interim_harm_warning": 0.0198,
        "interim_not_informative_lt15_trades": 0.1646,
        "look1_not_decidable": 0.0789,
        "no_formal_decision_hard_stop_by_730": 0.0243,
        "success_if_futility_followed": 0.2192,
        "success_ignoring_futility": 0.2302
    },
    "demean_all_days|SR2.0": {
        "final_no_formal_decision_hard_stop_or_not_decidable": 0.0001,
        "interim_futility_stop": 0.0201,
        "interim_harm_warning": 0.0,
        "interim_not_informative_lt15_trades": 0.1721,
        "look1_not_decidable": 0.0806,
        "no_formal_decision_hard_stop_by_730": 0.0,
        "success_if_futility_followed": 0.7853,
        "success_ignoring_futility": 0.7937
    },
    "method": "stationary bootstrap (mean block 20) of (daily net return, daily fill count) jointly from the development split; two H0 centrings; hard stop approximated on daily closes (lower bound)",
    "shift_nonzero_days|SR0.0": {
        "final_no_formal_decision_hard_stop_or_not_decidable": 0.2734,
        "interim_futility_stop": 0.2851,
        "interim_harm_warning": 0.0445,
        "interim_not_informative_lt15_trades": 0.1621,
        "look1_not_decidable": 0.1225,
        "no_formal_decision_hard_stop_by_730": 0.2734,
        "success_if_futility_followed": 0.0129,
        "success_ignoring_futility": 0.0135
    },
    "shift_nonzero_days|SR1.0": {
        "final_no_formal_decision_hard_stop_or_not_decidable": 0.0173,
        "interim_futility_stop": 0.1336,
        "interim_harm_warning": 0.0084,
        "interim_not_informative_lt15_trades": 0.1646,
        "look1_not_decidable": 0.0789,
        "no_formal_decision_hard_stop_by_730": 0.0173,
        "success_if_futility_followed": 0.2223,
        "success_ignoring_futility": 0.2318
    },
    "shift_nonzero_days|SR2.0": {
        "final_no_formal_decision_hard_stop_or_not_decidable": 0.0001,
        "interim_futility_stop": 0.0343,
        "interim_harm_warning": 0.0001,
        "interim_not_informative_lt15_trades": 0.1721,
        "look1_not_decidable": 0.0806,
        "no_formal_decision_hard_stop_by_730": 0.0,
        "success_if_futility_followed": 0.7327,
        "success_ignoring_futility": 0.7472
    },
    "source": "research_log/forward_amendment2/a2_validation_results.json",
    "type1_real_structure_max": 0.0317,
    "type1_rule_r_synthetic_max_upper_ci95": 0.0453
}


def evaluation_record(kind: str, daily, calendar_days: int, n_trades: int, missing_share: float, damage: dict,
                      first_look_held: bool = True, t1_obs: int | None = None, freeze: dict | None = None,
                      freeze_ok: bool = True) -> dict:
    """Amendment-2 evaluation record: the Amendment-1 record (FE.evaluation_record, unchanged, kept under
    'amendment_1_record' for traceability) plus the Amendment-2 decision, Rule R, the harm warning, the data
    freeze and the labelled operating characteristics. The Amendment-2 decision is the operative one."""
    base = FE.evaluation_record(kind, daily, calendar_days, n_trades, missing_share, damage, first_look_held, t1_obs)
    rec = {"amendment": AMENDMENT, "kind": kind, "calendar_days": calendar_days, "trades": n_trades,
           "missing_bar_share": missing_share, "damage": damage, "hard_stop_semantics": HARD_STOP_SEMANTICS,
           "autocorr": base["autocorr"], "lr_var_ratio": base["lr_var_ratio"], "T_obs": base["T_obs"],
           "information": base["information"], "sharpe": base["sharpe"],
           "operating_characteristics": OPERATING_CHARACTERISTICS, "expected_oc_a2": EXPECTED_OC_A2,
           "amendment_1_record": base}
    if freeze is not None:
        rec["data_freeze"] = freeze
    if kind == "interim":
        it = decide_interim(daily, n_trades, missing_share, damage)
        rec.update(interim=it, decision=it["decision"], harm_warning_z=it["harm_warning_z"])
    elif kind in ("look1", "look2"):
        lk = decide_look(1 if kind == "look1" else 2, daily, calendar_days, n_trades, missing_share, damage,
                         first_look_held, t1_obs, freeze_ok)
        st = FE.hac_z(daily)
        rec.update(look=lk, decision=lk["decision"],
                   harm_warning_z=bool(np.isfinite(st["z"]) and st["z"] <= HARM_Z_WARNING))
        if kind == "look2":
            rec["final_outcome_rules"] = final_outcome_rules()
    else:
        rec.update(decision="descriptive only", harm_warning_z=None)
    return rec


def criteria_dict() -> dict:
    """The Amendment-2 registered numbers (the v3 JSON next to the amendment must equal this)."""
    v2 = FE.criteria_dict()
    v2.pop("sim_diagnostics")
    return {"version": 3, "amends": ["forward_protocol_ensemble_div10.md (v1)",
                                     "forward_protocol_ensemble_div10_amendment_1.md (v2)"],
            "unchanged_from_v2": v2,
            "R1_interim_harm_z": {"threshold": HARM_Z_WARNING, "role": "reported warning only, never a stop"},
            "R1_binding_harm_stop": {"hard_drawdown": FE.HARM_DRAWDOWN, "trigger": HARD_STOP_SEMANTICS["trigger"]},
            "R3_rule_r": {"acf1_threshold": ACF_RULE_THRESHOLD, "acf1_not_decidable": ACF_UNDECIDABLE,
                          "z_r": "min(z_NW_auto, z_Andrews_AR1, z_weekly_NW_auto)",
                          "andrews": f"floor({ANDREWS_CONST} (a1 T)^(1/3)), a1 = 4 rho^2/((1-rho)^2 (1+rho)^2), "
                                     f"rho clipped to +-{ANDREWS_RHO_CLIP}, cap T//4",
                          "weekly": "non-overlapping sums of 7 consecutive observed daily returns, remainder dropped",
                          "applies_to": "every formal look (look 1, look 2); not the interim",
                          "boundaries": "unchanged (alpha-spending family, nominal alpha, c1, c2 rule)"},
            "R5_interim_min_trades": INTERIM_MIN_TRADES, "R5_interim_max_missing_bar_share": INTERIM_MAX_MISSING_BAR_SHARE,
            "R5_interim_otherwise": CONTINUE_NOT_INFORMATIVE,
            "R6_final": final_outcome_rules(),
            "R7_data_freeze_days_after_look_end": DATA_FREEZE_DAYS,
            "R8_hard_stop_semantics": HARD_STOP_SEMANTICS,
            "interim_futility": {"conditional_power": FE.FUTILITY_CP, "sr_alternative": FE.SR_ALT,
                                 "binding": False, "requires": "R5 conditions"}}
