"""Phase E study runner (research_log/fase_e_protocol.md). Nothing here runs on import.

* development(): E1-E5 + robustness cells + 999 nulls per primary trial (fixed seeds) + evaluation;
  freezes the overlay factors k, c (25% budget; 10%/50% informative) to research_log/fase_e_frozen.json
* validation(): only trials NOT rejected on development, once (ledger), with the FROZEN k and c.
"""

from __future__ import annotations

import json
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from . import stats_e as S

ROOT = Path(__file__).resolve().parents[2]
LOG = ROOT / "research_log"
FROZEN = LOG / "fase_e_frozen.json"
LEDGER = LOG / "fase_e_validation_ledger.json"
PERIODS = {"development": ("2020-07-01", "2023-01-01"), "validation": ("2023-01-01", "2024-07-01")}
CAL = {"development": {"2020H2": ("2020-07-01", "2021-01-01"), "2021": ("2021-01-01", "2022-01-01"),
                       "2022": ("2022-01-01", "2023-01-01")},
       "validation": {"2023H1": ("2023-01-01", "2023-07-01"), "2023H2": ("2023-07-01", "2024-01-01"),
                      "2024H1": ("2024-01-01", "2024-07-01")}}
PRIMARY = {"E1": 1, "E2": 2, "E3": 3, "E4": 4, "E5": 5}          # trial number for seeds
SPEC = {"E1": ("xs", 40), "E2": ("xs", 20), "E3": ("xs", 60), "E4": ("cc", 1.0), "E5": ("cc", 2.0)}
CELLS = {**{f"{e}|cost{m}": (e, m, 0.025) for e in ("E1", "E2", "E3") for m in (1, 2, 3)},
         **{f"{e}|cost{m}|mm{mm}": (e, m, mm) for e in ("E4", "E5") for m in (1, 2) for mm in (0.025, 0.05)}}
N_NULL = 999


def panels(period: str) -> dict:
    """Point-in-time Binance perps + spot panels up to the END of `period` (never beyond)."""
    import pickle

    from .fase_d_study import _build_panels
    from .universe_pit import PITConfig, membership
    end = PERIODS[period][1]
    cache = ROOT / "runs" / f"fase_e_panels_{period}.pkl"
    if cache.exists():
        return pickle.loads(cache.read_bytes())
    import crypto_ai.research.fase_d_study as D
    if period == "development" and D.PANEL_CACHE.exists() and D.END == pd.Timestamp(end, tz="UTC"):
        p = D.load_panels()            # the phase-D panel: same _build_panels, same end (2023-01-01); no network
    else:
        D.END = pd.Timestamp(end, tz="UTC")                        # build up to this period's end only
        p = _build_panels()
    for n in (20, 40, 60):
        p[f"members_{n}"] = membership(p["close"], p["quote_volume"],
                                       PITConfig(top_n=n, min_dollar_volume=5e6, volume_window=30, min_history_days=60))
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(pickle.dumps(p))
    return p


def _perf(r: pd.Series) -> dict:
    """Reporting only: CAGR, annualised vol, max drawdown of the booked daily returns."""
    eq = (1 + r).cumprod()
    yrs = len(r) / 365
    return {"cagr": float(eq.iloc[-1] ** (1 / yrs) - 1) if yrs > 0 and eq.iloc[-1] > 0 else -1.0,
            "vol_ann": float(r.std(ddof=1) * math.sqrt(365)), "max_dd": float((1 - eq / eq.cummax()).max()),
            "total_return": float(eq.iloc[-1] - 1)}


