import io
import json
import urllib.error

import pandas as pd
import pytest

from crypto_ai.agents import Message, MessageBus, NotifierAgent
from crypto_ai.notify import DiscordNotifier, NullNotifier, notifier_from_env
from crypto_ai.orchestrator import Orchestrator

TS = pd.Timestamp("2026-01-01", tz="UTC")


class Recorder:
    enabled = True

    def __init__(self):
        self.sent = []

    def send(self, title, description="", level="info", fields=None, mention=False):
        self.sent.append({"title": title, "description": description, "level": level,
                          "fields": fields or {}, "mention": mention})
        return True


def _agent(**kw):
    bus, rec = MessageBus(), Recorder()
    NotifierAgent(bus, rec, "SOL/USDC", **kw)
    return bus, rec


def test_fill_message_links_to_solscan():
    bus, rec = _agent()
    bus.publish(Message("fill", "execution", {"side": "buy", "qty": 1.5, "price": 70.0, "notional": 105.0,
                                              "route": ["Orca", "Raydium"], "signature": "abc"}, TS))
    msg = rec.sent[-1]
    assert "BUY" in msg["title"] and msg["level"] == "buy"
    assert "solscan.io/tx/abc" in msg["description"]
    assert msg["fields"]["Route"] == "Orca → Raydium"


def test_circuit_breaker_alerts_once_and_on_recovery():
    bus, rec = _agent()
    halted = {"exposure": 0.0, "drawdown": 0.26, "reasons": ["drawdown 26% >= 25%: flatten"]}
    cooldown = {"exposure": 0.0, "drawdown": 0.0, "reasons": ["circuit breaker cooldown (3 bars left)"]}
    for p in (halted, cooldown, cooldown):
        bus.publish(Message("target", "risk", p, TS))
    assert len(rec.sent) == 1 and rec.sent[0]["mention"] and rec.sent[0]["level"] == "error"
    bus.publish(Message("target", "risk", {"exposure": 0.3, "reasons": []}, TS))
    assert "opgeheven" in rec.sent[-1]["title"]


def test_regime_change_summary_and_advice():
    bus, rec = _agent(summary_every_bars=2)
    for regime in ("trend", "trend", "range"):
        bus.publish(Message("regime", "regime", {"regime": regime, "efficiency": 0.2, "vol_percentile": 0.5}, TS))
    assert [m["title"] for m in rec.sent] == ["🔄 Regime: trend → range"]
    status = {"equity": 1000.0, "exposure": 0.2, "target": 0.2, "price": 70.0, "regime": "range"}
    bus.publish(Message("status", "o", status, TS))
    bus.publish(Message("status", "o", status, TS))
    assert rec.sent[-1]["title"].startswith("📊")
    bus.publish(Message("advice", "llm_analyst", {"stance": "approve", "exposure_multiplier": 1.0}, TS))
    bus.publish(Message("advice", "llm_analyst", {"stance": "veto", "exposure_multiplier": 0.0,
                                                  "rationale": "signals conflict"}, TS))
    assert "veto" in rec.sent[-1]["title"] and len(rec.sent) == 3


def test_inactive_agent_is_silent():
    bus = MessageBus()
    rec = Recorder()
    agent = NotifierAgent(bus, rec)
    agent.active = False
    bus.publish(Message("fill", "execution", {"side": "sell", "qty": 1, "price": 1}, TS))
    assert rec.sent == []


def test_rejected_trade_reaches_discord(cfg, df):
    class RejectingVenue:
        name, trades, rejections = "reject", 0, []

        def equity(self, prices):
            return 1000.0

        def position(self, asset):
            return 0.0

        def rebalance(self, asset, units, price):
            self.rejections.append("price impact 2.00% > 0.5%")
            return None

    rec = Recorder()
    cfg.strategies.enabled = ["abs_momentum"]
    orch = Orchestrator(cfg, notifier=rec, venue=RejectingVenue())
    up = df.copy()
    up["close"] = up["high"] = up["open"] = pd.Series(range(1, len(df) + 1), index=df.index, dtype=float) + 100
    up["low"] = up["close"] - 0.5
    orch.run(up)
    assert any("geweigerd" in m["title"] for m in rec.sent)


def test_orchestrator_sends_fill_notifications(cfg, df):
    rec = Recorder()
    orch = Orchestrator(cfg, notifier=rec)
    orch.run(df)
    assert orch.broker.trades > 0
    assert sum(m["level"] in ("buy", "sell") for m in rec.sent) == orch.broker.trades


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_discord_payload_and_429_retry(monkeypatch):
    calls = []

    def fake_urlopen(req, timeout):
        calls.append(json.loads(req.data))
        if len(calls) == 1:
            raise urllib.error.HTTPError(req.full_url, 429, "rate", {}, io.BytesIO(b'{"retry_after": 0.01}'))
        return _Resp(b"")

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    n = DiscordNotifier("https://discord.com/api/webhooks/1/x", mention="<@42>")
    assert n.send("t", "d", level="sell", fields={"a": 1}, mention=True)
    assert len(calls) == 2
    body = calls[-1]
    assert body["content"] == "<@42>" and body["embeds"][0]["fields"][0] == {"name": "a", "value": "1", "inline": True}


def test_discord_failure_never_raises(monkeypatch):
    def boom(req, timeout):
        raise urllib.error.URLError("down")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    assert DiscordNotifier("https://discord.com/api/webhooks/1/x").send("t") is False


def test_notifier_from_env(monkeypatch):
    monkeypatch.delenv("DISCORD_WEBHOOK_URL", raising=False)
    assert isinstance(notifier_from_env(), NullNotifier)
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.com/api/webhooks/1/x")
    assert isinstance(notifier_from_env(), DiscordNotifier)
    with pytest.raises(ValueError):
        DiscordNotifier("http://insecure")
