"""SolanaBroker: lets the execution agent trade a base/quote pair (default SOL/USDC)
through Jupiter.

Modes
  * ``dry_run`` — simulated ledger, but every rebalance requests a REAL Jupiter quote,
    so you see true execution prices, routes and price impact. Nothing is signed.
  * ``live``    — reads real wallet balances, signs and sends the swap, waits for
    confirmation.

Safety rails (both modes): per-trade cap, position cap, minimum trade size, max price
impact, max deviation from the reference price, and a SOL gas reserve that is never sold.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

from ..execution.brokers import Broker
from .jupiter import Jupiter, sign_transaction
from .rpc import SolanaRPC
from .tokens import SOL_MINT, USDC_MINT

log = logging.getLogger(__name__)


@dataclass
class SolanaLimits:
    base_mint: str = SOL_MINT
    quote_mint: str = USDC_MINT
    slippage_bps: int = 50
    max_trade_usd: float = 100.0
    max_position_usd: float = 1_000.0
    min_trade_usd: float = 5.0
    max_price_impact_pct: float = 0.5
    max_price_deviation_bps: float = 300.0
    gas_reserve_sol: float = 0.05
    max_priority_lamports: int = 1_000_000


class TradeRejected(Exception):
    pass


class SolanaBroker(Broker):
    def __init__(self, limits: SolanaLimits, mode: str = "dry_run", initial_cash: float = 1_000.0,
                 keypair: Any | None = None, rpc: SolanaRPC | None = None,
                 jupiter: Jupiter | None = None):
        if mode not in ("dry_run", "live"):
            raise ValueError("mode must be 'dry_run' or 'live'")
        if mode == "live" and keypair is None:
            raise ValueError("live mode requires a keypair")
        self.limits = limits
        self.mode = mode
        self.keypair = keypair
        self.owner = str(keypair.pubkey()) if keypair is not None else None
        self.rpc = rpc or SolanaRPC()
        self.jupiter = jupiter or Jupiter()
        self.base_dec = self.rpc.decimals(limits.base_mint)
        self.quote_dec = self.rpc.decimals(limits.quote_mint)
        # simulated ledger (dry run)
        self._cash = initial_cash
        self._units = 0.0
        self._cache: tuple[float, float, float] | None = None  # (time, base, quote)
        self.trades = 0
        self.rejections: list[str] = []

    # ---- balances -------------------------------------------------------------------
    def _balances(self) -> tuple[float, float]:
        if self.mode == "dry_run":
            return self._units, self._cash
        if self._cache and time.time() - self._cache[0] < 5:
            return self._cache[1], self._cache[2]
        base = self.rpc.token_balance(self.owner, self.limits.base_mint)
        if self.limits.base_mint == SOL_MINT:
            base = max(0.0, base - self.limits.gas_reserve_sol)
        quote = self.rpc.token_balance(self.owner, self.limits.quote_mint)
        self._cache = (time.time(), base, quote)
        return base, quote

    @property
    def position(self) -> float:  # type: ignore[override]
        return self._balances()[0]

    def equity(self, price: float) -> float:
        base, quote = self._balances()
        return quote + base * price

    # ---- trading --------------------------------------------------------------------
    def plan(self, target_units: float, price: float) -> tuple[str, int] | None:
        """Translate a target into (side, raw input amount) after applying the limits."""
        lim = self.limits
        base, quote = self._balances()
        target_units = max(0.0, min(target_units, lim.max_position_usd / price))
        delta = target_units - base
        notional = min(abs(delta) * price, lim.max_trade_usd)
        if delta > 0:
            notional = min(notional, quote)
        else:
            notional = min(notional, base * price)
        if notional < lim.min_trade_usd:
            return None
        if delta > 0:
            return "buy", int(notional * 10 ** self.quote_dec)
        return "sell", int(notional / price * 10 ** self.base_dec)

    def rebalance(self, target_units: float, price: float) -> dict[str, Any] | None:
        plan = self.plan(target_units, price)
        if plan is None:
            return None
        side, amount = plan
        lim = self.limits
        in_mint, out_mint = ((lim.quote_mint, lim.base_mint) if side == "buy"
                             else (lim.base_mint, lim.quote_mint))
        try:
            quote = self.jupiter.quote(in_mint, out_mint, amount, lim.slippage_bps)
            base_amt, quote_amt = ((quote.out_amount / 10 ** self.base_dec, quote.in_amount / 10 ** self.quote_dec)
                                   if side == "buy" else
                                   (quote.in_amount / 10 ** self.base_dec, quote.out_amount / 10 ** self.quote_dec))
            exec_price = quote_amt / base_amt
            deviation = abs(exec_price / price - 1) * 1e4
            if quote.price_impact_pct > lim.max_price_impact_pct:
                raise TradeRejected(f"price impact {quote.price_impact_pct:.2f}% > {lim.max_price_impact_pct}%")
            if deviation > lim.max_price_deviation_bps:
                raise TradeRejected(f"quote price {exec_price:.4f} deviates {deviation:.0f} bps from {price:.4f}")
        except TradeRejected as exc:
            self.rejections.append(str(exc))
            log.warning("trade rejected: %s", exc)
            return None

        fill = {"side": side, "qty": base_amt, "price": exec_price, "notional": quote_amt,
                "price_impact_pct": quote.price_impact_pct, "route": quote.route, "mode": self.mode}
        if self.mode == "dry_run":
            if side == "buy":
                self._cash -= quote_amt
                self._units += base_amt
            else:
                self._cash += quote_amt
                self._units -= base_amt
        else:
            tx = self.jupiter.swap_transaction(quote, self.owner, lim.max_priority_lamports)
            signature = self.rpc.send_raw(sign_transaction(tx, self.keypair))
            log.info("sent %s swap %s", side, signature)
            self.rpc.wait_for_confirmation(signature)
            self._cache = None
            fill["signature"] = signature
        self.trades += 1
        log.info("%s %s %.6f @ %.4f (%.2f USD) via %s", self.mode, side, base_amt, exec_price,
                 quote_amt, "+".join(quote.route))
        return fill