def trial(name: str, p: dict, period: str, cost_mult: float = 1.0, mm: float = 0.025, null_seed: int | None = None,
          schedule=None, trace: list | None = None, keep_frame: bool = False) -> tuple[pd.Series, dict]:
    from .carry_e import CarryConfig, carry_e
    from .costs import CostModel
    from .carry_e import scaled_costs
    from .xs_ls import LSConfig, quintile_ls, rolling_beta, simulate_ls, summary
    kind, arg = SPEC[name]
    start, end = (pd.Timestamp(x, tz="UTC") for x in PERIODS[period])
    if kind == "xs":
        mem = p[f"members_{arg}"]
        score = -p["funding"].rolling(7, min_periods=7).mean()
        if null_seed is not None:
            score = S.permute_scores(score, mem, np.random.default_rng(null_seed))
        W = quintile_ls(score, mem)
        res = simulate_ls(W, p["close"], p["adv"], p["sigma"], funding=p["funding"],
                          btc_beta=rolling_beta(p["ret"], p["ret"]["BTC"]),
                          cfg=LSConfig(costs=scaled_costs(CostModel(), cost_mult)), start=start)
        res = res[(res.index >= start) & (res.index < end)]
        d = summary(res, p["ret"]["BTC"])
        d["stale_days"] = [str(x.date()) for x in res.index[res["data_outage"]]]
        d["liquidations"], d["min_dist_sigma"] = 0, float("inf")
        d["turnover_ann"] = float(res["turnover"].sum() / (len(res) / 365))
        d.update(_perf(res["ret"]))
        if keep_frame:
            d["frame"] = res
        return res["ret"], d
    cfg = CarryConfig(leverage=arg, mm=mm, buffer=(3.0, 6.0) if arg == 2.0 else None, cost_mult=cost_mult,
                      liq_formula="exact")                          # amendment 1
    res, eps = carry_e(p["close"], p["high"], p["spot_close"], p["funding"], p["members"], p["adv"], p["spot_adv"],
                       p["sigma"], start, cfg, schedule=schedule, trace=trace)
    res = res[(res.index >= start) & (res.index < end)]
    gross = float(res["funding"].sum() + res["basis"].sum())
    d = {"liquidations": int(res["liquidations"].sum()), "topups": int(res["topups"].sum()),
         "min_dist_sigma": float(np.nanmin(res["min_dist_sigma"])) if res["min_dist_sigma"].notna().any() else float("inf"),
         "capped_share": float(res["capped"].sum() / max(1, res["orders"].sum())), "costs_sum": float(res["costs"].sum()),
         "funding_sum": float(res["funding"].sum()), "gross_return_sum": gross, "positions_mean": float(res["positions"].mean()),
         "stale_days": [str(x.date()) for x in res.index[res["stale"]]], "episodes": eps,
         "gross_exposure_mean": float(res["gross_exposure"].mean()), "net_exposure_mean": float(res["net_exposure"].mean()),
         "net_exposure_absmax": float(res["net_exposure"].abs().max()),
         "turnover_ann": float(res["turnover"].sum() / (len(res) / 365))}
    d.update(_perf(res["ret"]))
    held = res["positions"] > 0
    d["premium_mean_daily_funding_held"] = float(res.loc[held, "funding"].mean()) if held.any() else 0.0
    d["premium_nw_t"] = S.newey_west_t(res.loc[held, "funding"]) if held.sum() > 20 else 0.0   # protocol: premium test
    if keep_frame:
        d["frame"] = res
    return res["ret"], d


def _null_job(args):
    name, period, seed = args
    p = panels(period)
    if SPEC[name][0] == "xs":
        r, _ = trial(name, p, period, null_seed=seed)
    else:
        from .carry_e import timing_schedule
        _, d = trial(name, p, period)
        idx = p["close"].index
        t0, t1 = (int(idx.searchsorted(pd.Timestamp(x, tz="UTC"))) for x in PERIODS[period])
        sched = timing_schedule([e for e in d["episodes"] if e["entry"] >= t0], p["members"], p["spot_close"], t0, t1,
                                np.random.default_rng(seed))
        r, _ = trial(name, p, period, schedule=sched)
    return name, seed, S.sharpe_set(r)["sharpe_min"]


def system_returns(period: str) -> pd.Series:
    fname = "returns_development.csv" if period == "development" else "returns_validation.csv"
    r = pd.read_csv(ROOT / "runs" / "ensemble" / fname, index_col=0)["M6 alle 70"]
    r.index = pd.to_datetime(r.index, utc=True)
    d = (1 + r).groupby(r.index.floor("D")).prod() - 1
    a, b = (pd.Timestamp(x, tz="UTC") for x in PERIODS[period])
    return d[(d.index >= a) & (d.index < b)]


