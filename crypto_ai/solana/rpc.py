"""Minimal Solana JSON-RPC client for what the broker needs."""

from __future__ import annotations

import time
from typing import Any

from .http import request_json
from .tokens import KNOWN_DECIMALS, SOL_MINT

DEFAULT_RPC = "https://api.mainnet-beta.solana.com"


class SolanaRPC:
    def __init__(self, url: str = DEFAULT_RPC):
        self.url = url
        self._id = 0

    def call(self, method: str, params: list[Any] | None = None) -> Any:
        self._id += 1
        resp = request_json(self.url, {"jsonrpc": "2.0", "id": self._id, "method": method,
                                       "params": params or []})
        if "error" in resp:
            raise RuntimeError(f"RPC {method} error: {resp['error']}")
        return resp["result"]

    def sol_balance(self, owner: str) -> float:
        return self.call("getBalance", [owner, {"commitment": "confirmed"}])["value"] / 1e9

    def token_balance(self, owner: str, mint: str) -> float:
        if mint == SOL_MINT:
            return self.sol_balance(owner)
        res = self.call("getTokenAccountsByOwner",
                        [owner, {"mint": mint}, {"encoding": "jsonParsed", "commitment": "confirmed"}])
        return sum(float(acc["account"]["data"]["parsed"]["info"]["tokenAmount"]["uiAmount"] or 0)
                   for acc in res["value"])

    def decimals(self, mint: str) -> int:
        if mint in KNOWN_DECIMALS:
            return KNOWN_DECIMALS[mint]
        return int(self.call("getTokenSupply", [mint])["value"]["decimals"])

    def send_raw(self, tx_base64: str) -> str:
        return self.call("sendTransaction", [tx_base64, {"encoding": "base64", "skipPreflight": False,
                                                          "preflightCommitment": "confirmed",
                                                          "maxRetries": 3}])

    def wait_for_confirmation(self, signature: str, timeout: float = 90.0) -> dict[str, Any]:
        deadline = time.time() + timeout
        while time.time() < deadline:
            status = self.call("getSignatureStatuses", [[signature], {"searchTransactionHistory": False}])["value"][0]
            if status is not None:
                if status.get("err"):
                    raise RuntimeError(f"transaction {signature} failed: {status['err']}")
                if status.get("confirmationStatus") in ("confirmed", "finalized"):
                    return status
            time.sleep(2)
        raise TimeoutError(f"transaction {signature} not confirmed within {timeout:.0f}s")
