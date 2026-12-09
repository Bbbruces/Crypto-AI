"""SM1.3 position polling: clearinghouseState -> account_snapshots + raw_positions (main dex).

``fetched_at_ms`` is our clock just before the request (point-in-time knowledge);
``exchange_time_ms`` is the response's ``time``. A coin that was open in the trader's previous
successful poll and is absent now gets an explicit ``szi '0'`` row, so closes are observable in
the raw table without diffing JSON.
"""

from __future__ import annotations

import json

from ..hyperliquid.client import ApiError, InfoClient
from ..store import SmartMoneyStore
from .common import to_float

DEX = ""  # main dex only; HIP-3 dexes are out of SM1 scope


def previous_open_coins(store: SmartMoneyStore, address: str) -> set[str]:
    rows = store.db.execute(
        "SELECT coin, szi FROM raw_positions WHERE address=? AND dex=? AND fetched_at_ms ="
        " (SELECT MAX(fetched_at_ms) FROM raw_positions WHERE address=? AND dex=?)",
        (address, DEX, address, DEX)).fetchall()
    return {coin for coin, szi in rows if (to_float(szi) or 0.0) != 0.0}


def poll_positions(client: InfoClient, store: SmartMoneyStore, address: str) -> dict:
    address = address.lower()
    fetched = client.now_ms()
    state, rid = client.info({"type": "clearinghouseState", "user": address})
    if not isinstance(state, dict) or not isinstance(state.get("assetPositions"), list):
        raise ApiError("clearinghouseState: unexpected payload", 200, rid)
    ms = state.get("marginSummary") or {}
    ex_time = state.get("time")
    prev = previous_open_coins(store, address)
    rows = []
    for ap in state["assetPositions"]:
        p = ap.get("position") or {}
        lev = p.get("leverage") or {}
        rows.append((address, fetched, ex_time, DEX, p["coin"], str(p["szi"]), p.get("entryPx"),
                     p.get("positionValue"), p.get("unrealizedPnl"), lev.get("type"),
                     None if lev.get("value") is None else str(lev.get("value")), p.get("liquidationPx"),
                     p.get("marginUsed"),
                     None if p.get("cumFunding") is None else json.dumps(p["cumFunding"], sort_keys=True), rid))
    now_coins = {r[4] for r in rows}
    closed = sorted(prev - now_coins)
    for coin in closed:
        rows.append((address, fetched, ex_time, DEX, coin, "0", None, None, None, None, None, None, None, None, rid))
    with store.tx() as db:
        db.execute("INSERT OR IGNORE INTO account_snapshots VALUES (?,?,?,?,?,?,?,?)",
                   (address, fetched, DEX, ms.get("accountValue"), ms.get("totalNtlPos"),
                    ms.get("totalMarginUsed"), state.get("withdrawable"), rid))
        db.executemany("INSERT OR IGNORE INTO raw_positions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    return {"open": len(now_coins), "closed": closed, "fetched_at_ms": fetched}
