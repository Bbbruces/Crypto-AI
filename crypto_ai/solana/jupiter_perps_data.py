"""Read-only collector for Jupiter Perps on-chain state (custody accounts).

Strictly read-only: it only issues ``getAccountInfo`` / ``getProgramAccounts`` JSON-RPC calls. No
wallet, no keys, no signing. The account layout is NOT hard-coded: it is decoded with the Anchor IDL
that the program itself publishes on-chain (``anchor:idl`` account), so a layout change shows up as a
decode error instead of silently wrong numbers.

What it gives the simulation (provenance "jupiter_onchain"):
* per custody (SOL / ETH / BTC / USDC / USDT): utilisation = locked / owned, the jump-rate borrow
  parameters and the borrow rate implied by them, the on-chain ``hourlyFundingDbps``,
  maxPositionSizeUsd, open/close fee bps, the trade-impact scalar and the maintenance margin.
* ``append_snapshot`` writes one JSON line per custody to a local file; run it hourly to build the
  history of real Jupiter borrow rates that ``BorrowSchedule`` can replay later. Until that history
  exists, backtests use a constant borrow rate and are labelled as an approximation.
"""

from __future__ import annotations

import base64
import hashlib
import json
import struct
import time
import zlib
from pathlib import Path
from typing import Any

from .rpc import SolanaRPC

PROGRAM_ID = "PERPHjGBqRHArX4DySjwM6UJHiR3sWAatqfdBS2qQJu"
KNOWN_MINTS = {
    "So11111111111111111111111111111111111111112": "SOL",
    "7vfCXTUXx5WJV5JADk17DUJ4ksgau7utNKj4b963voxs": "ETH",
    "3NZ9JMVBmGAqocybic2c7LQCJScmgsAZ6vQqTDzcqmJh": "BTC",
    "JuprjznTrTSp2UFa3ZBUFgwdAmtZCq4MQCwysN55USD": "JUPUSD",
    "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v": "USDC",
    "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB": "USDT",
}

_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def b58encode(data: bytes) -> str:
    n = int.from_bytes(data, "big")
    out = ""
    while n:
        n, r = divmod(n, 58)
        out = _B58[r] + out
    return "1" * (len(data) - len(data.lstrip(b"\0"))) + out


def account_discriminator(name: str) -> bytes:
    return hashlib.sha256(f"account:{name}".encode()).digest()[:8]


# ---- Borsh decoding driven by the IDL -------------------------------------------------------------
_PRIM = {"u8": ("<B", 1), "i8": ("<b", 1), "u16": ("<H", 2), "i16": ("<h", 2), "u32": ("<I", 4),
         "i32": ("<i", 4), "u64": ("<Q", 8), "i64": ("<q", 8), "f32": ("<f", 4), "f64": ("<d", 8)}


