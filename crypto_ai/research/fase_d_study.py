"""Phase D study: the 12 pre-registered trials (research_log/fase_d_protocol.md) on DEVELOPMENT
(2020-07-01 - 2022-12-31) on the Binance proxy. Evaluates marginal contribution to "alle 70 gelijk
(spot)": correlation, stress correlation, risk-parity combination, null tests, costs and
executability. No validation, no holdout, no change to the system.
"""

from __future__ import annotations

import json
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
START, END = pd.Timestamp("2020-07-01", tz="UTC"), pd.Timestamp("2023-01-01", tz="UTC")
TRIALS = {
    "T1 XS-momentum 7d": ("mom", 7), "T2 XS-momentum 14d": ("mom", 14), "T3 XS-momentum 28d": ("mom", 28),
    "T4 XS-momentum 28d beta-neutraal": ("mom_beta", 28), "T5 pairs afstand": ("pairs", "distance"),
    "T6 pairs cointegratie": ("pairs", "coint"), "T7 cash-and-carry v2": ("carry", None),
    "T8 funding-carry XS": ("fcarry", None), "T9 segment grootte": ("seg", "size"),
    "T10 segment majors/alts": ("seg", "majors"), "T11 segment listingleeftijd": ("seg", "age"),
    "T12 segment BTC-beta": ("seg", "beta")}
N_NULL = 20
BLOCK = 21


PANEL_CACHE = ROOT / "runs" / "fase_d_panels.pkl"


def load_panels() -> dict:
    import pickle
    if PANEL_CACHE.exists():
        return pickle.loads(PANEL_CACHE.read_bytes())
    p = _build_panels()
    PANEL_CACHE.parent.mkdir(parents=True, exist_ok=True)
    PANEL_CACHE.write_bytes(pickle.dumps(p))
    return p


def _build_panels() -> dict:
    from ..data.sources.binance_listing import futures_listing, spot_listing
    from .phase_d_sources import load_perps_daily, perps_panels
    from .universe_pit import load_pit_daily
    p = perps_panels(load_perps_daily(futures_listing(), end=END))
    spot = load_pit_daily(spot_listing(), end=END)
    sc = pd.DataFrame({s: d["close"] for s, d in spot.items()}).reindex(p["close"].index)
    sq = pd.DataFrame({s: d["quote_volume"] for s, d in spot.items()}).reindex(p["close"].index)
    p["spot_close"] = sc.reindex(columns=p["close"].columns)
    p["spot_adv"] = sq.rolling(30, min_periods=10).median().shift(1).reindex(columns=p["close"].columns)
    return p


def trial_returns(name: str, p: dict) -> tuple[pd.Series, dict]:
    """Daily net returns of one trial (from START) and its diagnostics."""
    from .costs import CostModel
    from .phase_d_sources import carry_v2, pairs_weights, segment_labels
    from .xs_ls import LSConfig, beta_hedge, quintile_ls, rolling_beta, segment_ls, simulate_ls, summary
    kind, arg = TRIALS[name]
    close, mem = p["close"], p["members"]
    betas = rolling_beta(p["ret"], p["ret"]["BTC"])
    cfg = LSConfig()
    extra: dict = {}
    if kind in ("mom", "mom_beta"):
        W = quintile_ls(close.pct_change(arg, fill_method=None), mem)
        if kind == "mom_beta":
            W = beta_hedge(W, betas)
    elif kind == "pairs":
        W, log = pairs_weights(close, mem, p["adv"], arg, START)
        cfg = LSConfig(target_vol=None, rebalance_every=1)
        extra["pairs_per_window"] = float(np.mean([len(x["pairs"]) for x in log])) if log else 0.0
    elif kind == "fcarry":
        W = quintile_ls(-p["funding"].rolling(7, min_periods=7).mean(), mem)
    elif kind == "seg":
        W = segment_ls(segment_labels(arg, p), close, mem, 28)
    elif kind == "carry":
        res = carry_v2(close, p["spot_close"], p["funding"], mem, p["high"], p["adv"], p["sigma"], CostModel(), START,
                       spot_adv=p["spot_adv"])
        res = res[(res.index >= START) & (res.index < END)]
        r = res["ret"]
        extra.update({"gross_return_sum": float((res["basis"] + res["funding"]).sum()), "costs_sum": float(res["costs"].sum()),
                      "funding_sum": float(res["funding"].sum()), "liquidations": int(res["liquidations"].sum()),
                      "positions_mean": float(res["positions"].mean()), "capped": int(res["capped"].sum()),
                      "order_pct_adv_max": float(res["order_pct_adv_max"].max()),
                      "net_exposure_mean": 0.0, "gross_exposure_mean": float(res["positions"].mean() / 10 * 2 / 1.5),
                      "note": "long spot / short perp: dollar neutral per position by construction"})
        return r, extra
    res = simulate_ls(W, close, p["adv"], p["sigma"], funding=p["funding"], btc_beta=betas, cfg=cfg, start=START)
    res = res[(res.index >= START) & (res.index < END)]
    extra.update(summary(res, p["ret"]["BTC"]))
    extra["data_outage_days"] = int(res["data_outage"].sum())
    return res["ret"], extra


