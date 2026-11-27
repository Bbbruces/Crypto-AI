"""Strategy interface.

A strategy maps an OHLCV history to a *causal* signal series in [-1, 1]
(the value at t may only use data up to and including bar t). +1 = max long,
-1 = max short, 0 = flat.

Every strategy is grounded in a published theory (``theory``), has literature
default parameters (``defaults``) and a search space (``space``) that the
tournament uses to mutate it.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

REGIME_AFFINITY = {
    "trend": {"trend": 1.5, "range": 0.4, "high_vol": 0.8},
    "reversion": {"trend": 0.3, "range": 1.6, "high_vol": 0.6},
    "volume": {"trend": 1.2, "range": 0.8, "high_vol": 0.9},
    "volatility": {"trend": 1.0, "range": 0.8, "high_vol": 1.2},
    "calendar": {"trend": 1.0, "range": 1.0, "high_vol": 1.0},
    "statistical": {"trend": 1.0, "range": 1.0, "high_vol": 1.0},
}


class Strategy:
    name: str = "base"
    category: str = "statistical"
    theory: str = ""
    defaults: dict[str, Any] = {}
    #: param -> (low, high, "int" | "float")
    space: dict[str, tuple[float, float, str]] = {}

    def __init__(self, **params: Any):
        unknown = set(params) - set(self.defaults)
        if unknown:
            raise ValueError(f"{self.name}: unknown params {sorted(unknown)}")
        self.p: dict[str, Any] = {**self.defaults, **params}
        for key, (_, _, kind) in self.space.items():
            if kind == "int":
                self.p[key] = int(round(self.p[key]))

    @property
    def regime_affinity(self) -> dict[str, float]:
        return REGIME_AFFINITY[self.category]

    @property
    def warmup(self) -> int:
        ints = [v for k, v in self.p.items() if self.space.get(k, (0, 0, ""))[2] == "int"]
        return int(max(ints, default=20) * 1.2 + 10)

    def compute(self, df: pd.DataFrame) -> pd.Series | np.ndarray:  # pragma: no cover
        raise NotImplementedError

    def signals(self, df: pd.DataFrame) -> pd.Series:
        raw = self.compute(df)
        s = pd.Series(np.asarray(raw, dtype=float), index=df.index)
        return s.replace([np.inf, -np.inf], np.nan).fillna(0.0).clip(-1, 1)

    def latest(self, df: pd.DataFrame) -> float:
        if len(df) < self.warmup:
            return 0.0
        return float(self.signals(df).iloc[-1])

    # ---- standard agent output (schema v1) ---------------------------------------------
    def describe(self, value: float) -> str:
        """Human-readable reason for a signal value (override for richer explanations)."""
        side = "long" if value > 0 else "short" if value < 0 else "flat"
        return f"{self.label}: {side} {value:+.2f} — {self.theory.split(' — ')[0]}"

    def output(self, df: pd.DataFrame, asset: str, timeframe: str, regime: str | None = None,
               signals: pd.Series | None = None):
        """Latest standard AgentSignal. Pass precomputed `signals` to avoid recomputation."""
        from ..core.types import AgentSignal

        s = self.signals(df) if signals is None else signals
        value = float(s.iloc[-1]) if len(df) >= self.warmup else 0.0
        return AgentSignal(strategy_id=self.label, timestamp=str(df.index[-1]), asset=asset,
                           signal=value, time_horizon=timeframe, confidence=None,
                           expected_return=None, market_regime=regime, reason=self.describe(value))

    def spec(self) -> dict[str, Any]:
        return {"name": self.name, "params": dict(self.p)}

    @property
    def label(self) -> str:
        changed = {k: v for k, v in self.p.items() if v != self.defaults.get(k)}
        if not changed:
            return self.name
        return self.name + "(" + ",".join(f"{k}={v:.3g}" if isinstance(v, float) else f"{k}={v}"
                                          for k, v in changed.items()) + ")"
