"""Risk agent (bus adapter around core.RiskManager). Topic flow: allocation (+ advice) -> target."""

from __future__ import annotations

from ..core.risk import RiskManager
from .base import Agent, Message, MessageBus

_ASSET = "_"


class RiskAgent(Agent):
    name = "risk"
    subscribes = ("allocation",)

    def __init__(self, bus: MessageBus, bars_per_year: int, target_annual_vol: float = 0.4,
                 max_leverage: float = 1.0, allow_short: bool = False, max_drawdown: float = 0.25,
                 cooldown_bars: int = 48, vol_halflife: int = 48, high_vol_haircut: float = 0.5):
        self.manager = RiskManager(bars_per_year, target_annual_vol, max_leverage, allow_short,
                                   max_drawdown, cooldown_bars, vol_halflife, high_vol_haircut)
        super().__init__(bus)

    def observe(self, bar_return: float, equity: float) -> None:
        self.manager.observe(_ASSET, bar_return)
        self.manager.observe_equity(equity)

    def handle(self, msg: Message) -> None:
        p = msg.payload
        advice = self.bus.collect("advice").get("llm_analyst")
        mult = advice.payload.get("exposure_multiplier") if advice else None
        d = self.manager.decide(str(msg.timestamp), {_ASSET: p["raw_exposure"]}, {_ASSET: p.get("regime")}, mult)
        self.emit("target", {"exposure": d.approved[_ASSET], "realized_vol": d.realized_vol[_ASSET],
                             "drawdown": d.drawdown, "reasons": d.reasons[_ASSET]}, msg.timestamp)
