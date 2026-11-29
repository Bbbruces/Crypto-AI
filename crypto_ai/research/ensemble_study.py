"""Run the pre-registered ensemble models (research_log/ensemble_protocol.md) through the core
engine on development and validation. Selections come from research_log/ensemble_selection_dev.json
(development only); this module only evaluates them."""

from __future__ import annotations

import json
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SEL = ROOT / "research_log" / "ensemble_selection_dev.json"
PERIODS = {"development": ("2018-01-01", "2023-01-01"), "validation": ("2023-01-01", "2024-07-01")}


def build_model(name: str, sel: dict):
    from ..strategies import build_strategy
    from .ensembles import EnsembleSignal, regime_schedule
    s = sel["selections"]
    lab = {k: int(v) for k, v in sel["cluster_of"].items()}
    div = s["M8 top 15 gediversifieerd"]
    mk = lambda names: [build_strategy(n) for n in names]
    if name == "M6 alle 70":  # exactly the registered system: all 70, also the one inactive in the sleeves
        from ..strategies import REGISTRY
        return EnsembleSignal(mk(sorted(REGISTRY)), "mean", tag=name)
    if name in s and name not in ("M8 top 15 gediversifieerd",):
        return EnsembleSignal(mk(s[name]), "mean", tag=name)
    if name == "M8 top 15 gediversifieerd":
        return EnsembleSignal(mk(div), "mean", tag=name)
    if name == "M9 gediversifieerd mediaan":
        return EnsembleSignal(mk(div), "median", tag=name)
    if name == "M10 gediversifieerd trimmed mean":
        return EnsembleSignal(mk(div), "trimmed", trim=0.2, tag=name)
    if name == "M11 gediversifieerd clusterstem":
        return EnsembleSignal(mk(div), "cluster", cluster_of=lab, tag=name)
    if name == "M12 gediversifieerd prestatie+diversificatie":
        return EnsembleSignal(mk(div), "mean", weights=sel["weights_M12"], tag=name)
    if name == "M13 clusters gelijke stem":
        return EnsembleSignal(mk(s["M6 alle 70"]), "cluster", cluster_of=lab, tag=name)
    if name == "M14 clusters kwaliteitsgewogen":
        cw = {int(k): v for k, v in sel["cluster_weights_M14"].items()}
        return EnsembleSignal(mk(s["M6 alle 70"]), "cluster", cluster_of=lab, cluster_weights=cw, tag=name)
    if name == "M15 dynamisch top 15":
        W = pd.read_csv(ROOT / "runs" / "ensemble" / "dynamic_weights.csv", index_col=0)
        W.index = pd.to_datetime(W.index, utc=True)
        return EnsembleSignal(mk(list(W.columns)), "mean", weights=W, tag=name)
    if name == "M16 regime-specifiek":
        reg = pd.read_csv(ROOT / "runs" / "ensemble" / "regimes.csv", index_col=0).iloc[:, 0]
        reg.index = pd.to_datetime(reg.index, utc=True)
        allm = s["M6 alle 70"]
        W = regime_schedule(sel["regime_selections"], reg, allm, allm)
        return EnsembleSignal(mk(allm), "mean", weights=W, tag=name)
    raise KeyError(name)


MODELS = ["M1 beste agent", "M2 top 5", "M3 top 10", "M4 top 15", "M5 top 20", "M6 alle 70", "M7 top 15 alleen Sharpe",
          "M8 top 15 gediversifieerd", "M9 gediversifieerd mediaan", "M10 gediversifieerd trimmed mean",
          "M11 gediversifieerd clusterstem", "M12 gediversifieerd prestatie+diversificatie", "M13 clusters gelijke stem",
          "M14 clusters kwaliteitsgewogen", "M15 dynamisch top 15", "M16 regime-specifiek"]


def _run(job):
    name, period = job
    from ..config import load_config
    from .benchmarks import run_period
    from .holdout import _load
    from .league import _apply
    from .report_metrics import performance_table_row
    from .universe_binance import load_binance_universe, market_regimes
    spec = next(r for r in _load() if r["name"] == "alle 70 gelijk (spot)")["spec"]
    cfg = load_config()
    _apply(cfg, spec["config"])
    hist, _ = load_binance_universe(spec["symbols"])
    sel = json.loads(SEL.read_text())
    a, b = PERIODS[period]
    r = run_period(cfg, hist, a, b, [build_model(name, sel)])
    v = r["venue"]
    row = performance_table_row(r["equity"], r["exposure"], v.traded_notional, v.fees_paid + v.slippage_paid)
    ret = r["equity"].pct_change().fillna(0.0)
    reg = market_regimes(hist).reindex(ret.index)
    for k in ("bull", "bear", "sideways"):
        m = (reg == k).to_numpy()
        x = ret[m]
        row[f"sharpe_{k}"] = float(x.mean() / x.std() * math.sqrt(2190)) if m.sum() > 100 and x.std() > 0 else None
    row["halted"] = bool(r["halted"])
    return job, row, ret


def paired_bootstrap(a: pd.Series, b: pd.Series, block: int = 42, reps: int = 2000, seed: int = 0) -> float:
    """One-sided p-value that Sharpe(a) > Sharpe(b) arises by chance (moving-block bootstrap)."""
    x = pd.concat([a, b], axis=1).fillna(0.0).to_numpy()
    n = len(x)
    rng = np.random.default_rng(seed)
    sh = lambda r: r.mean() / r.std() if r.std() > 0 else 0.0
    obs = sh(x[:, 0]) - sh(x[:, 1])
    d = []
    for _ in range(reps):
        starts = rng.integers(0, n - block, size=n // block + 1)
        idx = np.concatenate([np.arange(s, s + block) for s in starts])[:n]
        y = x[idx]
        d.append(sh(y[:, 0]) - sh(y[:, 1]) - obs)   # centred under H0
    return float(np.mean(np.array(d) >= obs))


def run(workers: int = 4) -> dict:
    jobs = [(m, p) for m in MODELS for p in PERIODS]
    with ProcessPoolExecutor(workers) as ex:
        res = list(ex.map(_run, jobs))
    out: dict = {"development": {}, "validation": {}, "p_values_validation": {}}
    rets = {}
    for (m, p), row, ret in res:
        out[p][m] = row
        rets[(m, p)] = ret
    for m in MODELS:
        out["p_values_validation"][m] = {
            "vs_alle_70": paired_bootstrap(rets[(m, "validation")], rets[("M6 alle 70", "validation")]),
            "vs_beste_agent": paired_bootstrap(rets[(m, "validation")], rets[("M1 beste agent", "validation")])}
    pd.DataFrame({m: rets[(m, "validation")] for m in MODELS}).to_csv(ROOT / "runs" / "ensemble" / "returns_validation.csv")
    pd.DataFrame({m: rets[(m, "development")] for m in MODELS}).to_csv(ROOT / "runs" / "ensemble" / "returns_development.csv")
    (ROOT / "research_log" / "ensemble_results.json").write_text(json.dumps(out, indent=1, default=str))
    return out


if __name__ == "__main__":
    from . import registry
    res = run()
    registry.record("ensemble-study-20261129", "ensemble", len(MODELS), False,
                    note="16 pre-registered ensemble models through the core engine; selection on dev, evaluation dev+val")
    for p in PERIODS:
        print(p)
        for m, r in res[p].items():
            print(f"  {m:46s} CAGR {r['cagr']:+.1%} Sharpe {r['sharpe']:.2f} MDD {r['max_drawdown']:.1%} expo {r['avg_exposure']:.2f} turn {r['turnover_per_year']:.1f}")
