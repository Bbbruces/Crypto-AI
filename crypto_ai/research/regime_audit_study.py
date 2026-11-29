"""Phase A runs (research_log/regime_audit_protocol.md): corrected baseline selection, regime
duration statistics, 16 pre-registered perturbations + separate adversarial/hysteresis checks,
all through the core engine on development and validation."""

from __future__ import annotations

import json
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from . import regime_audit as RA

ROOT = Path(__file__).resolve().parents[2]
PERIODS = {"development": ("2018-01-01", "2023-01-01"), "validation": ("2023-01-01", "2024-07-01")}
DEV_END = pd.Timestamp("2023-01-01", tz="UTC")
OUT = ROOT / "runs" / "regime_audit"


def _inputs():
    from .universe_binance import load_binance_universe
    hist, _ = load_binance_universe(["BTCUSDT", "ETHUSDT", "SOLUSDT"])
    sleeves = pd.read_csv(ROOT / "runs" / "ensemble" / "sleeves_devval_band015.csv", index_col=0)
    sleeves.index = pd.to_datetime(sleeves.index, utc=True)
    sel = json.loads((ROOT / "research_log" / "ensemble_selection_dev.json").read_text())
    return hist, sleeves[sleeves.index < DEV_END], {k: int(v) for k, v in sel["cluster_of"].items()}


def variant_labels(name: str, btc: pd.Series) -> pd.Series:
    if name == "baseline":
        return RA.regime_labels(btc)
    if name.startswith("delay_"):
        return RA.delayed(RA.regime_labels(btc), int(name.split("_")[1]))
    if name.startswith("mislabel_"):
        _, frac, seed = name.split("_")
        return RA.mislabeled(RA.regime_labels(btc), float(frac), int(seed))
    if name.startswith("grid_"):
        _, w, th = name.split("_")
        return RA.regime_labels(btc, int(w), float(th))
    if name.startswith("rotate_"):
        return RA.rotated(RA.regime_labels(btc), int(name.split("_")[1]))
    if name.startswith("hyst_"):
        return RA.regime_labels(btc, hysteresis=float(name.split("_")[1]))
    raise KeyError(name)


MEDIAN_SET = (["baseline", "delay_1", "delay_3", "delay_10", "mislabel_0.1_0", "mislabel_0.1_1", "mislabel_0.2_0",
               "mislabel_0.2_1"] + [f"grid_{w}_{th}" for w in (60, 90, 120) for th in (0.15, 0.25, 0.35)
                                    if not (w == 90 and th == 0.25)])
SEPARATE = ["rotate_1", "rotate_2", "hyst_0.05", "hyst_0.1"]


def selection_for(name: str, btc, dev_sleeves, cluster_of, baseline_sel):
    """Parameter-grid variants re-select on development with their own labels; label perturbations
    (delay, mislabel, rotation, hysteresis) keep the baseline sets: they model wrong detection."""
    if name.startswith("grid_"):
        return RA.select_per_regime(dev_sleeves, variant_labels(name, btc), cluster_of)
    return baseline_sel


def _run(job):
    name, period, sets, target_vol = job
    from ..config import load_config
    from ..strategies import REGISTRY, build_strategy
    from .benchmarks import run_period
    from .ensembles import EnsembleSignal, regime_schedule
    from .holdout import _load
    from .league import _apply
    from .report_metrics import performance_table_row
    hist, _, _ = _inputs()
    spec = next(r for r in _load() if r["name"] == "alle 70 gelijk (spot)")["spec"]
    cfg = load_config()
    _apply(cfg, spec["config"])
    cfg.risk.target_annual_vol = target_vol
    allm = sorted(REGISTRY)
    labels = variant_labels(name, hist["BTC"]["close"])
    W = regime_schedule(sets, labels, allm, allm)
    model = EnsembleSignal([build_strategy(n) for n in allm], "mean", weights=W, tag=f"regime[{name}]")
    a, b = PERIODS[period]
    events = []
    r = run_period(cfg, hist, a, b, [model], on_event=events.append)
    v = r["venue"]
    row = performance_table_row(r["equity"], r["exposure"], v.traded_notional, v.fees_paid + v.slippage_paid)
    ret = r["equity"].pct_change().fillna(0.0)
    row["realized_vol"] = float(ret.std() * math.sqrt(2190))
    row["halted"] = bool(r["halted"])
    row["liquidations"] = sum(1 for e in events if e.get("type") == "liquidation")
    return (name, period), row, ret


def vol_normalised(ret: pd.Series, target_vol: float) -> dict[str, float]:
    """Comparison measure only (NOT a realised result): returns scaled to the benchmark's realised vol."""
    sd = ret.std() * math.sqrt(2190)
    x = ret * (target_vol / sd) if sd > 0 else ret
    eq = (1 + x).cumprod()
    years = len(x) / 2190
    return {"cagr": float(eq.iloc[-1] ** (1 / years) - 1), "max_drawdown": float((1 - eq / eq.cummax()).max())}


