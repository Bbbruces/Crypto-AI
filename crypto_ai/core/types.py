"""Standard message types exchanged between the platform layers (schema-versioned)."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any

SCHEMA_VERSION = 1


@dataclass(frozen=True)
class AgentSignal:
    """Standard output of every strategy agent (literature rule, ML model or AI-generated).

    signal          target exposure in [-1, +1]: -1 max short, 0 flat, +1 max long
    confidence      calibrated probability-like score in [0, 1], or None when the agent has
                    no calibrated confidence (true for the literature strategies)
    expected_return expected return over `time_horizon`, or None when not modelled
    """

    strategy_id: str
    timestamp: str
    asset: str
    signal: float
    time_horizon: str
    confidence: float | None = None
    expected_return: float | None = None
    market_regime: str | None = None
    reason: str = ""
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self):
        if not (-1.0 <= self.signal <= 1.0) or math.isnan(self.signal):
            raise ValueError(f"{self.strategy_id}: signal {self.signal} outside [-1, 1]")
        if self.confidence is not None and not (0.0 <= self.confidence <= 1.0):
            raise ValueError(f"{self.strategy_id}: confidence {self.confidence} outside [0, 1]")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "AgentSignal":
        return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})


@dataclass
class TargetPortfolio:
    """Desired exposure per asset (fraction of equity, signed) before risk limits."""

    timestamp: str
    exposures: dict[str, float]
    weights: dict[str, float] = field(default_factory=dict)       # agent -> weight
    contributions: dict[str, dict[str, float]] = field(default_factory=dict)  # asset -> agent -> signal


@dataclass
class RiskDecision:
    timestamp: str
    approved: dict[str, float]                    # asset -> exposure after limits
    reasons: dict[str, list[str]] = field(default_factory=dict)
    halted: bool = False
    drawdown: float = 0.0
    realized_vol: dict[str, float] = field(default_factory=dict)


@dataclass
class Fill:
    timestamp: str
    asset: str
    side: str                 # buy | sell
    qty: float                # base units, positive
    price: float
    notional: float
    fee: float = 0.0
    venue: str = "sim"
    extra: dict[str, Any] = field(default_factory=dict)