def evaluate(name: str, r: pd.Series, diag: dict, period: str, sys_r: pd.Series, factors: dict,
             cell_mins: list[float], p_holm: float | None, dsr: float | None) -> dict:
    from .fase_d_study import regimes_daily
    r = r.reindex(sys_r.index).fillna(0.0)
    ss = S.sharpe_set(r)
    reg = regimes_daily().shift(1).reindex(r.index)
    per_reg = {g: S.sharpe_day(r[reg == g]) for g in ("bull", "bear", "sideways") if (reg == g).sum() > 60}
    cal = S.period_returns(r, CAL[period])
    stress = [pd.Timestamp(d, tz="UTC") for d in json.loads((LOG / "fase_d_stress_days.json").read_text())[period]["stress_days"]]
    sidx = pd.DatetimeIndex([d for d in stress if d in r.index])
    corr, scorr = float(r.corr(sys_r)), float(r.loc[sidx].corr(sys_r.loc[sidx])) if len(sidx) > 10 else float("nan")
    comb = {b: S.apply_overlay(sys_r, r, factors[str(b)]) for b in (0.10, 0.25, 0.50)}
    def mdd(x):
        eq = (1 + x).cumprod()
        return float((1 - eq / eq.cummax()).max())
    c25 = comb[0.25]
    overlay_ok = (S.sharpe_day(c25) > S.sharpe_day(sys_r) and mdd(c25) <= mdd(sys_r)
                  and float(np.prod(1 + c25.loc[sidx])) >= float(np.prod(1 + sys_r.loc[sidx])))
    gross, costs = diag.get("gross_return_sum", float("nan")), -diag.get("costs_sum", 0.0)
    exec_ok = (diag.get("capped_share", 0.0) < 0.10 and gross > 0 and costs <= 0.5 * gross
               and diag.get("liquidations", 0) == 0 and diag.get("min_dist_sigma", float("inf")) >= 3)
    thr = 0.5 if period == "development" else 0.7
    crit = {"1_sharpe_min": ss["sharpe_min"] > thr,
            "2_robust_cells": bool(cell_mins) and float(np.median(cell_mins)) > 0.5 and min(cell_mins) >= 0,
            "3_regimes": all(v >= -0.5 for v in per_reg.values()),
            "3b_calendar": (sum(v > 0 for v in cal.values()) >= 2 and cal["2022"] > 0) if period == "development"
            else all(v > 0 for v in cal.values()),
            "4_independent": abs(corr) < 0.3 and (np.isnan(scorr) or abs(scorr) < 0.3),
            "6_overlay_25": overlay_ok, "7_executable_proxy": exec_ok}
    if period == "development":                      # amendment 2: null test + DSR reject ON DEVELOPMENT only
        crit["5_null_dsr"] = p_holm is not None and p_holm < 0.05 and dsr is not None and dsr > 0.5
    ci = {k: S.block_bootstrap_ci(r, f) for k, f in (("sharpe_day", S.sharpe_day), ("sharpe_lo", lambda x: S.sharpe_lo(x)[0]),
                                                      ("total_return", lambda x: float(np.prod(1 + x) - 1)))}
    ci["sharpe_week"] = S.block_bootstrap_ci(S.weekly_returns(r), lambda w: float(w.mean() / w.std() * math.sqrt(52)) if w.std() > 0 else 0.0, block=3)
    stale = pd.DatetimeIndex([pd.Timestamp(d, tz="UTC") for d in diag.get("stale_days", [])])
    blocks = [stale] if len(stale) else []
    return {"sharpe": ss, "sharpe_spread_sensitivity": S.sharpe_set(S.spread_blocks(r, blocks)) if blocks else None,
            "stale_valuation_days": [str(d.date()) for d in stale], "regime_sharpe_day": per_reg, "calendar_returns": cal,
            "corr_with_70": corr, "stress_corr": scorr, "overlay": {str(b): {"sharpe_day": S.sharpe_day(x), "max_dd": mdd(x)} for b, x in comb.items()},
            "alle70": {"sharpe_day": S.sharpe_day(sys_r), "max_dd": mdd(sys_r)}, "p_holm": p_holm,
            "dsr": dsr, "dsr_role": "criterion" if period == "development" else "informative only (amendment 2)",
            "ci_90": ci, "diagnostics": {k: v for k, v in diag.items() if k not in ("episodes", "stale_days")},
            "criteria": crit, "passed": all(crit.values())}


