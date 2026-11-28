"""Long-history research: universe loader, extended fitness, block-bootstrap null, funding parity."""

import numpy as np
import pandas as pd
import pytest

from crypto_ai.config import load_config
from crypto_ai.core.funding import FundingSchedule
from crypto_ai.data import synthetic_ohlcv
from crypto_ai.orchestrator import Orchestrator
from crypto_ai.research import tournament as T
from crypto_ai.research.datasets import splits
from crypto_ai.research.simulate import SimConfig, simulate_asset
from crypto_ai.strategies import build_strategy


def _results(rets: dict[str, np.ndarray], idx):
    return {s: (pd.Series(r, index=idx), pd.Series(np.where(np.arange(len(r)) % 7 == 0, 0.5, 0.4), index=idx))
            for s, r in rets.items()}


def test_one_extreme_period_cannot_carry_the_fitness():
    T._SIM, T._REGIMES, T._MIN_EXPOSURE = SimConfig(), None, 0.0
    idx = pd.date_range("2020-01-01", periods=4000, freq="4h", tz="UTC")
    rng = np.random.default_rng(1)
    steady = rng.normal(0.0004, 0.01, 4000)
    lucky = rng.normal(0.0, 0.01, 4000)
    lucky[:500] += 0.004                     # one spectacular period, nothing afterwards
    f_steady = T.extended_score(_results({"A": steady}, idx), None, None, 8, 0, 0.0)
    f_lucky = T.extended_score(_results({"A": lucky}, idx), None, None, 8, 0, 0.0)
    assert max(f_lucky["fold_sharpes"]) > 3 and f_lucky["fold_sharpes"][0] > max(f_steady["fold_sharpes"])
    assert f_steady["fitness"] > f_lucky["fitness"]
    for k in ("sortino", "calmar", "maxdd", "folds_positive"):
        assert k in f_steady


def test_block_bootstrap_keeps_correlation_and_availability_but_removes_drift():
    a = synthetic_ohlcv(3000, "4h", seed=1)
    b = a.copy()
    b[["open", "high", "low", "close"]] *= np.exp(np.random.default_rng(2).normal(0, 0.002, (3000, 1)).cumsum(axis=0))
    late = synthetic_ohlcv(3000, "4h", seed=3).iloc[1000:]
    uni = {"A": a, "B": b, "C": late}
    fake, _ = T.block_bootstrap_universe(uni, None, block=42, seed=0)
    ra, rb = np.log(fake["A"]["close"]).diff(), np.log(fake["B"]["close"]).diff()
    assert ra.corr(rb) > 0.8                                   # cross-asset structure kept
    assert abs(ra.mean()) < 1e-4                               # no drift
    assert fake["C"].index.equals(late.index)                  # availability window kept
    assert (fake["A"]["high"] >= fake["A"]["low"]).all()


def test_fast_sim_with_real_funding_matches_engine():
    df = synthetic_ohlcv(1500, "4h", seed=4)
    events = pd.Series(np.random.default_rng(5).normal(0.0001, 0.0006, 500),
                       index=pd.date_range(df.index[0], periods=500, freq="8h"))
    sched = FundingSchedule({"X": events})
    cfg = load_config()
    cfg.strategies.enabled, cfg.portfolio.weighting = ["supertrend"], "equal"
    cfg.risk.high_vol_haircut = cfg.risk.max_drawdown = cfg.risk.halt_drawdown = 1.0
    cfg.risk.target_annual_vol = 1.0
    cfg.perps.enabled, cfg.perps.leverage, cfg.perps.min_liq_distance_vol = True, 2.0, 0.0
    from crypto_ai.core.venue import SimPerpVenue
    pp = cfg.perps
    venue = SimPerpVenue(10_000, pp.taker_fee_bps, pp.slippage_bps, pp.funding_rate_annual, 2190, pp.funding_mode,
                         pp.maintenance_margin, pp.liquidation_fee, funding_schedule=sched)
    orch = Orchestrator(cfg, venue=venue)
    orch.asset = "X"
    states = orch.run({"X": df}, start=0)
    eq = pd.Series([s["equity"] for s in states])
    strat = build_strategy("supertrend")
    sig = strat.signals(df).to_numpy().copy()
    sig[np.arange(1, len(df) + 1) < strat.warmup] = 0
    sim = SimConfig(bars_per_year=2190, target_vol=1.0, max_leverage=2.0, allow_short=True, band=cfg.risk.rebalance_threshold,
                    cost_bps=pp.taker_fee_bps + pp.slippage_bps, slippage_bps=pp.slippage_bps, perp=True,
                    gross_tolerance=cfg.risk.gross_drift_tolerance, maintenance_margin=pp.maintenance_margin,
                    liquidation_fee=pp.liquidation_fee)
    fund = sched.per_bar("X", df.index).to_numpy()
    ret, _, _ = simulate_asset(sig, df["close"].to_numpy(), sim, df["low"].to_numpy(), df["high"].to_numpy(), fund)
    assert np.abs(eq.pct_change().fillna(0).to_numpy() - ret).max() < 1e-9


def test_research_universe_never_contains_holdout(tmp_path):
    from crypto_ai.research.universe_binance import load_binance_universe
    holdout = splits()["final_holdout"].start
    idx = pd.date_range("2023-01-01", "2025-06-01", freq="4h", tz="UTC")
    df = pd.DataFrame({"open": 1.0, "high": 1.1, "low": 0.9, "close": 1.0, "volume": 1.0}, index=idx)
    for kind in ("spot", "futures"):
        df.to_csv(tmp_path / f"binance_{kind}_XUSDT_4h.csv", index_label="timestamp")
    uni, _ = load_binance_universe(["XUSDT"], cache=tmp_path)
    assert uni["X"].index.max() < holdout
    uni2, _ = load_binance_universe(["XUSDT"], cache=tmp_path, end=pd.Timestamp("2030-01-01", tz="UTC"))
    assert uni2["X"].index.max() < holdout


def test_marginal_objective_rewards_diversifiers_over_copies(tmp_path):
    """A copy of the core adds nothing; an uncorrelated, positive sleeve improves the core."""
    T._SIM, T._REGIMES, T._MIN_EXPOSURE = SimConfig(), None, 0.0
    idx = pd.date_range("2020-01-01", periods=4000, freq="4h", tz="UTC")
    rng = np.random.default_rng(9)
    core_r = rng.normal(0.0003, 0.01, 4000)
    div_r = rng.normal(0.0003, 0.01, 4000)          # independent, same quality
    expo = pd.Series(0.5, index=idx)
    core = {"A": (pd.Series(core_r, index=idx), expo)}
    copy = T.blend(core, core, 0.2)
    div = T.blend(core, {"A": (pd.Series(div_r, index=idx), expo)}, 0.2)
    s_core = T.extended_score(core, None, None, 8, 0, 0.0)
    s_copy = T.extended_score(copy, None, None, 8, 0, 0.0)
    s_div = T.extended_score(div, None, None, 8, 0, 0.0)
    assert s_copy["sharpe"] == pytest.approx(s_core["sharpe"])
    assert s_div["sharpe"] > s_core["sharpe"] + 0.1
