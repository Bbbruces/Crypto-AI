"""Notifier agent: turns important bus events into Discord messages.

Listens to fills, rejected trades, risk events, LLM advice, regime changes and
sends a periodic status summary. Purely an observer: it never affects trading.
"""

from __future__ import annotations

from typing import Any

from .base import Agent, Message, MessageBus

SOLSCAN = "https://solscan.io/tx/"


class NotifierAgent(Agent):
    name = "notifier"
    subscribes = ("fill", "rejected", "target", "advice", "regime", "status", "liquidation")

    def __init__(self, bus: MessageBus, notifier: Any, symbol: str = "",
                 on_regime_change: bool = True, summary_every_bars: int = 6):
        self.notifier = notifier
        self.symbol = symbol
        self.on_regime_change = on_regime_change
        self.summary_every = summary_every_bars
        self._regime: str | None = None
        self._halted = False
        self._bars = 0
        self.active = True  # disabled while the live loop warms up on history
        super().__init__(bus)

    def handle(self, msg: Message) -> None:
        if not self.active:
            return
        getattr(self, f"_on_{msg.topic}")(msg.payload, msg.timestamp)

    def _on_fill(self, p: dict[str, Any], ts) -> None:
        side = p["side"]
        fields = {"Hoeveelheid": f"{p['qty']:.6f}", "Prijs": f"${p['price']:,.4f}"}
        if "notional" in p:
            fields["Waarde"] = f"${p['notional']:,.2f}"
        if p.get("route"):
            fields["Route"] = " → ".join(p["route"])
        if p.get("price_impact_pct") is not None:
            fields["Price impact"] = f"{p['price_impact_pct']:.3f}%"
        mode = p.get("mode", "paper")
        desc = f"[Bekijk transactie]({SOLSCAN}{p['signature']})" if p.get("signature") else f"modus: {mode}"
        icon = "🟢" if side == "buy" else "🔴"
        self.notifier.send(f"{icon} {side.upper()} {self.symbol}", desc, level=side, fields=fields)

    def _on_liquidation(self, p: dict[str, Any], ts) -> None:
        self.notifier.send("💀 LIQUIDATIE", f"Equity {p['equity_before']:,.2f} → {p['equity_after']:,.2f} "
                           f"(notional {p['notional']:,.2f})", level="error", mention=True)

    def _on_rejected(self, p: dict[str, Any], ts) -> None:
        self.notifier.send(f"⚠️ Trade geweigerd ({self.symbol})", p["reason"], level="warning")

    def _on_target(self, p: dict[str, Any], ts) -> None:
        reasons = " ".join(p.get("reasons", []))
        halted = "drawdown" in reasons or "circuit breaker" in reasons
        if halted and not self._halted:
            self.notifier.send("🛑 Circuit breaker: alles naar USDC",
                               f"Drawdown {p.get('drawdown', 0):.1%}. {reasons}", level="error", mention=True)
        elif not halted and self._halted:
            self.notifier.send("✅ Circuit breaker opgeheven", "De bot handelt weer normaal.", level="info")
        self._halted = halted

    def _on_advice(self, p: dict[str, Any], ts) -> None:
        if p.get("stance") in ("reduce", "veto"):
            self.notifier.send(f"🧠 Claude-analist: {p['stance']}", p.get("rationale", ""), level="warning",
                               fields={"Multiplier": f"×{p.get('exposure_multiplier', 1):.2f}"})

    def _on_regime(self, p: dict[str, Any], ts) -> None:
        regime = p["regime"]
        if self.on_regime_change and self._regime is not None and regime != self._regime:
            self.notifier.send(f"🔄 Regime: {self._regime} → {regime}",
                               f"efficiency {p['efficiency']:.2f}, vol-percentiel {p['vol_percentile']:.0%}")
        self._regime = regime

    def _on_status(self, p: dict[str, Any], ts) -> None:
        self._bars += 1
        if self.summary_every and self._bars % self.summary_every == 0:
            self.notifier.send(f"📊 Status {self.symbol}", f"candle {ts}", fields={
                "Equity": f"${p['equity']:,.2f}", "Positie": f"{p['exposure']:.0%}",
                "Doel": f"{p['target']:.0%}", "Prijs": f"${p['price']:,.4f}",
                "Regime": p.get("regime") or "-"})