def development(workers: int = 4) -> dict:  # pragma: no cover - long run, started only after approval
    from . import registry
    from .stats import deflated_sharpe
    period = "development"
    p = panels(period)
    sys_r = system_returns(period)
    traces = {e: [] for e in PRIMARY if SPEC[e][0] == "cc"}
    real = {e: trial(e, p, period, trace=traces.get(e), keep_frame=True) for e in PRIMARY}
    cell_full = {c: trial(e, p, period, cost_mult=m, mm=mm) for c, (e, m, mm) in CELLS.items()}
    cells = {c: v[0] for c, v in cell_full.items()}
    with ProcessPoolExecutor(workers) as ex:
        nulls = list(ex.map(_null_job, [(e, period, S.seed_for(n, k)) for e, n in PRIMARY.items() for k in range(N_NULL)]))
    pv, null_out = {}, {}
    for e in PRIMARY:
        obs = S.sharpe_set(real[e][0].reindex(sys_r.index).fillna(0.0))["sharpe_min"]
        ns = [v for nm, _, v in nulls if nm == e]
        pv[e] = (1 + sum(v >= obs for v in ns)) / (1 + len(ns))
        null_out[e] = {"observed_sharpe_min": obs, "n": len(ns), "p": pv[e],
                       "seeds": [sd for nm, sd, _ in nulls if nm == e], "values": ns,
                       "quantiles": {q: float(np.quantile(ns, q)) for q in (0.05, 0.25, 0.5, 0.75, 0.95, 0.99)}}
    (LOG / "fase_e_nulls_dev.json").write_text(json.dumps(null_out, indent=1))
    _write_raw(real, cells, cell_full, traces, sys_r, p)
    hol = S.holm(pv)
    n_total = registry.cumulative_trials() + len(CELLS)
    srs = [x.reindex(sys_r.index).fillna(0.0) for x in cells.values()]
    sv = float(np.var([x.mean() / x.std() for x in srs if x.std() > 0]))
    frozen = {e: {str(b): S.overlay_factors(sys_r, real[e][0].reindex(sys_r.index).fillna(0.0), b) for b in (0.10, 0.25, 0.50)}
              for e in PRIMARY}
    FROZEN.write_text(json.dumps({"computed_on": "development", "factors": frozen}, indent=1))
    out = {"period": period, "p_values": hol, "trials": {}, "n_trials_total": n_total, "sharpe_var_cells": sv}
    out["cells"] = {c: {**S.sharpe_set(cells[c].reindex(sys_r.index).fillna(0.0)),
                        **{k: v for k, v in cell_full[c][1].items() if k not in ("episodes", "stale_days", "frame")}}
                    for c in CELLS}
    out["funding_regimes"] = _funding_regimes(real, p, sys_r.index)
    for e in PRIMARY:
        real[e][1].pop("frame", None)
        cm = [S.sharpe_set(cells[c].reindex(sys_r.index).fillna(0.0))["sharpe_min"] for c in CELLS if c.startswith(e + "|")]
        out["trials"][e] = evaluate(e, real[e][0], real[e][1], period, sys_r, frozen[e], cm, hol[e]["p_holm"],
                                    deflated_sharpe(real[e][0].reindex(sys_r.index).fillna(0.0).to_numpy(), n_total, sv))
    out["passed"] = {e: out["trials"][e]["passed"] for e in PRIMARY}
    out["warnings"] = _warnings(out)
    import hashlib
    raw = json.dumps(out, indent=1, default=str)
    (LOG / "fase_e_resultaten_dev.json").write_text(raw)
    h = hashlib.sha256(raw.encode()).hexdigest()
    hn = hashlib.sha256((LOG / "fase_e_nulls_dev.json").read_bytes()).hexdigest()
    registry.record("fase-e-dev-20261129", "funding_carry", len(CELLS), False,
                    note=f"phase E development (protocol + amendment 1): E1-E5, 17 configurations; passed={out['passed']}; "
                         f"sha256 fase_e_resultaten_dev.json={h}")
    registry.record("fase-e-dev-nulls-20261129", "funding_carry", len(PRIMARY) * N_NULL, True,
                    note=f"999 nulls per primary trial, seeds 100000*trial+run (run 0..998); sha256 fase_e_nulls_dev.json={hn}")
    return out


