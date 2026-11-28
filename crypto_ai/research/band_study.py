"""Q4: no-trade band study through the core engine (development + validation only).

Pre-registered protocol (recorded in the experiment registry before the run):
* variants: absolute 0.05 / 0.10 / 0.15 / 0.20 / 0.25 / 0.30, relative 0.25 / 0.50,
  dynamic (Whalley-Wilmott) k = 1 / 2 / 4; plus a frictionless reference (band 0, no costs)
* the variant is CHOSEN on development only: highest Sharpe
* it replaces the current default (absolute 0.25) only if, on validation, its Sharpe is at least
  that of 0.25 AND its max drawdown is at most 2 %-points higher
* tracking error = annualised std of (variant return - frictionless reference return), plus the
  mean |exposure - approved target|
The holdout is not touched; frozen candidates keep their own band (V2_FROZEN_DEFAULTS).
"""

from __future__ import annotations

import json
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

VARIANTS = ([("absolute", b, None) for b in (0.05, 0.10, 0.15, 0.20, 0.25, 0.30)]
            + [("relative", b, None) for b in (0.25, 0.50)]
            + [("dynamic", 0.0, k) for k in (1.0, 2.0, 4.0)])
OUT = Path(__file__).resolve().parents[2] / "research_log"


def label(mode: str, band: float, k: float | None) -> str:
    return f"dynamisch k={k:g}" if mode == "dynamic" else f"{'absoluut' if mode == 'absolute' else 'relatief'} {band:.2f}"


def _run(args):
    mode, band, k, period, frictionless = args
    from ..config import load_config
    from ..strategies import build_strategy
    from .benchmarks import run_period
    from .datasets import splits
    from .holdout import _load
    from .league import _apply
    from .report_metrics import performance_table_row
    from .universe_binance import load_binance_universe
    spec = next(r for r in _load() if r["name"] == "alle 70 gelijk (spot)")["spec"]
    sp = splits()
    a, b = ("2018-01-01", sp["validation"].start) if period == "development" else (sp["validation"].start, sp["validation"].end)
    cfg = load_config()
    _apply(cfg, spec["config"])
    cfg.risk.band_mode, cfg.risk.rebalance_threshold = mode, band
    if k is not None:
        cfg.risk.band_k = k
    if frictionless:
        cfg.execution.fee_bps = cfg.execution.slippage_bps = 0.0
    hist, _ = load_binance_universe(spec["symbols"])
    r = run_period(cfg, hist, a, b, [build_strategy(n) for n in spec["strategies"]])
    v = r["venue"]
    row = performance_table_row(r["equity"], r["exposure"], v.traded_notional, v.fees_paid + v.slippage_paid)
    row["tracking_error_mean"] = float((r["exposure"] - r["target"]).abs().mean())
    row["trades"] = int(getattr(v, "trades", 0))
    return (mode, band, k, period, frictionless), row, r["equity"].pct_change().fillna(0.0)


def run(workers: int = 4) -> dict:
    jobs = [(m, b, k, p, False) for m, b, k in VARIANTS for p in ("development", "validation")]
    jobs += [("absolute", 0.0, None, p, True) for p in ("development", "validation")]
    with ProcessPoolExecutor(workers) as ex:
        results = list(ex.map(_run, jobs))
    ref = {key[3]: ret for key, _, ret in results if key[4]}
    out: dict = {"development": {}, "validation": {}, "reference": {}}
    for (m, b, k, p, fr), row, ret in results:
        if fr:
            out["reference"][p] = row
            continue
        diff = (ret - ref[p].reindex(ret.index).fillna(0.0))
        row["tracking_error_vs_frictionless"] = float(diff.std() * math.sqrt(2190))
        out[p][label(m, b, k)] = row
    dev = out["development"]
    choice = max(dev, key=lambda n: dev[n]["sharpe"])
    cur, val = "absoluut 0.25", out["validation"]
    adopt = (val[choice]["sharpe"] >= val[cur]["sharpe"]
             and val[choice]["max_drawdown"] <= val[cur]["max_drawdown"] + 0.02)
    out["decision"] = {"chosen_on_development": choice, "current_default": cur, "adopt": bool(adopt),
                       "val_sharpe_choice": val[choice]["sharpe"], "val_sharpe_current": val[cur]["sharpe"],
                       "val_maxdd_choice": val[choice]["max_drawdown"], "val_maxdd_current": val[cur]["max_drawdown"]}
    (OUT / "band_study.json").write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    import sys
    from . import registry
    registry.record("q4-band-study-preregistration-20261128", "protocol", 0, False,
                    note="band study protocol: choose on dev by Sharpe; adopt if val Sharpe >= 0.25's and val MDD <= 0.25's + 2pp")
    res = run(int(sys.argv[1]) if len(sys.argv) > 1 else 4)
    registry.record("q4-band-study-20261128", "execution", len(VARIANTS), False,
                    note="11 band variants x dev+val through the core engine; selection on dev only")
    print(json.dumps(res["decision"], indent=1))
