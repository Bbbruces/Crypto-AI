"""Q3: how sensitive are perps results to the parts of the Jupiter model that are proxies?

Runs frozen perps specs (from forward/league.json, read only) through the core engine on the
development and validation periods (never the holdout) with venue variants:

  generic_binance_funding  SimPerpVenue with real signed Binance funding (the CEX proxy)
  jupiter_baseline         JupiterPerpVenue as used so far: borrow 14%/yr for longs and shorts
  jupiter_measured         borrow measured on-chain 28-11-2026: longs 12.5%, shorts (USDC) 6.5%
  jupiter_stress_util      high utilisation: longs 35% (SOL target rate), shorts 15% (USDC max)
  jupiter_full_options     measured borrow + position caps + additive impact + 5 bps keeper slippage
  jupiter_no_borrow        lower bound: no borrow fees at all
  jupiter_borrow_tracks_cex HYPOTHESIS: Jupiter borrow follows |Binance funding| with the on-chain
                           minimum of 10%/yr as floor (Jupiter did not exist before 2023, so its
                           borrow in the 2021 bull is unknown; high CEX funding means crowded longs,
                           i.e. high JLP utilisation)

Every result carries the venue's provenance labels: prices are Binance candles, the borrow
rate is a constant approximation unless a recorded series is replayed.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from ..config import load_config
from ..core.funding import FundingSchedule
from ..core.venue import JupiterPerpVenue, SimPerpVenue
from ..strategies import build_strategies
from .benchmarks import run_period
from .league import V2_FROZEN_DEFAULTS, _apply, binance_histories, load_league
from .report_metrics import performance_table_row

PERIODS = {"development": ("2020-07-01", "2023-01-01"), "validation": ("2023-01-01", "2024-07-01")}
SPECS = ["BIN team-8 long/short 2x", "BIN alle 70 gelijk long/short 1x"]
OUT = Path(__file__).resolve().parents[2] / "research_log"


class FlooredAbsSchedule:
    """|funding| per interval with an annual floor (used as a borrow-rate proxy)."""

    def __init__(self, schedule: FundingSchedule, floor_annual: float = 0.10):
        self.s, self.floor = schedule, floor_annual

    def rate(self, asset, prev_ts, ts):
        r = self.s.rate(asset, prev_ts, ts)
        dt = (pd.Timestamp(ts) - pd.Timestamp(prev_ts)).total_seconds() / (365 * 86400)
        return max(abs(r) if r is not None else 0.0, self.floor * dt)


def variants(cash: float, schedule: FundingSchedule | None, cfg) -> dict[str, object]:
    pp = cfg.perps
    v = {
        "jupiter_baseline": lambda: JupiterPerpVenue(cash, 6.0, 0.14, 2190),
        "jupiter_measured": lambda: JupiterPerpVenue(cash, 6.0, 0.125, 2190, short_borrow_rate_annual=0.065),
        "jupiter_stress_util": lambda: JupiterPerpVenue(cash, 6.0, 0.35, 2190, short_borrow_rate_annual=0.15),
        "jupiter_full_options": lambda: JupiterPerpVenue(cash, 6.0, 0.125, 2190, short_borrow_rate_annual=0.065,
                                                         keeper_slippage_bps=5.0, position_caps=True,
                                                         additive_impact=True),
        "jupiter_no_borrow": lambda: JupiterPerpVenue(cash, 6.0, 0.0, 2190),
    }
    if schedule is not None:
        v["jupiter_borrow_tracks_cex"] = lambda: JupiterPerpVenue(cash, 6.0, 0.10, 2190,
                                                                  borrow_schedule=FlooredAbsSchedule(schedule))
        v["generic_binance_funding"] = lambda: SimPerpVenue(cash, pp.taker_fee_bps, pp.slippage_bps, pp.funding_rate_annual,
                                                            2190, pp.funding_mode, pp.maintenance_margin,
                                                            pp.liquidation_fee, funding_schedule=schedule)
    return v


def spec_config(spec: dict):
    cfg = load_config()
    _apply(cfg, V2_FROZEN_DEFAULTS)
    _apply(cfg, spec.get("config", {}))
    cfg.portfolio.weighting = spec.get("weighting", "equal")
    cfg.risk.target_annual_vol = spec.get("target_vol", cfg.risk.target_annual_vol)
    cfg.perps.enabled, cfg.perps.leverage = True, float(spec.get("leverage", 1.0))
    return cfg


def funding_schedule(symbols: list[str], end) -> FundingSchedule | None:
    from ..data.sources.binance_vision import BinanceVision
    bv = BinanceVision("futures")
    ev = {}
    for sym in symbols:
        df = bv.funding(sym, "2019-09-01", end)
        if len(df):
            ev[sym.replace("USDT", "")] = df["funding_rate"]
    return FundingSchedule(ev) if ev else None


def run(specs: list[str] = SPECS) -> dict:
    league = {e.name: e for e in load_league()}
    end = PERIODS["validation"][1]
    results: dict = {}
    for name in specs:
        spec = league[name].spec
        syms = spec["symbols"]
        hist = binance_histories(syms, market="futures", end=end)
        sched = funding_schedule(syms, end)
        results[name] = {}
        for period, (a, b) in PERIODS.items():
            results[name][period] = {}
            for vname, make in variants(float(spec.get("initial_cash", 10_000)), sched, spec_config(spec)).items():
                cfg = spec_config(spec)
                venue = make()
                res = run_period(cfg, hist, a, b, build_strategies(list(spec["strategies"])), venue=venue)
                costs = venue.fees_paid + max(venue.funding_paid, 0.0)
                row = performance_table_row(res["equity"], res["exposure"], 0.0, costs)
                row.update({"fees": venue.fees_paid, "borrow_or_funding": venue.funding_paid,
                            "liquidations": venue.liquidations,
                            "provenance": getattr(venue, "provenance", {"prices": "Binance futures candles",
                                                                        "funding": "real Binance funding (CEX proxy, not Jupiter)"})})
                results[name][period][vname] = row
                print(name, period, vname, f"CAGR {row['cagr']:.1%} Sharpe {row['sharpe']:.2f} MDD {row['max_drawdown']:.1%} "
                      f"fees {row['fees']:.0f} borrow {row['borrow_or_funding']:.0f} liq {row['liquidations']}", flush=True)
    (OUT / "jupiter_sensitivity.json").write_text(json.dumps(results, indent=1, default=str))
    return results


if __name__ == "__main__":
    run()
