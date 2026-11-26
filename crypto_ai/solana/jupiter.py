"""Jupiter swap aggregator (routes across all major Solana DEXes)."""

from __future__ import annotations

import base64
import urllib.parse
from dataclasses import dataclass
from typing import Any

from .http import request_json

JUPITER_API = "https://lite-api.jup.ag/swap/v1"


@dataclass
class Quote:
    input_mint: str
    output_mint: str
    in_amount: int       # raw units
    out_amount: int      # raw units, expected
    min_out_amount: int  # raw units, after slippage tolerance
    price_impact_pct: float
    route: list[str]
    raw: dict[str, Any]


class Jupiter:
    def __init__(self, api: str = JUPITER_API):
        self.api = api

    def quote(self, input_mint: str, output_mint: str, amount: int, slippage_bps: int = 50) -> Quote:
        params = urllib.parse.urlencode({"inputMint": input_mint, "outputMint": output_mint,
                                         "amount": int(amount), "slippageBps": int(slippage_bps),
                                         "restrictIntermediateTokens": "true"})
        q = request_json(f"{self.api}/quote?{params}")
        if "error" in q:
            raise RuntimeError(f"Jupiter quote error: {q['error']}")
        return Quote(input_mint, output_mint, int(q["inAmount"]), int(q["outAmount"]),
                     int(q["otherAmountThreshold"]), float(q.get("priceImpactPct") or 0.0) * 100,
                     [r["swapInfo"].get("label", "?") for r in q.get("routePlan", [])], q)

    def swap_transaction(self, quote: Quote, user_pubkey: str, max_priority_lamports: int = 1_000_000) -> bytes:
        body = {
            "quoteResponse": quote.raw,
            "userPublicKey": user_pubkey,
            "wrapAndUnwrapSol": True,
            "dynamicComputeUnitLimit": True,
            "dynamicSlippage": False,
            "prioritizationFeeLamports": {"priorityLevelWithMaxLamports": {
                "maxLamports": int(max_priority_lamports), "priorityLevel": "high"}},
        }
        resp = request_json(f"{self.api}/swap", body)
        if "swapTransaction" not in resp:
            raise RuntimeError(f"Jupiter swap error: {resp}")
        return base64.b64decode(resp["swapTransaction"])


def sign_transaction(tx_bytes: bytes, keypair) -> str:
    """Sign a Jupiter versioned transaction; returns base64 ready for sendTransaction."""
    from solders.transaction import VersionedTransaction

    tx = VersionedTransaction.from_bytes(tx_bytes)
    signed = VersionedTransaction(tx.message, [keypair])
    return base64.b64encode(bytes(signed)).decode()
