"""Amendment 2 validation (development data only, no network, no forward data).

A  boundaries unchanged (vs the registered v2 JSON) and corr(Z1, Z2)
B  Rule R type-I error, AR(1) 0.0/0.1/0.3/0.4/0.5/0.6, 40,000 paths each, independent vectorised code
   (research_log/forward_review/review_stats.py), incl. ACF(1) > 0.60 -> look not decidable and, if look 1 is
   not decidable, the final boundary for 'look 1 not held'; Wilson 95% CIs
B2 parity: the production module forward_eval_a2.decide_look reproduces the vectorised decision path by path
C  power cost of Rule R (registered statistic vs Amendment 2)
D  conditional-power formula vs Monte Carlo of the B-process
E  operating characteristics on the candidate's OWN structure: stationary bootstrap that resamples
   (daily net return, daily fill count) JOINTLY from the development split (pseudo start 2018-06-30,
   data < 2023-01-01), demeaned and re-centred to SR 0/1/2. Amendment-1 rules vs Amendment-2 rules
   (interim informative only with >= 15 trades; harm z = warning; Rule R; >= 30 trades per look; final not
   decidable -> inconclusive). The hard stop is approximated on DAILY closes (it is checked on 4h closes in the
   protocol), so the hard-stop rate is a lower bound.
F  missing whole days with the IMPLEMENTATION semantics (a missing day's return is merged into the next
   observed day), boundaries from the actual schedule, Rule R.
Writes a2_validation_results.json. No performance metric of the candidate is reported."""

from __future__ import annotations

import dataclasses
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REV = ROOT / "research_log" / "forward_review"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(REV))
from crypto_ai.research import forward_eval as FE, forward_eval_a2 as A2, league  # noqa: E402
from review_stats import hac, acf1, weekly, ar1, wilson, ncdf  # noqa: E402
from review_realdata import load, independent_fills  # noqa: E402

SEED = 20301130
OUT = Path(__file__).parent / "a2_validation_results.json"
PSEUDO = "2018-06-30 20:00:00+00:00"
N = 40_000


def z_rule(X):
    """Vectorised Rule R on a window: returns (z_registered, z_used, acf1, out_of_range)."""
    z, _ = hac(X)
    za, _ = hac(X, "andrews_ar1")
    zw, _ = hac(weekly(X))
    a = acf1(X)
    zu = np.where(a > A2.ACF_RULE_THRESHOLD, np.minimum.reduce([z, za, zw]), z)
    return z, zu, a, a > A2.ACF_UNDECIDABLE


def gs_a2(X, c1, c2_held, c2_not_held, ok1=None, ok2=None, n1=365):
    """Amendment-2 group-sequential decision (no interim): look 1 on the first n1 observations, look 2 on all."""
    z1r, z1, a1, oor1 = z_rule(X[:, :n1])
    z2r, z2, a2, oor2 = z_rule(X)
    held = ~oor1 if ok1 is None else (~oor1 & ok1)
    dec2 = ~oor2 if ok2 is None else (~oor2 & ok2)
    rej1 = held & (z1 >= c1)
    c2 = np.where(held, c2_held, c2_not_held)
    rej = rej1 | (~rej1 & dec2 & (z2 >= c2))
    reg = (z1r >= c1) | ((z1r < c1) & (z2r >= c2_held))
    return rej, reg, {"look1_not_decidable": float((~held).mean()), "final_not_decidable": float((~dec2).mean()),
                      "rule_active_final": float((a2 > A2.ACF_RULE_THRESHOLD).mean()), "z1": z1r, "z2": z2r}


def stationary_bootstrap_idx(N_src, n_paths, T, mean_block, rng):
    p = 1.0 / mean_block
    idx = np.empty((n_paths, T), dtype=np.int64)
    idx[:, 0] = rng.integers(0, N_src, n_paths)
    for t in range(1, T):
        new = rng.random(n_paths) < p
        idx[:, t] = np.where(new, rng.integers(0, N_src, n_paths), (idx[:, t - 1] + 1) % N_src)
    return idx


