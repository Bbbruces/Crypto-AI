"""Parity: the fast research simulator must agree with the core Engine (principle 4).

The tournament screens thousands of variants with the fast simulator; finalists and
live trading use the core Engine. If these two disagree, research results do not carry
over to trading.
"""

import numpy as np
import pandas as pd
import pytest

from crypto_ai.config import load_config
from crypto_ai.core.venue import SimSpotVenue
from crypto_ai.data import synthetic_ohlcv
from crypto_ai.orchestrator import Orchestrator
from crypto_ai.research.simulate import SimConfig, simulate_asset
from crypto_ai.strategies import build_strategy

STRATEGIES = ["momentum", "breakout", "rsi_reversion", "kalman_trend", "obv"]


@pytest.mark.parametrize("name", STRATEGIES)
@pytest.mark.parametrize("seed", [5, 6])
def test_fast_sim_matches_core_engine(name, seed):
    df = synthetic_ohlcv(1500, "4h", seed=seed)
    cfg = load_config()
    cfg.strategies.enabled = [name]
    cfg.portfolio.weighting = "equal"
    cfg.risk.high_vol_haircut = 1.0
    cfg.risk.max_drawdown = 1.0
    cfg.risk.halt_drawdown = 1.0
    fee, slip = 10.0, 5.0
    venue = SimSpotVenue(10_000, fee, slip)
    orch = Orchestrator(cfg, venue=venue)
    orch.asset = "X"
    states = orch.run({"X": df}, start=0)
    equity = pd.Series([s["equity"] for s in states], index=df.index)
    engine_ret = equity.pct_change().fillna(0).to_numpy()

    strat = build_strategy(name)
    sig = strat.signals(df).to_numpy().copy()
    sig[np.arange(1, len(df) + 1) < strat.warmup] = 0.0
    sim = SimConfig(bars_per_year=2190, target_vol=cfg.risk.target_annual_vol, band=cfg.risk.rebalance_threshold,
                    cost_bps=fee + slip, slippage_bps=slip, gross_tolerance=cfg.risk.gross_drift_tolerance)
    fast_ret, fast_expo, traded = simulate_asset(sig, df["close"].to_numpy(), sim)

    engine_expo = np.array([s["exposure"] for s in states])
    trades_engine = venue.trades
    assert trades_engine == int(traded.sum()) > 0
    assert np.abs(engine_expo - fast_expo).max() < 1e-9
    assert np.abs(engine_ret - fast_ret).max() < 1e-9
    assert np.prod(1 + engine_ret) == pytest.approx(np.prod(1 + fast_ret), rel=1e-9)
