"""Strategy interface.

A strategy maps an OHLCV history to a *causal* signal series in [-1, 1]:
the value at time t may only use data up to and including bar t.
+1 = maximally long, -1 = maximally short, 0 = flat.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

import pandas as pd


class Strategy(ABC):
    name: str = "base"
    #: which market regimes this strategy tends to work in
    regime_affinity: dict[str, float] = {"trend": 1.0, "range": 1.0, "high_vol": 1.0}
    #: minimum bars of history before the signal is meaningful
    warmup: int = 50

    @abstractmethod
    def signals(self, df: pd.DataFrame) -> pd.Series:
        """Return a signal series aligned to df.index, values in [-1, 1]."""

    def latest(self, df: pd.DataFrame) -> float:
        if len(df) < self.warmup:
            return 0.0
        value = self.signals(df).iloc[-1]
        return 0.0 if pd.isna(value) else float(max(-1.0, min(1.0, value)))