class IdlDecoder:
    def __init__(self, idl: dict[str, Any]):
        self.types = {t["name"]: t["type"] for t in idl.get("types", [])}
        self.accounts = {a["name"]: a["type"] for a in idl.get("accounts", [])}

    def _read(self, ty: Any, buf: bytes, off: int) -> tuple[Any, int]:
        if isinstance(ty, str):
            if ty in _PRIM:
                fmt, n = _PRIM[ty]
                return struct.unpack_from(fmt, buf, off)[0], off + n
            if ty == "bool":
                return buf[off] != 0, off + 1
            if ty in ("u128", "i128"):
                return int.from_bytes(buf[off:off + 16], "little", signed=ty == "i128"), off + 16
            if ty == "publicKey":
                return b58encode(buf[off:off + 32]), off + 32
            if ty in ("string", "bytes"):
                n = struct.unpack_from("<I", buf, off)[0]
                raw = buf[off + 4:off + 4 + n]
                return (raw.decode() if ty == "string" else raw), off + 4 + n
            raise ValueError(f"unsupported IDL type {ty}")
        if "defined" in ty:
            return self._read_def(self.types[ty["defined"]], buf, off)
        if "array" in ty:
            inner, n = ty["array"]
            out = []
            for _ in range(n):
                v, off = self._read(inner, buf, off)
                out.append(v)
            return out, off
        if "vec" in ty:
            n = struct.unpack_from("<I", buf, off)[0]
            off += 4
            out = []
            for _ in range(n):
                v, off = self._read(ty["vec"], buf, off)
                out.append(v)
            return out, off
        if "option" in ty:
            if buf[off] == 0:
                return None, off + 1
            return self._read(ty["option"], buf, off + 1)
        raise ValueError(f"unsupported IDL type {ty}")

    def _read_def(self, td: dict[str, Any], buf: bytes, off: int) -> tuple[Any, int]:
        if td["kind"] == "struct":
            out = {}
            for f in td["fields"]:
                out[f["name"]], off = self._read(f["type"], buf, off)
            return out, off
        if td["kind"] == "enum":
            idx = buf[off]
            off += 1
            var = td["variants"][idx]
            if var.get("fields"):
                vals = {}
                for i, f in enumerate(var["fields"]):
                    fty = f["type"] if isinstance(f, dict) and "type" in f else f
                    key = f["name"] if isinstance(f, dict) and "name" in f else str(i)
                    vals[key], off = self._read(fty, buf, off)
                return {var["name"]: vals}, off
            return var["name"], off
        raise ValueError(f"unsupported kind {td['kind']}")

    def decode_account(self, name: str, data: bytes) -> dict[str, Any]:
        if data[:8] != account_discriminator(name):
            raise ValueError(f"account discriminator does not match {name}")
        out, _ = self._read_def(self.accounts[name], data, 8)
        return out


# ---- on-chain IDL + custody fetch ----------------------------------------------------------------
def idl_address(program_id: str = PROGRAM_ID) -> str:
    from solders.pubkey import Pubkey  # only needed here; the decoder itself is dependency free
    prog = Pubkey.from_string(program_id)
    base, _ = Pubkey.find_program_address([], prog)
    return str(Pubkey.create_with_seed(base, "anchor:idl", prog))


def parse_idl_account(raw: bytes) -> dict[str, Any]:
    """Anchor IDL account: 8 discriminator + 32 authority + u32 length + zlib(json)."""
    n = int.from_bytes(raw[40:44], "little")
    return json.loads(zlib.decompress(raw[44:44 + n]))


def fetch_idl(rpc: SolanaRPC, program_id: str = PROGRAM_ID) -> dict[str, Any]:
    v = rpc.call("getAccountInfo", [idl_address(program_id), {"encoding": "base64"}])["value"]
    if v is None:
        raise RuntimeError("Jupiter Perps IDL account not found")
    return parse_idl_account(base64.b64decode(v["data"][0]))


def fetch_custodies(rpc: SolanaRPC, idl: dict[str, Any], program_id: str = PROGRAM_ID) -> list[dict[str, Any]]:
    dec = IdlDecoder(idl)
    disc = b58encode(account_discriminator("Custody"))
    res = rpc.call("getProgramAccounts", [program_id, {"encoding": "base64",
                                                       "filters": [{"memcmp": {"offset": 0, "bytes": disc}}]}])
    out = []
    for acc in res:
        c = dec.decode_account("Custody", base64.b64decode(acc["account"]["data"][0]))
        c["_address"] = acc["pubkey"]
        out.append(c)
    return out


# ---- formulas (Jupiter docs, "Borrow fees" / jump-rate model) --------------------------------------
def jump_rate_bps(utilisation: float, min_bps: float, target_bps: float, max_bps: float, target_util: float) -> float:
    """Piecewise-linear annual borrow rate: min -> target up to the target utilisation, then
    target -> max between the target utilisation and 100%."""
    u = min(max(utilisation, 0.0), 1.0)
    if u <= target_util:
        return min_bps + (target_bps - min_bps) * (u / target_util if target_util > 0 else 1.0)
    return target_bps + (max_bps - target_bps) * (u - target_util) / (1 - target_util)


