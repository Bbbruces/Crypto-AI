"""Q5: stops and liquidations inside the bar (development + validation only).

Variants per system:
  close        stops evaluated at the 4h close (as so far)
  intrabar_0   stops also on 15m sub-bars, every held asset at its adverse 15m extreme at once,
               exit at that price (only the venue's normal slippage)
  intrabar_50  idem, forced-exit slippage 50 bps
  intrabar_100 idem, 100 bps
  (generic perps only) liq_slip_100: liquidation fills 100 bps beyond the liquidation price
Systems: "alle 70 gelijk (spot)" (holdout candidate config) and the frozen league spec
"BIN team-8 long/short 2x" on the generic venue with real Binance funding and on the Jupiter model.
Also a data check: the 4h low/high must equal the min/max of its 15m sub-bars, otherwise the
intrabar replay and the bar-extreme liquidation check would disagree.
"""

from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

OUT = Path(__file__).resolve().parents[2] / "research_log"
PERIODS_SPOT = {"development": ("2018-01-01", "2023-01-01"), "validation": ("2023-01-01", "2024-07-01")}
PERIODS_PERP = {"development": ("2020-07-01", "2023-01-01"), "validation": ("2023-01-01", "2024-07-01")}


def sub_histories(symbols: list[str], market: str, end) -> dict[str, pd.DataFrame]:
    from ..data.sources.binance_vision import BinanceVision
    out = {}
    for sym in symbols:
        spot = BinanceVision("spot").ohlcv(sym, "15m", "2017-08-01", end)
        df = spot
        if market == "futures":
            fut = BinanceVision("futures").ohlcv(sym, "15m", "2019-09-01", end)
            df = pd.concat([spot[spot.index < fut.index[0]], fut]) if len(fut) else spot
        out[sym.replace("USDT", "")] = df[~df.index.duplicated(keep="last")].sort_index()[["open", "high", "low", "close", "volume"]]
    return out


def consistency(h4: dict[str, pd.DataFrame], m15: dict[str, pd.DataFrame]) -> dict[str, dict[str, float]]:
    res = {}
    for a, d in h4.items():
        s = m15[a]
        g = s.groupby(s.index.floor("4h")).agg(low=("low", "min"), high=("high", "max"), n=("low", "size"))
        j = d[["low", "high"]].join(g, rsuffix="_15m", how="inner")
        full = j[j["n"] == 16]
        res[a] = {"bars_compared": int(len(full)),
                  "low_match": float(((full["low"] - full["low_15m"]).abs() <= 1e-9 * full["low"].abs() + 1e-8).mean()),
                  "high_match": float(((full["high"] - full["high_15m"]).abs() <= 1e-9 * full["high"].abs() + 1e-8).mean()),
                  "bars_missing_subbars": int((j["n"] < 16).sum())}
    return res


def _run(job):
    system, venue_kind, variant, period = job
    from ..config import load_config
    from ..core.venue import JupiterPerpVenue, SimPerpVenue
    from ..strategies import build_strategies, build_strategy
    from .benchmarks import run_period
    from .holdout import _load
    from .jupiter_sensitivity import funding_schedule, spec_config
    from .league import _apply, binance_histories, load_league
    from .report_metrics import performance_table_row
    from .universe_binance import load_binance_universe
    if system == "alle 70 gelijk (spot)":
        spec = next(r for r in _load() if r["name"] == system)["spec"]
        cfg = load_config()
        _apply(cfg, spec["config"])
        hist, _ = load_binance_universe(spec["symbols"])
        strategies = [build_strategy(n) for n in spec["strategies"]]
        a, b = PERIODS_SPOT[period]
        subs = sub_histories(spec["symbols"], "spot", b)
        venue = None
    else:
        spec = {e.name: e for e in load_league()}[system].spec
        cfg = spec_config(spec)
        a, b = PERIODS_PERP[period]
        hist = binance_histories(spec["symbols"], market="futures", end=b)
        subs = sub_histories(spec["symbols"], "futures", b)
        strategies = build_strategies(list(spec["strategies"]))
        pp = cfg.perps
        if venue_kind == "jupiter":
            venue = JupiterPerpVenue(10_000, 6.0, 0.14, 2190)
        else:
            venue = SimPerpVenue(10_000, pp.taker_fee_bps, pp.slippage_bps, pp.funding_rate_annual, 2190, pp.funding_mode,
                                 pp.maintenance_margin, pp.liquidation_fee, funding_schedule=funding_schedule(spec["symbols"], b),
                                 liquidation_slippage_bps=100.0 if variant == "liq_slip_100" else 0.0)
    if variant.startswith("intrabar"):
        cfg.risk.intrabar_stops = True
        cfg.risk.forced_exit_slippage_bps = float(variant.split("_")[1])
    events: list = []
    r = run_period(cfg, hist, a, b, strategies, venue=venue, subbars=subs if cfg.risk.intrabar_stops else None,
                   on_event=events.append)
    v = r["venue"]
    row = performance_table_row(r["equity"], r["exposure"], getattr(v, "traded_notional", 0.0),
                                v.fees_paid + getattr(v, "slippage_paid", 0.0))
    row.update({"intrabar_stops": sum(1 for e in events if e.get("type") == "intrabar_stop"),
                "intrabar_halts": sum(1 for e in events if e.get("reason") == "halt"),
                "liquidations": int(getattr(v, "liquidations", 0)),
                "halted_at_end": bool(r["halted"]), "halt_overshoot": max(0.0, row["max_drawdown"] - cfg.risk.halt_drawdown)})
    return job, row


def run(workers: int = 4) -> dict:
    jobs = []
    for p in ("development", "validation"):
        jobs += [("alle 70 gelijk (spot)", "spot", v, p) for v in ("close", "intrabar_0", "intrabar_50", "intrabar_100")]
        jobs += [("BIN team-8 long/short 2x", "generic", v, p) for v in ("close", "intrabar_0", "intrabar_50", "intrabar_100", "liq_slip_100")]
        jobs += [("BIN team-8 long/short 2x", "jupiter", v, p) for v in ("close", "intrabar_50")]
    with ProcessPoolExecutor(workers) as ex:
        results = list(ex.map(_run, jobs))
    out: dict = {}
    for (system, vk, variant, p), row in results:
        out.setdefault(f"{system} [{vk}]", {}).setdefault(p, {})[variant] = row
    from .league import binance_histories
    syms = ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
    out["data_check_spot"] = consistency(binance_histories(syms, "spot", end="2024-07-01"), sub_histories(syms, "spot", "2024-07-01"))
    (OUT / "liquidation_study.json").write_text(json.dumps(out, indent=1, default=str))
    return out


if __name__ == "__main__":
    import sys
    from . import registry
    res = run(int(sys.argv[1]) if len(sys.argv) > 1 else 4)
    registry.record("q5-intrabar-liquidation-20261128", "diagnostic", 0, False,
                    note="Q5: close vs 15m intrabar stops, forced-exit and liquidation slippage; dev+val; no selection")
    print(json.dumps(res.get("data_check_spot"), indent=1))
