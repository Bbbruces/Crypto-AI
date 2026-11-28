"""Q6: how much does survivorship bias flatter cross-sectional factors? (development only)

Same 13 literature factors, same portfolio rule, two universes:
  pit        point-in-time: every USDT pair that existed at the time (incl. later delisted),
             top 30 by trailing dollar volume, liquidity floor, forced exit on delisting
  survivors  only tokens that still trade today (what you get from the current symbol list),
             same membership rules otherwise, no delisting events by construction
Daily bars. Parameters fixed in advance (daily equivalents of the literature horizons, no
tuning): top 5, monthly rebalance (30 bars), equal weight, no market filter, costs 15 bps,
delisting haircut 10%. Validation and holdout are not used.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from .xsection import XS_REGISTRY, Panel, simulate_xs
from .universe_pit import PITConfig, load_pit_daily, pit_panel, survivors_only

DAILY_PARAMS = {"xs_momentum": {"lookback": 28, "skip": 1}, "xs_reversal": {"lookback": 7}, "xs_low_vol": {"lookback": 90},
                "xs_bab": {"lookback": 90}, "xs_max": {"lookback": 30}, "xs_skew": {"lookback": 90},
                "xs_illiquidity": {"lookback": 30}, "xs_attention": {"short": 7, "long": 90},
                "xs_sharpe_mom": {"lookback": 90}, "xs_frog": {"lookback": 90}, "xs_52w_high": {"lookback": 365},
                "xs_residual_mom": {"lookback": 90}, "xs_rel_strength": {"ma": 100}}
PORT = {"rebalance": 30, "top_k": 5, "inv_vol": 0, "market_ma": 0}
DEV = ("2018-01-01", "2023-01-01")
OUT = Path(__file__).resolve().parents[2] / "research_log"


def _metrics(r: pd.Series, bpy: int = 365) -> dict[str, float]:
    r = r.fillna(0.0)
    eq = (1 + r).cumprod()
    sh = float(r.mean() / r.std() * np.sqrt(bpy)) if r.std() > 0 else 0.0
    return {"sharpe": sh, "total_return": float(eq.iloc[-1] - 1), "max_drawdown": float((1 - eq / eq.cummax()).max())}


def evaluate(panel: Panel, tradable: pd.DataFrame, delist_haircut: float | None) -> dict[str, dict[str, float]]:
    a, b = (pd.Timestamp(x, tz="UTC") for x in DEV)
    res = {}
    for name, cls in XS_REGISTRY.items():
        f = cls(**DAILY_PARAMS.get(name, {}))
        r, g = simulate_xs(f.score(panel), panel, PORT, 365, target_vol=0.40, cost_bps=15.0,
                           tradable=tradable, delist_haircut=delist_haircut)
        keep = (r.index >= a) & (r.index < b)
        res[name] = {**_metrics(r[keep]), "avg_exposure": float(g[keep].mean())}
    # benchmark: equal weight over the tradeable universe, rebalanced monthly
    score = pd.DataFrame(1.0, index=panel.close.index, columns=panel.close.columns)
    n = int(tradable.sum(axis=1).median()) if len(tradable) else 1
    r, g = simulate_xs(score, panel, {**PORT, "top_k": max(1, min(30, n - 1))}, 365, target_vol=10.0, cost_bps=15.0,
                       tradable=tradable, delist_haircut=delist_haircut)
    keep = (r.index >= a) & (r.index < b)
    res["_equal_weight_universe"] = {**_metrics(r[keep]), "avg_exposure": float(g[keep].mean())}
    return res


def run(cfg: PITConfig = PITConfig()) -> dict:
    from ..data.sources.binance_listing import spot_listing
    listing = spot_listing()
    uni = load_pit_daily(listing, end=DEV[1])
    surv = survivors_only(uni, listing, "2026-10")
    out = {"config": {"pit": cfg.__dict__, "portfolio": PORT, "daily_params": DAILY_PARAMS, "period": DEV},
           "universe": {}}
    for label, u, haircut in (("pit", uni, cfg.delist_haircut), ("survivors", surv, None)):
        panel, tradable = pit_panel(u, cfg)
        a, b = (pd.Timestamp(x, tz="UTC") for x in DEV)
        t = tradable[(tradable.index >= a) & (tradable.index < b)]
        ever = t.any()
        delisted_members = [s for s in ever[ever].index if u[s].index[-1] < b - pd.Timedelta("2D")]
        out["universe"][label] = {"tokens_loaded": len(u), "ever_member": int(ever.sum()),
                                  "members_delisted_in_period": len(delisted_members),
                                  "examples_delisted": sorted(delisted_members)[:25],
                                  "median_members": float(t.sum(axis=1).median())}
        out[label] = evaluate(panel, tradable, haircut)
    (OUT / "pit_universe_study.json").write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    from . import registry
    res = run()
    registry.record("q6-pit-vs-survivors-dev-20261128", "xs", 2 * len(XS_REGISTRY), False,
                    note="13 xs factors, fixed daily params, PIT vs survivors-only universe, development only")
    for k in res["pit"]:
        p, s = res["pit"][k], res["survivors"][k]
        print(f"{k:24s} PIT Sharpe {p['sharpe']:+.2f} ret {p['total_return']:+.0%} | survivors {s['sharpe']:+.2f} ret {s['total_return']:+.0%}")
    print(json.dumps(res["universe"], indent=1))