def null_panels(p: dict, seed: int) -> dict:
    """Joint moving-block bootstrap (blocks of BLOCK days) of daily returns and funding of all assets,
    drift removed per asset; prices rebuilt only where the original had a price. Volumes,
    membership and cost inputs stay the originals."""
    rng = np.random.default_rng(seed)
    r = p["ret"]
    n = len(r)
    starts = rng.integers(0, n - BLOCK, size=n // BLOCK + 2)
    order = np.concatenate([np.arange(s, s + BLOCK) for s in starts])[:n]
    rr = r.iloc[order].set_axis(r.index)
    rr = (rr - r.mean()).fillna(0.0)
    fund = p["funding"].iloc[order].set_axis(r.index).fillna(0.0)
    have = p["close"].notna()
    first = p["close"].bfill().iloc[0]
    close = (first * (1 + rr).cumprod()).where(have)
    q = dict(p)
    sp = p["spot_close"]
    basis = (sp / p["close"]).ffill()                                 # keep the observed basis shape
    q.update(close=close, ret=rr.where(have), funding=fund, high=close * (p["high"] / p["close"]).fillna(1.0),
             spot_close=(close * basis).where(sp.notna()))
    return q


def _job(args):
    name, seed = args
    p = load_panels()
    q = p if seed is None else null_panels(p, seed)
    r, extra = trial_returns(name, q)
    return name, seed, r, (extra if seed is None else None)


def metrics(r: pd.Series) -> dict:
    r = r.fillna(0.0)
    eq = (1 + r).cumprod()
    years = len(r) / 365
    sd = r.std()
    mdd = float((1 - eq / eq.cummax()).max())
    cagr = float(eq.iloc[-1] ** (1 / years) - 1) if eq.iloc[-1] > 0 else -1.0
    dn = np.sqrt(np.mean(np.minimum(r, 0) ** 2))
    return {"cagr": cagr, "sharpe": float(r.mean() / sd * math.sqrt(365)) if sd > 0 else 0.0,
            "sortino": float(r.mean() / dn * math.sqrt(365)) if dn > 0 else 0.0, "max_drawdown": mdd,
            "calmar": cagr / mdd if mdd > 0 else 0.0, "vol": float(sd * math.sqrt(365))}


def system_daily() -> pd.Series:
    r = pd.read_csv(ROOT / "runs" / "ensemble" / "returns_development.csv", index_col=0)["M6 alle 70"]
    r.index = pd.to_datetime(r.index, utc=True)
    d = (1 + r).groupby(r.index.floor("D")).prod() - 1
    return d[(d.index >= START) & (d.index < END)]


def regimes_daily(end: pd.Timestamp | None = None) -> pd.Series:
    """BTC 90-day regime per day. `end` (phase F): rows at/after `end` are dropped right after the
    cached 4h CSV is parsed (the CSV file itself spans beyond 2023, so the bytes are still read;
    phase F should derive labels from `flow_data` instead). Default None = phase D/E behaviour."""
    from .universe_binance import load_binance_universe, market_regimes
    u, _ = load_binance_universe(["BTCUSDT"], end=end)
    reg = market_regimes(u)
    return reg.groupby(reg.index.floor("D")).last()                    # label at the day's close (causal)


def evaluate(name: str, r: pd.Series, extra: dict, nulls: list[float], sys_r: pd.Series, stress: list,
             reg: pd.Series, n_trials_total: int, sharpe_var: float) -> dict:
    from .stats import deflated_sharpe
    r = r.reindex(sys_r.index).fillna(0.0)
    m = metrics(r)
    known = reg.shift(1).reindex(r.index)                               # regime known before the day
    per = {k: metrics(r[known == k])["sharpe"] for k in ("bull", "bear", "sideways") if (known == k).sum() > 60}
    corr = float(r.corr(sys_r))
    sd = [d for d in stress if pd.Timestamp(d, tz="UTC") in r.index]
    sidx = pd.DatetimeIndex([pd.Timestamp(d, tz="UTC") for d in sd])
    scorr = float(r.loc[sidx].corr(sys_r.loc[sidx])) if len(sidx) > 10 else float("nan")
    s70, ss = sys_r.std(), r.std()
    w = ss / (s70 + ss) if (s70 + ss) > 0 else 1.0                      # risk parity weight of the system
    combo = w * sys_r + (1 - w) * r
    combo = combo * (s70 / combo.std()) if combo.std() > 0 else combo
    mc, ms = metrics(combo), metrics(sys_r)
    p90 = float(np.percentile(nulls, 90)) if nulls else float("nan")
    gross = extra.get("gross_return_sum", float("nan"))
    costs = -extra.get("costs_sum", 0.0)
    cost_share = costs / gross if gross and gross > 0 else float("inf")
    capped_ok = extra.get("capped_share", 0.0) < 0.10 if "capped_share" in extra else True
    crit = {
        "1_net_sharpe_gt_0_5": m["sharpe"] > 0.5,
        "2_no_regime_below_-0_5": all(v >= -0.5 for v in per.values()),
        "3_corr_lt_0_3": abs(corr) < 0.3 and (np.isnan(scorr) or abs(scorr) < 0.3),
        "4_above_null_p90": m["sharpe"] > p90,
        "5_combo_better": mc["sharpe"] > ms["sharpe"] and mc["max_drawdown"] <= ms["max_drawdown"],
        "6_executable_proxy": bool(capped_ok and cost_share <= 0.5 and extra.get("liquidations", 0) == 0),
    }
    return {"metrics": m, "regime_sharpe": per, "corr_with_70": corr, "stress_corr": scorr, "stress_days_used": len(sidx),
            "combo": {"weight_70": float(w), "combo": mc, "alle70_alone": ms,
                      "delta_sharpe": mc["sharpe"] - ms["sharpe"], "delta_maxdd": mc["max_drawdown"] - ms["max_drawdown"]},
            "null_sharpes": nulls, "null_p90": p90, "cost_share_of_gross": cost_share,
            "dsr": deflated_sharpe(r.to_numpy(), n_trials_total, sharpe_var), "diagnostics": extra,
            "criteria": crit, "admitted_on_dev": all(crit.values())}


def run(workers: int = 4) -> dict:
    from . import registry
    jobs = [(n, None) for n in TRIALS] + [(n, s) for n in TRIALS for s in range(N_NULL)]
    with ProcessPoolExecutor(workers) as ex:
        res = list(ex.map(_job, jobs))
    real = {n: (r, e) for n, s, r, e in res if s is None}
    nulls: dict[str, list[float]] = {n: [] for n in TRIALS}
    for n, s, r, _ in res:
        if s is not None:
            rr = r[(r.index >= START) & (r.index < END)].fillna(0.0)
            nulls[n].append(float(rr.mean() / rr.std() * math.sqrt(365)) if rr.std() > 0 else 0.0)
    sys_r = system_daily()
    stress = json.loads((ROOT / "research_log" / "fase_d_stress_days.json").read_text())["development"]["stress_days"]
    reg = regimes_daily()
    per_period = [real[n][0].reindex(sys_r.index).fillna(0.0) for n in TRIALS]
    sr = [x.mean() / x.std() for x in per_period if x.std() > 0]
    total_trials = registry.cumulative_trials() + len(TRIALS)
    out = {"window": [str(START.date()), str(END.date())], "trials": {}}
    for n in TRIALS:
        out["trials"][n] = evaluate(n, real[n][0], real[n][1], nulls[n], sys_r, stress, reg, total_trials, float(np.var(sr)))
    pd.DataFrame({n: real[n][0] for n in TRIALS}).to_csv(ROOT / "runs" / "fase_d_returns_dev.csv")
    (ROOT / "research_log" / "fase_d_resultaten_dev.json").write_text(json.dumps(out, indent=1, default=str))
    return out


if __name__ == "__main__":
    from . import registry
    out = run()
    registry.record("fase-d-dev-12-trials-20261129", "independent_sources", len(TRIALS), False,
                    note="phase D: 12 pre-registered trials on development (2020-07-01..2022-12-31), Binance proxy")
    registry.record("fase-d-dev-nulls-20261129", "independent_sources", len(TRIALS) * N_NULL, True,
                    note="20 joint block-bootstrap nulls per trial")
    for n, v in out["trials"].items():
        m, c = v["metrics"], v["combo"]
        print(f"{n:34s} Sh {m['sharpe']:+.2f} MDD {m['max_drawdown']:.1%} corr {v['corr_with_70']:+.2f} stress {v['stress_corr']:+.2f} "
              f"p90 {v['null_p90']:+.2f} dSh {c['delta_sharpe']:+.2f} dMDD {c['delta_maxdd']:+.1%} admitted {v['admitted_on_dev']}")