def main():
    t0 = time.time()
    res = {"seed": SEED}
    b = FE.boundaries()
    bn = FE.boundaries(first_look_held=False)
    v2 = json.loads((ROOT / "research_log" / "forward_protocol_ensemble_div10_v2.json").read_text())
    c1, c2, c2n = b["c1"], b["c2"], bn["c2"]
    res["A_boundaries"] = {"c1": c1, "c2": c2, "c2_look1_not_held": c2n, "alpha_total": b["alpha_total"],
                           "equal_to_registered_v2": round(c1, 4) == v2["c1"] and round(c2, 4) == v2["c2"]
                           and round(c2n, 4) == v2["c2_if_look1_not_held"]}

    # parity harness only: memoise the (deterministic) boundary computation; production code is unchanged
    import functools
    FE.boundaries = functools.lru_cache(maxsize=None)(FE.boundaries)
    # ---- B: Rule R size ----------------------------------------------------------------------------------
    size = {}
    for k, phi in enumerate((0.0, 0.1, 0.3, 0.4, 0.5, 0.6)):
        X = ar1(N, 730, phi, np.random.default_rng(SEED + k))
        rej, reg, info = gs_a2(X, c1, c2, c2n)
        size[f"ar_{phi}"] = {"amendment2": float(rej.mean()), "amendment2_ci95": wilson(int(rej.sum()), N),
                             "registered_a1": float(reg.mean()), "registered_a1_ci95": wilson(int(reg.sum()), N),
                             "corr_z1_z2": float(np.corrcoef(info["z1"], info["z2"])[0, 1]),
                             **{k_: v for k_, v in info.items() if k_ not in ("z1", "z2")}}
        print("B", phi, {k_: (round(v, 4) if isinstance(v, float) else v) for k_, v in size[f"ar_{phi}"].items()}, flush=True)
        if k == 0:
            res["A_boundaries"]["corr_z1_z2_iid"] = size["ar_0.0"]["corr_z1_z2"]
        # B2: production-code parity on the first 1,500 paths
        n_par = 600
        prod = np.zeros(n_par, bool)
        for i in range(n_par):
            l1 = A2.decide_look(1, X[i, :365], 365, 100, 0.0, {})
            held = l1["decision"] in ("success", "continue")
            if l1["decision"] == "success":
                prod[i] = True
                continue
            l2 = A2.decide_look(2, X[i], 730, 100, 0.0, {}, first_look_held=held, t1_obs=365)
            prod[i] = l2["decision"] == "success"
        size[f"ar_{phi}"]["production_parity_paths"] = n_par
        size[f"ar_{phi}"]["production_parity_mismatches"] = int((prod != rej[:n_par]).sum())
    res["B_rule_r_size"] = size
    res["B_max_upper_ci_amendment2"] = max(v["amendment2_ci95"][1] for v in size.values())
    OUT.write_text(json.dumps(res, indent=1))

    # ---- C: power cost -----------------------------------------------------------------------------------
    pw = {}
    for k, (phi, sr) in enumerate(((0.0, 1.0), (0.0, 2.0), (0.3, 2.0), (0.4, 2.0), (0.5, 2.0))):
        X = ar1(10_000, 730, phi, np.random.default_rng(SEED + 100 + k), sr=sr)
        rej, reg, _ = gs_a2(X, c1, c2, c2n)
        pw[f"ar_{phi}_SR{sr}"] = {"registered_a1": float(reg.mean()), "amendment2": float(rej.mean())}
    res["C_power"] = pw
    print("C", pw, flush=True)

    # ---- D: conditional power ----------------------------------------------------------------------------
    t = 182 / 730
    rng = np.random.default_rng(SEED + 200)
    cpd = {}
    for z in (-1.0, 0.0, 1.0):
        mc = float(((z * math.sqrt(t) + math.sqrt(2) * (1 - t) + math.sqrt(1 - t) * rng.standard_normal(2_000_000)) >= c2).mean())
        cpd[str(z)] = {"forward_eval": FE.conditional_power(z, t), "mc": mc}
    res["D_conditional_power"] = cpd

    # ---- E: real-structure bootstrap, Amendment 1 vs Amendment 2 ----------------------------------------
    H = load()
    base = {e.name: e for e in league.load_league()}[FE.CANDIDATE]
    ent = dataclasses.replace(base, registered_at=PSEUDO)
    x = FE._extract(ent, H)
    o = FE.START
    FE.START = PSEUDO
    try:
        dser = FE.daily_returns(x["equity"])
    finally:
        FE.START = o
    fills = pd.DatetimeIndex([f for f in independent_fills(ent, H) if f > pd.Timestamp(PSEUDO)]).floor("D")
    fpd = pd.Series(1, index=fills).groupby(level=0).sum().reindex(dser.index, fill_value=0).to_numpy()
    d = dser.to_numpy()
    d0, sd = d - d.mean(), d.std(ddof=1)
    res["E_source"] = {"days": int(len(d)), "fills": int(fpd.sum()), "fills_matches_forward_eval": int(fpd.sum()) == x["trades_forward"]}
    theta = FE.SR_ALT * math.sqrt(2)
    cpv = lambda z: 1 - ncdf((c2 - z * math.sqrt(t) - theta * (1 - t)) / math.sqrt(1 - t))  # noqa: E731
    nz = np.abs(d) > 1e-12
    d0_nz = np.where(nz, d - d.sum() / nz.sum(), 0.0)          # H0 by shifting NON-ZERO days only (flat days stay 0)
    res["E_source"]["zero_day_share"] = float((~nz).mean())
    E = {}
    for centring, base_d in (("demean_all_days", d0), ("shift_nonzero_days", d0_nz)):
      for mb in (5, 20, 60):
        for k, sr in enumerate((0.0, 1.0, 2.0)):
            if mb != 20 and sr != 0.0:
                continue
            idx = stationary_bootstrap_idx(len(d), 20_000, 730, mb, np.random.default_rng(SEED + 300 + 10 * mb + k))
            shift = sr / math.sqrt(365) * sd
            X = base_d[idx] + (shift if centring == "demean_all_days" else np.where(nz[idx], shift / nz.mean(), 0.0))
            F = fpd[idx]
            tr_i, tr_1, tr_2 = F[:, :182].sum(1), F[:, :365].sum(1), F.sum(1)
            zi, _ = hac(X[:, :182])
            eq = np.cumprod(1 + X, axis=1)
            dd = 1 - eq / np.maximum.accumulate(np.maximum(eq, 1.0), axis=1)
            hard_i = (dd[:, :182] >= FE.HARM_DRAWDOWN).any(1)
            hard_1 = (dd[:, :365] >= FE.HARM_DRAWDOWN).any(1)
            hard_2 = (dd >= FE.HARM_DRAWDOWN).any(1)
            # Amendment-1 rules (registered statistic, harm z binding, no interim trade condition, looks need 30 trades)
            harm_a1 = (zi <= FE.HARM_Z) | hard_i
            fut_a1 = ~harm_a1 & (cpv(zi) < FE.FUTILITY_CP)
            z1r, _ = hac(X[:, :365]); z2r, _ = hac(X)
            ok1, ok2 = tr_1 >= FE.MIN_TRADES, tr_2 >= FE.MIN_TRADES
            c2a1 = np.where(ok1, c2, c2n)
            s1_a1 = ok1 & (z1r >= c1)
            succ_a1 = s1_a1 | (~s1_a1 & ok2 & (z2r >= c2a1))
            # Amendment-2 rules
            inform = tr_i >= A2.INTERIM_MIN_TRADES
            warn = inform & (zi <= A2.HARM_Z_WARNING)
            fut_a2 = ~hard_i & inform & (cpv(zi) < FE.FUTILITY_CP)
            rej_a2, _, info = gs_a2(X, c1, c2, c2n, ok1=ok1 & ~hard_1, ok2=ok2 & ~hard_2)
            _, _, a_2, oor_2 = z_rule(X)
            key = f"{centring}_block{mb}_SR{sr}"
            E[key] = {
                "amendment1_rules": {"interim_harm_stop": float(harm_a1.mean()), "interim_futility_stop": float(fut_a1.mean()),
                                     "success_without_interim": float(succ_a1.mean()),
                                     "success_with_interim": float((succ_a1 & ~harm_a1 & ~fut_a1).mean())},
                "amendment2_rules": {"interim_hard_stop_daily_approx": float(hard_i.mean()),
                                     "interim_not_informative_lt15_trades": float((~inform).mean()),
                                     "interim_harm_warning": float(warn.mean()),
                                     "interim_harm_warning_all_paths_z": float((zi <= A2.HARM_Z_WARNING).mean()),
                                     "interim_futility_stop": float(fut_a2.mean()),
                                     "look1_not_decidable": info["look1_not_decidable"],
                                     "final_inconclusive": info["final_not_decidable"],
                                     "final_inconclusive_causes_overlapping": {
                                         "hard_stop_daily_approx_by_730": float(hard_2.mean()),
                                         "trades_lt_30": float((~ok2).mean()), "acf1_gt_060": float(oor_2.mean())},
                                     "success_ignoring_futility": float(rej_a2.mean()),
                                     "success_ci95_ignoring_futility": wilson(int(rej_a2.sum()), len(rej_a2)),
                                     "success_if_futility_followed": float((rej_a2 & ~fut_a2).mean())}}
            print("E", key, json.dumps(E[key]), flush=True)
    res["E_real_structure_bootstrap"] = E
    OUT.write_text(json.dumps(res, indent=1))

    # ---- F: missing whole days with merged returns -------------------------------------------------------
    Fm = {}
    for k, phi in enumerate((0.0, 0.3)):
        rng = np.random.default_rng(SEED + 500 + k)
        X = ar1(20_000, 730, phi, rng)
        keep = np.ones(730, bool)
        for s in rng.choice(727, size=18, replace=False):
            keep[s:s + rng.integers(1, 4)] = False
        keep[-1] = True
        grp = np.r_[0, np.cumsum(keep)[:-1]]
        Xm = np.zeros((X.shape[0], int(keep.sum())))
        np.add.at(Xm.T, grp, X.T)
        n1 = int(keep[:365].sum())
        bb = FE.boundaries(FE.information(n1), rho=math.sqrt(n1 / keep.sum()))
        bbn = FE.boundaries(FE.information(n1), first_look_held=False, rho=math.sqrt(n1 / keep.sum()))
        rej, reg, _ = gs_a2(Xm, bb["c1"], bb["c2"], bbn["c2"], n1=n1)
        Fm[f"ar_{phi}"] = {"T1_obs": n1, "T2_obs": int(keep.sum()), "amendment2": float(rej.mean()),
                           "ci95": wilson(int(rej.sum()), len(rej)), "registered_a1": float(reg.mean())}
    res["F_missing_days_merged"] = Fm
    print("F", Fm, flush=True)
    res["seconds"] = time.time() - t0
    OUT.write_text(json.dumps(res, indent=1))
    print("done", res["seconds"], flush=True)


if __name__ == "__main__":
    main()
