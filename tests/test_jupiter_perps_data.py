"""Jupiter Perps on-chain decoding (offline fixture) and the venue options derived from it."""

import base64
import json
from pathlib import Path

import pytest

from crypto_ai.core.venue import JupiterPerpVenue
from crypto_ai.solana.jupiter_perps_data import (IdlDecoder, account_discriminator, b58encode, jump_rate_bps,
                                                 realised_borrow_rates, summarise_custody)

FIX = json.loads((Path(__file__).parent / "fixtures" / "jupiter_sol_custody_20261128.json").read_text())


def _sol_summary():
    raw = base64.b64decode(FIX["custody_base64"])
    c = IdlDecoder(FIX["idl"]).decode_account("Custody", raw)
    c["_address"] = FIX["custody_address"]
    return summarise_custody(c)


def test_b58_and_discriminator():
    assert b58encode(b"\0\0\x01") == "112"
    assert len(account_discriminator("Custody")) == 8


def test_decoder_reads_the_sol_custody_with_the_onchain_idl():
    s = _sol_summary()
    assert s["asset"] == "SOL" and not s["is_stable"]
    assert s["impact_usd_per_bp"] == pytest.approx(375_000)     # matches JupiterPerpVenue.IMPACT_USD_PER_BP
    assert s["max_position_size_usd"] == pytest.approx(JupiterPerpVenue.MAX_POSITION_USD["SOL"])
    assert s["max_leverage"] == pytest.approx(500)                # maintenance margin 1/500
    assert s["open_fee_bps"] == s["close_fee_bps"] == 6
    assert 0 <= s["utilisation"] <= 1 and s["jump_rate"]["target_util"] == pytest.approx(0.8)
    assert 0.10 <= s["borrow_rate_annual_model"] <= 0.35          # between minRate and targetRate below target util
    ai = s["additive_impact"]
    assert (ai["exponent"], ai["threshold_usd"], ai["max_fee_bps"]) == pytest.approx(JupiterPerpVenue.ADDITIVE_IMPACT["SOL"][1:])


def test_decoder_rejects_wrong_account_type():
    raw = base64.b64decode(FIX["custody_base64"])
    with pytest.raises(ValueError):
        IdlDecoder(FIX["idl"]).decode_account("Pool", raw)


def test_jump_rate_formula():
    assert jump_rate_bps(0.0, 1000, 3500, 15000, 0.8) == pytest.approx(1000)
    assert jump_rate_bps(0.4, 1000, 3500, 15000, 0.8) == pytest.approx(2250)
    assert jump_rate_bps(0.8, 1000, 3500, 15000, 0.8) == pytest.approx(3500)
    assert jump_rate_bps(0.9, 1000, 3500, 15000, 0.8) == pytest.approx(9250)
    assert jump_rate_bps(1.5, 1000, 3500, 15000, 0.8) == pytest.approx(15000)


def test_realised_borrow_rate_from_cumulative_index():
    a = [{"custody": "x", "asset": "SOL", "cumulative_interest_rate": 1_000_000_000, "cumulative_last_update": 0}]
    b = [{"custody": "x", "asset": "SOL", "cumulative_interest_rate": 1_000_000_000 + 13_000_000, "cumulative_last_update": 365 * 86400 // 10}]
    assert realised_borrow_rates(a, b)["SOL"] == pytest.approx(0.13, rel=1e-6)


def test_new_venue_options_default_off_and_unchanged():
    v0 = JupiterPerpVenue(10_000_000, borrow_rate_annual=0)
    v0.rebalance("SOL", 200_000, 100)                             # $20M: above the $10M cap
    assert v0.position("SOL") == 200_000 and v0.rejections == []
    assert "not applied" in v0.provenance["position_caps"]
    assert "proxy" in v0.provenance["prices"] and "approximation" in v0.provenance["borrow"]


def test_position_cap_clips_target():
    v = JupiterPerpVenue(10_000_000, borrow_rate_annual=0, position_caps=True)
    v.rebalance("SOL", 200_000, 100)
    assert v.position("SOL") == pytest.approx(100_000)            # $10M
    assert v.rejections and "maxPositionSizeUsd" in v.rejections[0]


def test_additive_impact_adds_cost_for_large_orders_only():
    small = JupiterPerpVenue(10_000, borrow_rate_annual=0, additive_impact=True)
    small.rebalance("SOL", 200, 100)                              # $20k: (0.02)^1.25 = 0.0075 bp extra
    assert small.fees_paid == pytest.approx(20_000 * (0.0007 + 0.02 ** 1.25 / 1e4))
    big = JupiterPerpVenue(10_000_000, borrow_rate_annual=0, additive_impact=True)
    big.rebalance("SOL", 10_000, 100)                             # $1M: +1 bp on top of 6 + 3
    assert big.fees_paid == pytest.approx(1_000_000 * 0.0010)


def test_short_borrow_rate_separate():
    v = JupiterPerpVenue(10_000, borrow_rate_annual=0.219, short_borrow_rate_annual=0.0219, bars_per_year=2190)
    v.rebalance("SOL", -100, 100)
    v.accrue({"SOL": 100})
    assert v.funding_paid == pytest.approx(10_000 * 0.00001)


def test_generic_venue_has_provenance_and_run_period_accepts_a_venue():
    from crypto_ai.config import load_config
    from crypto_ai.core.venue import SimPerpVenue
    from crypto_ai.data import synthetic_ohlcv
    from crypto_ai.research.benchmarks import ConstantSignal, run_period
    assert "approximation" in SimPerpVenue().provenance["funding"]
    df = synthetic_ohlcv(600, seed=3)
    cfg = load_config()
    cfg.perps.enabled = True
    venue = JupiterPerpVenue(10_000, borrow_rate_annual=0.14)
    res = run_period(cfg, {"SOL": df}, df.index[300], df.index[-1], [ConstantSignal()], venue=venue)
    assert res["venue"] is venue and venue.funding_paid > 0 and len(res["equity"]) > 250


def test_floored_abs_schedule():
    import pandas as pd
    from crypto_ai.core.funding import FundingSchedule
    from crypto_ai.research.jupiter_sensitivity import FlooredAbsSchedule
    idx = pd.to_datetime(["2021-01-01 08:00", "2021-01-01 16:00"], utc=True)
    fs = FlooredAbsSchedule(FundingSchedule({"SOL": pd.Series([-0.003, 0.0], index=idx)}), 0.10)
    t0, t1, t2 = (pd.Timestamp(x, tz="UTC") for x in ("2021-01-01 04:00", "2021-01-01 12:00", "2021-01-01 20:00"))
    assert fs.rate("SOL", t0, t1) == pytest.approx(0.003)                 # |negative funding|
    assert fs.rate("SOL", t1, t2) == pytest.approx(0.10 * 8 / (365 * 24))  # floor
