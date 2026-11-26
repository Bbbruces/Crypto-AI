"""LLM analyst agent (optional) powered by Claude.

Every ``interval_bars`` it receives a compact snapshot of what the quant agents
see (regime, per-strategy signals/weights/Sharpe, proposed exposure, recent
price action) and returns a structured verdict. By design it can only
*reduce* risk: the risk agent clamps its multiplier to [0, 1]. If the API is
unavailable the quant system keeps running on the last advice.

Topic flow: allocation -> advice.

Note: do not trust backtests that include this agent — the model may "know"
how historical periods played out. Evaluate it forward (paper trading).
"""

from __future__ import annotations

import json
import logging
from typing import Any

from .base import Agent, Message, MessageBus

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are the risk-review analyst in a multi-agent quantitative crypto trading system.
Quant agents (momentum, mean reversion, breakout, MA trend) generate signals; a portfolio agent
combines them into a proposed exposure; a risk agent applies volatility targeting and limits.

Your job: sanity-check the proposed exposure given the data you are shown and return an
exposure_multiplier between 0 and 1. 1.0 means "no objection". Lower it when you see concrete
reasons for caution: signals strongly disagreeing, a regime the dominant strategy is poorly suited
to, a sharp unexplained move, or the proposal contradicting recent price action. You cannot
increase risk. Base your judgement only on the numbers provided, keep the rationale to one or two
sentences, and do not invent news or events."""

ADVICE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "stance": {"type": "string", "enum": ["approve", "reduce", "veto"]},
        "exposure_multiplier": {"type": "number", "description": "Between 0 and 1."},
        "rationale": {"type": "string"},
    },
    "required": ["stance", "exposure_multiplier", "rationale"],
    "additionalProperties": False,
}


class LLMAnalystAgent(Agent):
    name = "llm_analyst"
    subscribes = ("allocation",)

    def __init__(self, bus: MessageBus, model: str = "claude-opus-5-5", effort: str = "medium",
                 interval_bars: int = 24, client: Any | None = None):
        self.model = model
        self.effort = effort
        self.interval = interval_bars
        self._client = client
        self._counter = 0
        self.active = True  # the live loop disables it while warming up on history
        self.history_provider = None  # set by the orchestrator: () -> DataFrame
        super().__init__(bus)

    @property
    def client(self):
        if self._client is None:
            import anthropic  # optional dependency

            self._client = anthropic.Anthropic()
        return self._client

    def _snapshot(self, allocation: dict[str, Any]) -> dict[str, Any]:
        snap: dict[str, Any] = {k: allocation[k] for k in ("raw_exposure", "regime", "weights", "signals", "sharpe")}
        regime = self.bus.collect("regime").get("regime")
        if regime:
            snap["regime_detail"] = regime.payload
        if self.history_provider is not None:
            close = self.history_provider()["close"]
            snap["recent_returns_pct"] = {
                f"{n}_bars": round(float(close.iloc[-1] / close.iloc[-n - 1] - 1) * 100, 2)
                for n in (1, 6, 24, 72, 168) if len(close) > n
            }
        return snap

    def consult(self, snapshot: dict[str, Any]) -> dict[str, Any] | None:
        response = self.client.beta.messages.create(
            model=self.model,
            max_tokens=4000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=SYSTEM_PROMPT,
            output_config={"effort": self.effort,
                           "format": {"type": "json_schema", "schema": ADVICE_SCHEMA}},
            messages=[{"role": "user", "content": "Current state:\n" + json.dumps(snapshot, indent=2)}],
        )
        if response.stop_reason == "refusal":
            log.warning("LLM analyst refused: %s", getattr(response, "stop_details", None))
            return None
        text = "".join(b.text for b in response.content if getattr(b, "type", None) == "text")
        advice = json.loads(text)
        advice["exposure_multiplier"] = max(0.0, min(1.0, float(advice["exposure_multiplier"])))
        return advice

    def handle(self, msg: Message) -> None:
        if not self.active:
            return
        self._counter += 1
        if (self._counter - 1) % self.interval:
            return
        try:
            advice = self.consult(self._snapshot(msg.payload))
        except Exception as exc:  # advisory overlay: never take the trading loop down
            log.warning("LLM analyst unavailable, keeping previous advice: %s", exc)
            return
        if advice is not None:
            self.emit("advice", advice, msg.timestamp)
