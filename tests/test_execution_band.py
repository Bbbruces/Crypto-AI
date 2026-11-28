"""No-trade band modes of the ExecutionManager (Q4)."""

import pytest

from crypto_ai.config import load_config
from crypto_ai.core.execution import ExecutionManager
from crypto_ai.core.venue import SimSpotVenue
from crypto_ai.research.league import V2_FROZEN_DEFAULTS


def test_absolute_is_default_and_unchanged():
    em = ExecutionManager(0.15)
    assert em.band_mode == "absolute" and em.band(0.03, 0.0) == 0.15 and em.band(0.9, 0.5) == 0.15
    assert load_config().risk.band_mode == "absolute"
    assert V2_FROZEN_DEFAULTS["risk"]["band_mode"] == "absolute"   # frozen league entries stay absolute


def test_relative_band_scales_with_position_size():
    em = ExecutionManager(0.25, band_mode="relative")
    assert em.band(0.04, 0.02) == pytest.approx(0.01)
    assert em.band(0.8, 0.6) == pytest.approx(0.2)


def test_dynamic_band_follows_whalley_wilmott_and_volatility():
    em = ExecutionManager(band_mode="dynamic", band_k=2.0, cost=0.0015, vol_ref=0.40)
    w = 0.3
    expected = 2.0 * (0.0015 * w * w * (1 - w) ** 2) ** (1 / 3)
    assert em.band(w, 0.2, vol=0.40) == pytest.approx(expected)
    assert em.band(w, 0.2, vol=0.80) == pytest.approx(expected * 2 ** (2 / 3))   # wider when volatile
    assert em.band(0.0, 0.0) == 0.0                                           # nothing to protect
    assert ExecutionManager(band_mode="dynamic", cost=0.003).band(w, 0) > em.band(w, 0)  # wider with costs
    with pytest.raises(ValueError):
        ExecutionManager(band_mode="nope")


def test_small_targets_trade_with_relative_band_but_not_absolute():
    """The absolute band blocks per-asset targets smaller than the band (Q1 finding)."""
    for mode, expect_trade in (("absolute", False), ("relative", True), ("dynamic", True)):
        v = SimSpotVenue(10_000, 10, 5)
        em = ExecutionManager(0.15, band_mode=mode, cost=0.0015)
        fills, _ = em.execute("t", {"A": 0.05}, {"A": 100.0}, v, vols={"A": 0.4})
        assert bool(fills) is expect_trade, mode
