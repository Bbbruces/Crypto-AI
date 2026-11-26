"""Regime agent: classifies the market as trend / range / high_vol. Topic flow: bar -> regime."""

from __future__ import annotations

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from .base import Agent, Message, MessageBus


class RegimeAgent(Agent):
    name = "regime"
    subscribes = ("bar",)

    def __init__(self, bus: MessageBus, er_window: int = 96, vol_window: int = 48,
                 vol_lookback: int = 300, trend_er: float = 0.30, high_vol_pct: float = 0.85):
        self.er_window = er_window
        self.vol_window = vol_window
        self.vol_lookback = vol_lookback
        self.trend_er = trend_er
        self.high_vol_pct = high_vol_pct
        super().__init__(bus)

    def handle(self, msg: Message) -> None:
        close = msg.payload["history"]["close"].to_numpy()[-max(self.vol_lookback, self.er_window) - 1:]
        if len(close) <= self.er_window + self.vol_window:
            self.emit("regime", {"regime": "range", "efficiency": 0.0, "vol_percentile": 0.5}, msg.timestamp)
            return
        # Kaufman efficiency ratio: |net move| / path length — near 1 = clean trend
        window = close[-self.er_window - 1:]
        er = abs(window[-1] - window[0]) / (np.abs(np.diff(window)).sum() + 1e-12)
        rets = np.diff(np.log(close))
        rolling_vol = sliding_window_view(rets, self.vol_window).std(axis=1)
        pct = float((rolling_vol < rolling_vol[-1]).mean())
        if pct >= self.high_vol_pct:
            regime = "high_vol"
        elif er >= self.trend_er:
            regime = "trend"
        else:
            regime = "range"
        self.emit("regime", {"regime": regime, "efficiency": float(er), "vol_percentile": pct}, msg.timestamp)
