"""Jupiter Perps JLP-market simulation and historical funding schedule."""

import pandas as pd
import pytest

from crypto_ai.backtest import run_backtest
from crypto_ai.config import load_config
from crypto_ai.core.funding import FundingSchedule
from crypto_ai.core.venue import JupiterPerpVenue, SimPerpVenue
from crypto_ai.data import synthetic_ohlcv


def test_fees_follow_jupiter_docs():
    v = JupiterPerpVenue(10_000, base_fee_bps=6, borrow_rate_annual=0)
    v.rebalance("SOL", 200, 100)                        # $20k long, 2x
    assert v.fees_paid == pytest.approx(20_000 * (0.0006 + 0.0001))   # 6 bps + 1 bp linear impact
    assert v.equity({"SOL": 100}) == pytest.approx(10_000 - 14)
    big = JupiterPerpVenue(10_000_000, borrow_rate_annual=0)
    big.rebalance("SOL", 10_000, 100)                    # $1M -> ceil(1e6/375k) = 3 bps impact
    assert big.fees_paid == pytest.approx(1_000_000 * 0.0009)


def test_borrow_fee_is_paid_by_longs_and_shorts():
    for units in (100, -100):
        v = JupiterPerpVenue(10_000, borrow_rate_annual=0.219, bars_per_year=2190)
        v.rebalance("SOL", units, 100)
        for _ in range(10):
            v.accrue({"SOL": 100})
        assert v.funding_paid == pytest.approx(10_000 * 0.0001 * 10)


def test_liquidation_takes_all_position_collateral():
    v = JupiterPerpVenue(1_000, borrow_rate_annual=0)
    v.rebalance("SOL", 100, 100)                         # 10x long
    ev = v.accrue({"SOL": 95}, lows={"SOL": 89}, highs={"SOL": 100})  # -11% wick
    assert ev and ev[0]["type"] == "liquidation" and v.pos == {}
    assert v.equity({"SOL": 95}) == pytest.approx(0.0)  # isolated: whole collateral lost
    v2 = JupiterPerpVenue(1_000, borrow_rate_annual=0)
    v2.rebalance("SOL", 100, 100)
    assert v2.accrue({"SOL": 95}, lows={"SOL": 91}, highs={"SOL": 100}) == []   # -9%: still alive


def test_collateral_is_shared_across_positions():
    v = JupiterPerpVenue(10_000, borrow_rate_annual=0, base_fee_bps=0)
    v.rebalance("SOL", 100, 100)                         # $10k
    f = v.rebalance("ETH", -5, 2000)                     # $10k short
    assert f is not None
    cols = {a: p["collateral"] for a, p in v.pos.items()}
    assert cols["SOL"] == pytest.approx(cols["ETH"], rel=1e-3)
    assert v.equity({"SOL": 100, "ETH": 2000}) == pytest.approx(10_000 - 2, rel=1e-6)  # only impact fees


def test_funding_schedule_sums_events_per_bar():
    idx = pd.to_datetime(["2024-01-01 00:00", "2024-01-01 08:00", "2024-01-01 16:00", "2024-01-02 00:00"], utc=True)
    fs = FundingSchedule({"SOL": pd.Series([0.001, -0.002, 0.003, 0.0005], index=idx)})
    assert fs.rate("SOL", pd.Timestamp("2024-01-01 04:00", tz="UTC"), pd.Timestamp("2024-01-01 16:00", tz="UTC")) == pytest.approx(0.001)
    assert fs.rate("SOL", pd.Timestamp("2023-01-01", tz="UTC"), pd.Timestamp("2023-02-01", tz="UTC")) is None


def test_historical_funding_is_signed_on_the_generic_venue():
    idx = pd.date_range("2024-01-01", periods=10, freq="4h", tz="UTC")
    fs = FundingSchedule({"SOL": pd.Series(-0.01, index=idx)})          # negative: shorts pay
    for units, sign in ((-10, 1), (10, -1)):
        v = SimPerpVenue(1000, 0, 0, funding_schedule=fs)
        v.accrue({"SOL": 100}, timestamp=idx[0])
        v.rebalance("SOL", units, 100)
        v.accrue({"SOL": 100}, timestamp=idx[1])
        assert sign * v.funding_paid > 0


def test_jupiter_venue_backtest_runs_long_short():
    cfg = load_config()
    cfg.perps.enabled, cfg.perps.venue, cfg.perps.leverage = True, "jupiter", 3.0
    cfg.risk.target_annual_vol = 1.2
    cfg.strategies.enabled = ["momentum", "breakout", "supertrend"]
    r = run_backtest(synthetic_ohlcv(2000, "4h", seed=12), cfg)
    assert r.curve["exposure"].min() < -0.3 and r.curve["exposure"].max() > 0.3
    assert r.broker.funding_paid > 0 and r.broker.trades > 0


def test_resizing_conserves_equity_and_charges_fees_on_the_change_only():
    v = JupiterPerpVenue(10_000, base_fee_bps=6, borrow_rate_annual=0)
    v.accrue({"SOL": 100})
    v.rebalance("SOL", 100, 100)                         # open $10k: fee 6+1 bp = $7
    v.accrue({"SOL": 110})
    eq = v.equity({"SOL": 110})
    assert eq == pytest.approx(10_000 - 7 + 1_000)
    v.rebalance("SOL", 150, 110)                         # +50 units = $5,500: fee 7 bp = $3.85
    assert v.equity({"SOL": 110}) == pytest.approx(eq - 3.85)
    v.rebalance("SOL", 40, 110)                          # -110 units = $12,100: fee $8.47
    assert v.equity({"SOL": 110}) == pytest.approx(eq - 3.85 - 8.47)
    v.accrue({"SOL": 120})
    assert v.equity({"SOL": 120}) == pytest.approx(eq - 3.85 - 8.47 + 40 * 10)


def test_redistribution_uses_current_marks_for_other_assets():
    v = JupiterPerpVenue(10_000, base_fee_bps=0, borrow_rate_annual=0)
    v.accrue({"SOL": 100, "ETH": 2000})
    v.rebalance("SOL", 50, 100)                          # $5k
    v.accrue({"SOL": 120, "ETH": 2000})                  # SOL +20% -> +$1,000
    v.rebalance("ETH", 2, 2000)                          # $4k
    assert v.equity({"SOL": 120, "ETH": 2000}) == pytest.approx(11_000 - 0.5 - 0.4)  # 1 bp impact on each
