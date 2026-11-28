"""Q5: opt-in intrabar stops on sub-bars, forced-exit and liquidation slippage."""

import numpy as np
import pandas as pd
import pytest

from crypto_ai.config import load_config
from crypto_ai.core.venue import SimPerpVenue, SimSpotVenue
from crypto_ai.orchestrator import Orchestrator
from crypto_ai.research.benchmarks import ConstantSignal
from crypto_ai.research.league import V2_FROZEN_DEFAULTS


def _bars_with_wick(n=300, wick_at=250, depth=0.35):
    idx = pd.date_range("2022-01-01", periods=n, freq="4h", tz="UTC")
    rng = np.random.default_rng(0)
    close = 100 * np.exp(np.cumsum(rng.normal(0.001, 0.005, n)))
    df = pd.DataFrame({"open": close, "high": close * 1.002, "low": close * 0.998, "close": close, "volume": 1.0}, index=idx)
    sub_idx = pd.date_range(idx[0], periods=n * 16, freq="15min", tz="UTC")
    sc = np.repeat(close, 16)
    sub = pd.DataFrame({"open": sc, "high": sc * 1.001, "low": sc * 0.999, "close": sc, "volume": 1.0}, index=sub_idx)
    k = wick_at * 16 + 5                                     # 6th quarter-hour of the wick bar
    sub.iloc[k, sub.columns.get_loc("low")] = close[wick_at] * (1 - depth)
    df.iloc[wick_at, df.columns.get_loc("low")] = close[wick_at] * (1 - depth)
    return df, sub


def _run(intrabar, slip_bps=50.0):
    df, sub = _bars_with_wick()
    cfg = load_config()
    cfg.risk.target_annual_vol, cfg.risk.max_leverage, cfg.risk.high_vol_haircut = 100.0, 1.0, 1.0
    cfg.risk.rebalance_threshold, cfg.risk.max_drawdown, cfg.risk.halt_drawdown = 0.02, 0.15, 0.25
    cfg.risk.intrabar_stops, cfg.risk.forced_exit_slippage_bps = intrabar, slip_bps
    o = Orchestrator(cfg, venue=SimSpotVenue(10_000, 10, 5), strategies=[ConstantSignal()])
    o.asset = "A"
    o.set_subbars({"A": sub})
    events = []
    o.bus.subscribe("intrabar_stop", lambda m: events.append(m.payload))
    states = o.run({"A": df}, start=0)
    return o, states, events, df


def test_intrabar_stop_fires_on_a_wick_the_close_does_not_show():
    o_off, _, ev_off, _ = _run(False)
    assert ev_off == [] and not o_off.engine.risk.halted       # close-based: wick invisible
    o_on, states, ev_on, df = _run(True)
    assert len(ev_on) == 1 and ev_on[0]["reason"] == "halt" and ev_on[0]["sub_bar"] == 5
    assert o_on.engine.risk.halted and o_on.venue.position("A") == 0
    # exit at the wick low worsened by the forced slippage, not at the (recovered) close
    assert ev_on[0]["equity_after"] < ev_on[0]["equity_mark"]
    assert states[250]["equity"] == pytest.approx(ev_on[0]["equity_after"])
    assert states[250]["equity"] < states[249]["equity"] * 0.70


def test_forced_exit_slippage_costs_money():
    _, s0, _, _ = _run(True, slip_bps=0.0)
    _, s1, _, _ = _run(True, slip_bps=200.0)
    assert s1[-1]["equity"] < s0[-1]["equity"]


def test_intrabar_off_by_default_and_frozen():
    assert load_config().risk.intrabar_stops is False
    assert V2_FROZEN_DEFAULTS["risk"]["intrabar_stops"] is False


def test_path_selects_sub_bars_of_the_bar():
    df, sub = _bars_with_wick(n=10, wick_at=5)
    o = Orchestrator(load_config(), venue=SimSpotVenue(10_000), strategies=[ConstantSignal()])
    o.set_subbars({"A": sub})
    path = o._path(df.index[3])
    assert len(path) == 16 and path[0]["A"][0] == pytest.approx(float(sub["low"].iloc[48]))


def test_liquidation_slippage_reduces_what_is_left():
    def liq(slip):
        v = SimPerpVenue(1_000, 0, 0, 0, 2190, "pessimistic", 0.05, 0.01, liquidation_slippage_bps=slip)
        v.accrue({"A": 100.0})
        v.rebalance("A", 50, 100.0)                              # 5x long
        ev = v.accrue({"A": 90.0}, lows={"A": 80.0}, highs={"A": 100.0})
        assert ev and ev[0]["type"] == "liquidation"
        return v.cash
    assert liq(100.0) < liq(0.0)
