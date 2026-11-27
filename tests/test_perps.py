"""Long/short/flat with leverage on a simulated perpetuals venue."""

import numpy as np
import pandas as pd
import pytest

from crypto_ai.backtest import run_backtest
from crypto_ai.config import load_config
from crypto_ai.core.leverage import allowed_leverage
from crypto_ai.core.risk import RiskManager
from crypto_ai.core.venue import SimPerpVenue
from crypto_ai.data import synthetic_ohlcv
from crypto_ai.orchestrator import Orchestrator
from crypto_ai.research.simulate import SimConfig, simulate_asset
from crypto_ai.strategies import build_strategy


def test_short_profits_when_price_falls_and_fees_are_charged():
    v = SimPerpVenue(1000, fee_bps=5, slippage_bps=0, funding_rate_annual=0)
    v.rebalance("A", -10, 100)          # short $1000 = 1x
    assert v.equity({"A": 90}) == pytest.approx(1000 + 100 - 0.5)
    assert v.fees_paid == pytest.approx(0.5)


def test_funding_is_accrued_on_notional_both_sides_when_pessimistic():
    v = SimPerpVenue(1000, 0, 0, funding_rate_annual=0.219, bars_per_year=2190)
    v.rebalance("A", 20, 100)            # long 2x
    for _ in range(10):
        v.accrue({"A": 100})
    assert v.funding_paid == pytest.approx(2000 * 0.219 / 2190 * 10)
    s = SimPerpVenue(1000, 0, 0, funding_rate_annual=0.219, bars_per_year=2190, funding_mode="signed")
    s.rebalance("A", -20, 100)           # shorts receive under signed funding
    s.accrue({"A": 100})
    assert s.funding_paid < 0


def test_liquidation_at_maintenance_using_intrabar_low():
    v = SimPerpVenue(1000, 0, 0, funding_rate_annual=0, maintenance_margin=0.05, liquidation_fee=0.01)
    v.accrue({"A": 100})
    v.rebalance("A", 50, 100)            # 5x long
    ev = v.accrue({"A": 99}, lows={"A": 75}, highs={"A": 100})  # closes -1%, but wicked -25%
    assert ev and ev[0]["type"] == "liquidation"
    p_liq = ev[0]["prices"]["A"]
    # equity at liquidation == 5% of notional
    assert (1000 + 50 * (p_liq - 100)) == pytest.approx(0.05 * 50 * p_liq)
    assert v.units == {} and ev[0]["equity_after"] >= 0
    assert v.equity({"A": 99}) == pytest.approx(ev[0]["equity_after"])
    assert ev[0]["equity_after"] < 0.05 * 5000


def test_leverage_cap_and_liquidation_buffer():
    rm = RiskManager(2190, target_annual_vol=10.0, max_leverage=5.0, allow_short=True,
                     maintenance_margin=0.05, min_liq_distance_vol=3.0)
    for _ in range(300):
        rm.observe("A", 0.04); rm.observe("A", -0.04)     # ~190% annual vol
    rm.observe_equity(1000)
    d = rm.decide("t", {"A": -1.0}, {"A": "trend"})
    sd = rm.realized_vol("A") / np.sqrt(365)
    assert d.approved["A"] < 0
    assert abs(d.approved["A"]) == pytest.approx(1 / (3 * sd * 0.95 + 0.05))
    assert "liquidation buffer" in d.reasons["A"][-1]
    rm.leverage_cap = 1.0                                   # evidence ladder can lower it at runtime
    assert abs(rm.decide("t", {"A": 1.0}, {"A": "trend"}).approved["A"]) <= 1.0


def test_evidence_ladder():
    assert allowed_leverage(10, 3.0, 0.001) == 1.0          # too little forward data
    assert allowed_leverage(100, 1.2, 0.08) == 2.0
    assert allowed_leverage(200, 1.2, 0.04) == 3.0
    assert allowed_leverage(400, 2.0, 0.005) == 5.0
    assert allowed_leverage(400, 2.0, 0.005, max_leverage=3.0) == 3.0
    assert allowed_leverage(400, 2.0, 0.005, max_drawdown_hit=True) == 1.0


def test_leverage_above_ceiling_is_refused():
    cfg = load_config()
    cfg.perps.enabled, cfg.perps.leverage = True, 8.0
    with pytest.raises(ValueError):
        Orchestrator(cfg)


def test_perp_backtest_long_short_respects_leverage():
    cfg = load_config()
    cfg.perps.enabled, cfg.perps.leverage = True, 3.0
    cfg.risk.target_annual_vol = 1.5
    cfg.strategies.enabled = ["momentum", "breakout", "supertrend"]
    r = run_backtest(synthetic_ohlcv(2000, "4h", seed=12), cfg)
    expo = r.curve["exposure"]
    assert expo.min() < -0.5 and expo.max() > 0.5            # really long AND short
    assert expo.abs().max() <= 3.0 * 1.02 + 0.1                # cap (+ one bar of drift)
    assert r.curve["target"].abs().max() <= 3.0 + 1e-9
    assert r.broker.funding_paid > 0


