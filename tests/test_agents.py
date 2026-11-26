from types import SimpleNamespace

import pandas as pd

from crypto_ai.agents import LLMAnalystAgent, Message, MessageBus, PortfolioAgent, RiskAgent
from crypto_ai.execution import PaperBroker

TS = pd.Timestamp("2024-01-01", tz="UTC")


def _allocation(bus, raw=1.0, regime="trend"):
    bus.publish(Message("allocation", "portfolio", {"raw_exposure": raw, "regime": regime,
                                                    "weights": {}, "signals": {}, "sharpe": {}}, TS))
    return bus.collect("target")["risk"].payload


def _risk(bus, **kw):
    risk = RiskAgent(bus, bars_per_year=8760, **kw)
    for _ in range(200):
        risk.observe(0.004 if _ % 2 else -0.004, 10_000)  # ~37% annualised vol
    return risk


def test_bus_routes_and_keeps_latest():
    bus = MessageBus()
    seen = []
    bus.subscribe("x", seen.append)
    bus.publish(Message("x", "a", {"v": 1}, TS))
    bus.publish(Message("x", "a", {"v": 2}, TS))
    assert [m.payload["v"] for m in seen] == [1, 2]
    assert bus.collect("x")["a"].payload["v"] == 2


def test_risk_long_only_and_leverage_cap():
    bus = MessageBus()
    _risk(bus, target_annual_vol=5.0, max_leverage=1.0)
    assert _allocation(bus, raw=1.0)["exposure"] == 1.0
    assert _allocation(bus, raw=-1.0)["exposure"] == 0.0


def test_llm_advice_can_only_reduce_risk():
    bus = MessageBus()
    _risk(bus, target_annual_vol=0.2)
    base = _allocation(bus)["exposure"]
    bus.publish(Message("advice", "llm_analyst", {"exposure_multiplier": 3.0}, TS))
    assert _allocation(bus)["exposure"] == base
    bus.publish(Message("advice", "llm_analyst", {"exposure_multiplier": 0.5}, TS))
    assert abs(_allocation(bus)["exposure"] - base * 0.5) < 1e-12


def test_drawdown_circuit_breaker():
    bus = MessageBus()
    risk = _risk(bus, target_annual_vol=0.2, max_drawdown=0.2, cooldown_bars=3)
    risk.observe(0.0, 7_000)  # 30% drawdown
    assert _allocation(bus)["exposure"] == 0.0
    for _ in range(3):
        assert _allocation(bus)["exposure"] == 0.0
    assert _allocation(bus)["exposure"] > 0.0


def test_portfolio_rewards_the_winning_strategy():
    bus = MessageBus()
    PortfolioAgent(bus, halflife=20, min_weight=0.0, regime_tilt=0.0)
    for i in range(100):
        r = 0.01 if i % 2 else -0.01
        bus.publish(Message("signal", "s:good", {"strategy": "good", "value": -1.0 if i % 2 else 1.0, "affinity": {}}, TS))
        bus.publish(Message("signal", "s:bad", {"strategy": "bad", "value": 1.0 if i % 2 else -1.0, "affinity": {}}, TS))
        bus.publish(Message("combine", "orchestrator", {"bar_return": r}, TS))
    w = bus.collect("allocation")["portfolio"].payload["weights"]
    assert w["good"] > 0.9 > w["bad"]


def test_paper_broker_accounting():
    b = PaperBroker(cash=1000, fee_bps=10, slippage_bps=0)
    b.rebalance(1.0, 500)
    assert b.position == 1.0
    assert abs(b.cash - (500 - 0.5)) < 1e-9
    b.rebalance(0.0, 600)
    assert abs(b.equity(600) - (1000 - 0.5 + 100 - 0.6)) < 1e-9


class FakeClient:
    def __init__(self, text, stop_reason="end_turn"):
        self.calls = []
        response = SimpleNamespace(stop_reason=stop_reason,
                                   content=[SimpleNamespace(type="text", text=text)])
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: (self.calls.append(kw), response)[1]))


def test_llm_agent_publishes_structured_advice_on_interval():
    bus = MessageBus()
    client = FakeClient('{"stance": "reduce", "exposure_multiplier": 0.4, "rationale": "signals disagree"}')
    LLMAnalystAgent(bus, interval_bars=3, client=client)
    for _ in range(4):
        _allocation_msg = Message("allocation", "portfolio", {"raw_exposure": 0.5, "regime": "range",
                                                             "weights": {}, "signals": {}, "sharpe": {}}, TS)
        bus.publish(_allocation_msg)
    assert len(client.calls) == 2  # bars 1 and 4
    assert client.calls[0]["output_config"]["format"]["type"] == "json_schema"
    assert bus.collect("advice")["llm_analyst"].payload["exposure_multiplier"] == 0.4


def test_llm_agent_failure_is_non_fatal():
    bus = MessageBus()
    LLMAnalystAgent(bus, interval_bars=1, client=FakeClient("not json"))
    bus.publish(Message("allocation", "portfolio", {"raw_exposure": 0.5, "regime": "range",
                                                   "weights": {}, "signals": {}, "sharpe": {}}, TS))
    assert "llm_analyst" not in bus.collect("advice")
