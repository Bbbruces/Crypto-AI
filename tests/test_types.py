import pytest

from crypto_ai.core.types import AgentSignal
from crypto_ai.data import synthetic_ohlcv
from crypto_ai.strategies import REGISTRY


def test_agent_signal_validation_and_roundtrip():
    s = AgentSignal("momentum", "2026-01-01", "SOL", -0.75, "4h", confidence=0.82,
                    expected_return=0.025, market_regime="trend", reason="x")
    assert AgentSignal.from_dict(s.to_dict()) == s
    with pytest.raises(ValueError):
        AgentSignal("x", "t", "SOL", 1.5, "4h")
    with pytest.raises(ValueError):
        AgentSignal("x", "t", "SOL", 0.5, "4h", confidence=2.0)


@pytest.mark.parametrize("name", sorted(REGISTRY))
def test_every_strategy_emits_a_valid_standard_signal(name):
    df = synthetic_ohlcv(800, "4h", seed=3)
    out = REGISTRY[name]().output(df, "SOL", "4h", regime="range")
    assert out.asset == "SOL" and out.time_horizon == "4h" and out.market_regime == "range"
    assert -1 <= out.signal <= 1 and out.reason
    assert out.confidence is None  # literature rules have no calibrated confidence