def run(workers: int = 4) -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    hist, dev_sleeves, cluster_of = _inputs()
    btc = hist["BTC"]["close"]
    base_lab = RA.regime_labels(btc)
    from .universe_binance import market_regimes
    same_as_before = bool(base_lab.equals(market_regimes(hist).astype(object).where(market_regimes(hist).notna(), None)))
    baseline_sel = RA.select_per_regime(dev_sleeves, base_lab, cluster_of)
    old = json.loads((ROOT / "research_log" / "ensemble_selection_dev.json").read_text())["regime_selections"]
    out: dict = {"labels_identical_to_study": same_as_before, "baseline_selection": baseline_sel,
                 "overlap_with_uncorrected": {r: len(set(baseline_sel.get(r, [])) & set(old.get(r, []))) for r in old}}
    # regime statistics (2018 - June 2024; dev and val separately), hysteresis as sensitivity only
    out["durations"] = {}
    for nm, lab in (("baseline", base_lab), ("hyst_0.05", RA.regime_labels(btc, hysteresis=0.05)),
                    ("hyst_0.1", RA.regime_labels(btc, hysteresis=0.10))):
        out["durations"][nm] = {"2018-2024H1": RA.duration_stats(lab, "2018-01-01", "2024-07-01"),
                                "development": RA.duration_stats(lab, "2018-01-01", "2023-01-01"),
                                "validation": RA.duration_stats(lab, "2023-01-01", "2024-07-01")}
    out["near_threshold_share"] = RA.near_threshold_share(btc, start="2018-01-01", end="2024-07-01")
    # target vol fixed on development: exposure equal to "alle 70 gelijk"
    with ProcessPoolExecutor(1) as ex:
        (_, row0, _), = list(ex.map(_run, [("baseline", "development", baseline_sel, 0.40)]))
    ens = json.loads((ROOT / "research_log" / "ensemble_results.json").read_text())
    expo70 = ens["development"]["M6 alle 70"]["avg_exposure"]
    tv = 0.40 * expo70 / row0["avg_exposure"]
    out["target_vol"] = {"value": tv, "expo_all70_dev": expo70, "expo_model_dev_at_040": row0["avg_exposure"]}
    sets = {n: selection_for(n, btc, dev_sleeves, cluster_of, baseline_sel) for n in MEDIAN_SET + SEPARATE}
    out["grid_selections"] = {n: s for n, s in sets.items() if n.startswith("grid_")}
    jobs = [(n, p, sets[n], tv) for n in MEDIAN_SET + SEPARATE for p in PERIODS]
    with ProcessPoolExecutor(workers) as ex:
        res = list(ex.map(_run, jobs))
    rets = {k: r for k, _, r in res}
    out["runs"] = {}
    for (n, p), row, _ in res:
        out["runs"].setdefault(n, {})[p] = row
    # benchmark: all 70 at its own settings (from the ensemble study); vol-normalised comparison
    b70 = pd.read_csv(ROOT / "runs" / "ensemble" / "returns_validation.csv", index_col=0)["M6 alle 70"]
    vol70 = float(b70.std() * math.sqrt(2190))
    out["benchmark_validation"] = {**ens["validation"]["M6 alle 70"], "realized_vol": vol70}
    for n in MEDIAN_SET + SEPARATE:
        out["runs"][n]["validation"]["vol_normalised_to_all70"] = vol_normalised(rets[(n, "validation")], vol70)
    val_sh = [out["runs"][n]["validation"]["sharpe"] for n in MEDIAN_SET]
    halted = [n for n in MEDIAN_SET for p in PERIODS if out["runs"][n][p]["halted"] or out["runs"][n][p]["liquidations"]]
    d = out["durations"]["baseline"]["2018-2024H1"]
    crit = {
        "causality_tests": "tests/test_regime_audit.py (label, signal, selection)",
        "mean_duration_ge_14d": d["mean_days"] >= 14, "median_duration_ge_7d": d["median_days"] >= 7,
        "switches_le_12_per_year": d["switches_per_year"] <= 12,
        "median_val_sharpe_gt_1_5": float(np.median(val_sh)) > 1.5, "median_val_sharpe": float(np.median(val_sh)),
        "baseline_val_sharpe_gt_1_5": out["runs"]["baseline"]["validation"]["sharpe"] > 1.5,
        "no_hard_limit_hit": not halted, "runs_hitting_hard_limits": halted,
    }
    crit["admitted"] = all(v for k, v in crit.items() if isinstance(v, bool))
    out["criteria"] = crit
    (ROOT / "research_log" / "regime_audit.json").write_text(json.dumps(out, indent=1, default=str))
    return out


if __name__ == "__main__":
    from . import registry
    res = run()
    registry.record("regime-audit-20261129", "robustness", len(MEDIAN_SET) + len(SEPARATE), False,
                    note="phase A: corrected regime ensemble, 16 pre-registered perturbations + 4 separate, dev+val; no selection")
    print(json.dumps(res["criteria"], indent=1))