def test_forced_liquidation_is_published_and_breaker_flattens():
    cfg = load_config()
    cfg.perps.enabled, cfg.perps.leverage, cfg.perps.min_liq_distance_vol = True, 5.0, 0.0
    cfg.risk.target_annual_vol = 50.0
    cfg.strategies.enabled = ["abs_momentum"]
    n = 900
    up = np.linspace(100, 200, n - 10)
    close = np.concatenate([up, [200] * 9, [200]])
    df = pd.DataFrame({"open": close, "high": close * 1.001, "low": close * 0.999, "close": close,
                       "volume": 1.0}, index=pd.date_range("2025-01-01", periods=n, freq="4h", tz="UTC"))
    df.iloc[-1, df.columns.get_loc("low")] = 150          # -25% wick on the last bar
    orch = Orchestrator(cfg)
    seen = []
    orch.bus.subscribe("liquidation", lambda m: seen.append(m.payload))
    orch.run(df)
    assert seen and orch.venue.liquidations == 1 and not any(orch.venue.units.values())


@pytest.mark.parametrize("name", ["momentum", "breakout", "supertrend"])
@pytest.mark.parametrize("lev,seed", [(2.0, 3), (5.0, 4)])
def test_fast_sim_matches_core_engine_on_perps(name, lev, seed):
    df = synthetic_ohlcv(1500, "4h", seed=seed)
    cfg = load_config()
    cfg.strategies.enabled = [name]
    cfg.portfolio.weighting = "equal"
    cfg.risk.high_vol_haircut, cfg.risk.max_drawdown, cfg.risk.target_annual_vol = 1.0, 1.0, 1.2
    cfg.risk.halt_drawdown = 1.0
    cfg.perps.enabled, cfg.perps.leverage, cfg.perps.min_liq_distance_vol = True, lev, 0.0
    orch = Orchestrator(cfg)
    orch.asset = "X"
    states = orch.run({"X": df}, start=0)
    eq = pd.Series([s["equity"] for s in states]).replace(0, np.nan)
    engine_ret = eq.pct_change().fillna(0).to_numpy()
    strat = build_strategy(name)
    sig = strat.signals(df).to_numpy().copy()
    sig[np.arange(1, len(df) + 1) < strat.warmup] = 0.0
    pp = cfg.perps
    sim = SimConfig(bars_per_year=2190, target_vol=1.2, max_leverage=lev, allow_short=True,
                    band=cfg.risk.rebalance_threshold, cost_bps=pp.taker_fee_bps + pp.slippage_bps,
                    slippage_bps=pp.slippage_bps, gross_tolerance=cfg.risk.gross_drift_tolerance, perp=True,
                    funding_rate_annual=pp.funding_rate_annual, maintenance_margin=pp.maintenance_margin,
                    liquidation_fee=pp.liquidation_fee)
    fast_ret, fast_expo, traded = simulate_asset(sig, df["close"].to_numpy(), sim, df["low"].to_numpy(),
                                                 df["high"].to_numpy())
    assert orch.venue.trades == int(traded.sum()) > 0
    assert np.abs(np.array([s["exposure"] for s in states]) - fast_expo).max() < 1e-9
    assert np.abs(engine_ret - fast_ret).max() < 1e-9


def test_hard_stop_caps_account_drawdown_and_needs_manual_reset():
    rm = RiskManager(2190, target_annual_vol=0.4, max_drawdown=0.15, cooldown_bars=2, halt_drawdown=0.25)
    for _ in range(50):
        rm.observe("A", 0.01)
    rm.observe_equity(1000)
    rm.observe_equity(860)                         # -14%: still trading
    assert rm.decide("t", {"A": 1.0}, {"A": "trend"}).approved["A"] > 0
    rm.observe_equity(840)                         # -16%: soft breaker, resets its own peak
    assert rm.decide("t", {"A": 1.0}, {"A": "trend"}).halted
    for _ in range(3):
        rm.decide("t", {"A": 1.0}, {"A": "trend"})
    rm.observe_equity(740)                         # -26% from the all-time high: HARD STOP
    d = rm.decide("t", {"A": 1.0}, {"A": "trend"})
    assert d.approved["A"] == 0 and "HARD STOP" in d.reasons["A"][0]
    rm.observe_equity(900)                         # recovering does NOT re-arm
    assert rm.decide("t", {"A": 1.0}, {"A": "trend"}).approved["A"] == 0
    rm.reset_halt()                                # only a human does this
    assert rm.decide("t", {"A": 1.0}, {"A": "trend"}).approved["A"] > 0


def test_backtest_drawdown_stays_near_the_hard_stop():
    cfg = load_config()
    cfg.perps.enabled, cfg.perps.leverage, cfg.risk.target_annual_vol = True, 5.0, 2.0
    cfg.strategies.enabled = ["momentum", "breakout", "supertrend"]
    r = run_backtest(synthetic_ohlcv(3000, "4h", seed=31), cfg)
    assert r.stats["max_drawdown"] < cfg.risk.halt_drawdown + 0.15   # stop + one bar's gap risk