def summarise_custody(c: dict[str, Any]) -> dict[str, Any]:
    """Human-unit summary. Raw unit conventions, verified against live data on 28-11-2026:
    * targetUtilizationRate is scaled 1e9 (800_000_000 = 80%); the rate fields are annual bps
    * fundingRateState.cumulativeInterestRate is scaled 1e9 (1e9 = 100%); its time derivative is
      the realised borrow rate. For SOL/ETH/BTC it matched the jump-rate model within ~0.2%-pt;
      for USDC (borrowed by shorts) the measured rate was higher than the model -> always prefer
      the measured rate from two snapshots (``realised_borrow_rates``)
    * hourlyFundingDbps reads 0 on all custodies (unused field)
    * sizes in USD with 6 decimals; tradeImpactFeeScalar / 1e10 = USD of size per bp of impact
    * pricing.maxLeverage scaled 1e4 (5_000_000 = 500x); maintenance margin = 1 / maxLeverage
    * borrowLendParameters.* belong to the separate borrow/lend product, not to perps positions"""
    a = c["assets"]
    jr = c["jumpRateState"]
    util = a["locked"] / a["owned"] if a["owned"] else 0.0
    tu = jr["targetUtilizationRate"] / 1e9
    model_bps = jump_rate_bps(util, jr["minRateBps"], jr["targetRateBps"], jr["maxRateBps"], tu)
    return {
        "custody": c["_address"],
        "asset": KNOWN_MINTS.get(c["mint"], c["mint"]),
        "is_stable": c["isStable"],
        "utilisation": util,
        "jump_rate": {"min_bps": jr["minRateBps"], "target_bps": jr["targetRateBps"],
                      "max_bps": jr["maxRateBps"], "target_util": tu},
        "borrow_rate_annual_model": model_bps / 1e4,
        "cumulative_interest_rate": c["fundingRateState"]["cumulativeInterestRate"],
        "cumulative_last_update": c["fundingRateState"]["lastUpdate"],
        "max_position_size_usd": c["maxPositionSizeUsd"] / 1e6,
        "open_fee_bps": c["increasePositionBps"],
        "close_fee_bps": c["decreasePositionBps"],
        "impact_usd_per_bp": c["pricing"]["tradeImpactFeeScalar"] / 1e10,
        "max_leverage": c["pricing"]["maxLeverage"] / 1e4,
        "additive_impact": {"fee_factor": c["priceImpactBuffer"]["feeFactor"],
                            "exponent": c["priceImpactBuffer"]["exponent"],
                            "threshold_usd": c["priceImpactBuffer"]["deltaImbalanceThresholdDecimal"] / 1e6,
                            "max_fee_bps": c["priceImpactBuffer"]["maxFeeBps"]},
        "global_short_usd": a["globalShortSizes"] / 1e6,
        "guaranteed_usd": a["guaranteedUsd"] / 1e6,
    }


def realised_borrow_rates(earlier: list[dict[str, Any]], later: list[dict[str, Any]]) -> dict[str, float]:
    """Annual borrow rate per asset from the change in cumulativeInterestRate between two snapshots."""
    prev = {r["custody"]: r for r in earlier}
    out = {}
    for r in later:
        p = prev.get(r["custody"])
        if p is None:
            continue
        dt = r["cumulative_last_update"] - p["cumulative_last_update"]
        if dt > 0:
            d = r["cumulative_interest_rate"] - p["cumulative_interest_rate"]
            out[r["asset"]] = d / 1e9 * 365 * 86400 / dt
    return out


def snapshot(rpc: SolanaRPC | None = None) -> list[dict[str, Any]]:
    rpc = rpc or SolanaRPC()
    idl = fetch_idl(rpc)
    ts = int(time.time())
    return [{"ts": ts, "source": "jupiter_onchain", "idl_version": idl.get("version"), **summarise_custody(c)}
            for c in fetch_custodies(rpc, idl)]


def append_snapshot(path: str | Path = "data/jupiter_perps/custody_snapshots.jsonl", rpc: SolanaRPC | None = None) -> int:
    rows = snapshot(rpc)
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    return len(rows)


if __name__ == "__main__":  # python -m crypto_ai.solana.jupiter_perps_data
    for row in snapshot():
        print(json.dumps(row, indent=1))
