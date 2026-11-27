"""SignalBook: every agent's signal for every asset and bar, computed causally over the
FULL available history (identical in backtest and live: live simply reads the last row)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..strategies import Strategy
from .regime import regime_series
from .types import AgentSignal


def unique_strategies(strategies: list[Strategy]) -> list[Strategy]:
    seen, out = set(), []
    for s in strategies:
        if s.label not in seen:
            seen.add(s.label)
            out.append(s)
    return out


class SignalBook:
    def __init__(self, strategies: list[Strategy], histories: dict[str, pd.DataFrame], timeframe: str):
        self.strategies = unique_strategies(strategies)
        self.timeframe = timeframe
        self.histories = histories
        self.signals: dict[str, pd.DataFrame] = {}
        self.regimes: dict[str, pd.DataFrame] = {}
        for asset, df in histories.items():
            cols = {}
            n = np.arange(1, len(df) + 1)
            for s in self.strategies:
                v = s.signals(df).to_numpy().copy()
                v[n < s.warmup] = 0.0  # same rule as Strategy.latest()
                cols[s.label] = v
            self.signals[asset] = pd.DataFrame(cols, index=df.index)
            self.regimes[asset] = regime_series(df["close"])

    @property
    def affinities(self) -> dict[str, dict[str, float]]:
        return {s.label: s.regime_affinity for s in self.strategies}

    def row(self, asset: str, ts) -> dict[str, float]:
        return self.signals[asset].loc[ts].to_dict()

    def regime(self, asset: str, ts) -> dict:
        return self.regimes[asset].loc[ts].to_dict()

    def agent_signals(self, asset: str, ts) -> list[AgentSignal]:
        row = self.signals[asset].loc[ts]
        regime = self.regimes[asset].loc[ts, "regime"]
        return [AgentSignal(strategy_id=s.label, timestamp=str(ts), asset=asset, signal=float(row[s.label]),
                            time_horizon=self.timeframe, market_regime=regime,
                            reason=s.describe(float(row[s.label]))) for s in self.strategies]
