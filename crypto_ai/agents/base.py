"""Agent primitives: messages, a topic-based message bus and the Agent base class.

Agents never call each other directly. Each cycle the orchestrator publishes a
``bar`` message; agents subscribed to a topic react and publish their own
messages. Every message is journaled, so each trading decision is auditable.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import pandas as pd


@dataclass
class Message:
    topic: str
    sender: str
    payload: dict[str, Any]
    timestamp: pd.Timestamp | None = None


@dataclass
class MessageBus:
    journal_path: Path | None = None
    #: high-volume topics carrying raw data are not journaled
    journal_skip: frozenset[str] = frozenset({"bar", "combine"})
    _subs: dict[str, list[Callable[[Message], None]]] = field(default_factory=lambda: defaultdict(list))
    #: latest message per (topic, sender) — the shared "blackboard"
    latest: dict[tuple[str, str], Message] = field(default_factory=dict)

    def subscribe(self, topic: str, handler: Callable[[Message], None]) -> None:
        self._subs[topic].append(handler)

    def publish(self, msg: Message) -> None:
        self.latest[(msg.topic, msg.sender)] = msg
        if self.journal_path is not None and msg.topic not in self.journal_skip:
            record = {"timestamp": str(msg.timestamp), "topic": msg.topic,
                      "sender": msg.sender, "payload": msg.payload}
            with self.journal_path.open("a") as fh:
                fh.write(json.dumps(record, default=str) + "\n")
        for handler in list(self._subs[msg.topic]):
            handler(msg)

    def collect(self, topic: str) -> dict[str, Message]:
        """All latest messages on a topic, keyed by sender."""
        return {s: m for (t, s), m in self.latest.items() if t == topic}


class Agent:
    """Base class. Subclasses declare ``subscribes`` and implement ``handle``."""

    name: str = "agent"
    subscribes: tuple[str, ...] = ()

    def __init__(self, bus: MessageBus):
        self.bus = bus
        for topic in self.subscribes:
            bus.subscribe(topic, self.handle)

    def handle(self, msg: Message) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def emit(self, topic: str, payload: dict[str, Any], timestamp: pd.Timestamp | None) -> None:
        self.bus.publish(Message(topic, self.name, payload, timestamp))