def _write_raw(real, cells, cell_full, traces, sys_r, p):  # pragma: no cover - reporting of the dev run
    """Raw results: daily returns of all configurations, daily frames of the primaries, full margin traces."""
    raw = ROOT / "runs" / "fase_e_dev"
    raw.mkdir(parents=True, exist_ok=True)
    rets = pd.DataFrame({**{e: real[e][0] for e in real}, **{c: cells[c] for c in cells}}).reindex(sys_r.index)
    rets["alle70"] = sys_r
    rets.to_csv(raw / "returns_daily.csv")
    for e, (_, d) in real.items():
        d["frame"].drop(columns=[], errors="ignore").to_csv(raw / f"frame_{e}.csv.gz")
        pd.DataFrame(d.get("episodes", [])).to_csv(raw / f"episodes_{e}.csv", index=False)
    idx = p["close"].index
    for e, tr in traces.items():
        df = pd.DataFrame(tr)
        if len(df):
            df.insert(0, "date", idx[df["t"].to_numpy()])
            df["dist_pct"] = df["p_liq"] / np.asarray([p["close"].iloc[t][a] for t, a in zip(df["t"], df["asset"])]) - 1
        df.to_csv(raw / f"margin_trace_{e}.csv.gz", index=False)


def _funding_regimes(real, p, index):  # pragma: no cover - descriptive only (protocol, fixed bounds)
    """Cross-sectional mean 30-day funding of the members, annualised, known before the day:
    low < 5%, mid 5-20%, high > 20% per year."""
    f30 = p["funding"].rolling(30, min_periods=10).mean().where(p["members"].reindex_like(p["funding"]).fillna(False))
    lvl = (f30.mean(axis=1) * 365).shift(1).reindex(index)
    lab = pd.Series(np.where(lvl < 0.05, "low", np.where(lvl > 0.20, "high", "mid")), index=index).where(lvl.notna())
    out = {"days": {g: int((lab == g).sum()) for g in ("low", "mid", "high")}}
    for e, (r, _) in real.items():
        r = r.reindex(index).fillna(0.0)
        out[e] = {g: {"sharpe_day": S.sharpe_day(r[lab == g]), "total_return": float(np.prod(1 + r[lab == g]) - 1)}
                  for g in ("low", "mid", "high") if (lab == g).sum() > 20}
    return out


def _warnings(out):  # pragma: no cover
    w = []
    for e, t in out["trials"].items():
        if t["sharpe"]["lo_flagged"]:
            w.append(f"{e}: Lo denominator <= 0, SR_Lo set to SR_day")
        if t["stale_valuation_days"]:
            w.append(f"{e}: {len(t['stale_valuation_days'])} days with stale valuation (data outage / gap)")
        if t["diagnostics"].get("liquidations", 0):
            w.append(f"{e}: {t['diagnostics']['liquidations']} liquidations in the primary configuration")
    for c, v in out["cells"].items():
        if v.get("liquidations", 0):
            w.append(f"cell {c}: {v['liquidations']} liquidations")
    return w


def validation(trials: list[str]) -> dict:  # pragma: no cover - only after user review of development
    dev = json.loads((LOG / "fase_e_resultaten_dev.json").read_text())
    frozen = json.loads(FROZEN.read_text())["factors"]
    ledger = json.loads(LEDGER.read_text()) if LEDGER.exists() else {}
    for e in trials:
        if not dev["trials"][e]["passed"]:
            raise PermissionError(f"{e} was rejected on development: no validation test")
        if e in ledger:
            raise PermissionError(f"{e} was already tested on validation ({ledger[e]}): one test only")
    period = "validation"
    p = panels(period)
    sys_r = system_returns(period)
    out = {"period": period, "trials": {}}
    for e in trials:
        r, d = trial(e, p, period)
        cm = [S.sharpe_set(trial(SPEC_e, p, period, cost_mult=m, mm=mm)[0].reindex(sys_r.index).fillna(0.0))["sharpe_min"]
              for c, (SPEC_e, m, mm) in CELLS.items() if c.startswith(e + "|")]
        # amendment 2: no significance test on validation (no pre-registered validation null protocol);
        # DSR is reported for information only, with the trial count and cell variance frozen on development
        from .stats import deflated_sharpe
        dsr_info = deflated_sharpe(r.reindex(sys_r.index).fillna(0.0).to_numpy(),
                                   dev["n_trials_total"], dev["sharpe_var_cells"])
        out["trials"][e] = evaluate(e, r, d, period, sys_r, frozen[e], cm, None, dsr_info)
        ledger[e] = pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds")
    LEDGER.write_text(json.dumps(ledger, indent=1))
    (LOG / "fase_e_resultaten_val.json").write_text(json.dumps(out, indent=1, default=str))
    return out
