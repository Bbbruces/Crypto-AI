"""SM1.2 candidate seed from the (unofficial) Hyperliquid leaderboard.

The leaderboard only seeds candidates. Selection is explicit and configurable: rank by the pnl of
one window (``discovery.rank_window``) after a minimum account value and minimum pnl filter, keep
the top ``max_candidates``. Volume is never used: the highest-volume accounts are market makers.
Every selected candidate gets a ``trader_snapshots`` row (source ``leaderboard``) that records
the rule and its parameters next to the row's own numbers (kept as the strings received).
"""

from __future__ import annotations

import json
import logging

from ..collect.common import to_float
from ..config import SmartMoneyConfig
from ..hyperliquid.client import ApiError, InfoClient
from ..store import SmartMoneyStore

log = logging.getLogger(__name__)

WINDOWS = ("day", "week", "month", "allTime")


def parse_rows(payload: dict) -> list[dict]:
    """Leaderboard payload -> list of {address, account_value, display_name, prize, windows}."""
    if not isinstance(payload, dict) or not isinstance(payload.get("leaderboardRows"), list):
        raise ApiError("leaderboard: missing leaderboardRows")
    rows = []
    for r in payload["leaderboardRows"]:
        addr = (r.get("ethAddress") or "").lower()
        if not addr.startswith("0x"):
            continue
        windows = {}
        for item in r.get("windowPerformances") or []:
            if isinstance(item, (list, tuple)) and len(item) == 2 and isinstance(item[1], dict):
                windows[item[0]] = item[1]
        rows.append({"address": addr, "account_value": r.get("accountValue"), "display_name": r.get("displayName"),
                     "prize": r.get("prize"), "windows": windows})
    return rows


def selection_rule(cfg: SmartMoneyConfig) -> dict:
    d = cfg.discovery
    if d.rank_window not in WINDOWS:
        raise ValueError(f"discovery.rank_window must be one of {WINDOWS}, got {d.rank_window!r}")
    return {"name": "top_pnl", "rank_window": d.rank_window, "min_account_value": d.min_account_value,
            "min_rank_pnl": d.min_rank_pnl, "max_candidates": d.max_candidates}


def select_candidates(rows: list[dict], rule: dict) -> list[dict]:
    """Filter by account value and window pnl, rank by window pnl (desc), keep the top N.

    Ties are broken by address so the selection is deterministic. Returns rows with ``rank``.
    """
    scored = []
    for r in rows:
        av = to_float(r["account_value"])
        pnl = to_float((r["windows"].get(rule["rank_window"]) or {}).get("pnl"))
        if av is None or pnl is None or av < rule["min_account_value"] or pnl <= rule["min_rank_pnl"]:
            continue
        scored.append((-pnl, r["address"], r))
    scored.sort(key=lambda x: (x[0], x[1]))
    out = []
    for i, (_, _, r) in enumerate(scored[: rule["max_candidates"]], start=1):
        out.append(dict(r, rank=i))
    return out


def discover(client: InfoClient, store: SmartMoneyStore, cfg: SmartMoneyConfig) -> dict:
    """Fetch (archived) leaderboard, select candidates, write snapshots and traders."""
    rule = selection_rule(cfg)
    fetched = client.now_ms()
    payload, rid = client.get(cfg.api.leaderboard_url, endpoint="leaderboard")
    rows = parse_rows(payload)
    selected = select_candidates(rows, rule)
    with store.tx() as db:
        for r in selected:
            data = {"rank": r["rank"], "rule": rule, "n_rows": len(rows), "account_value": r["account_value"],
                    "display_name": r["display_name"], "prize": r["prize"], "windows": r["windows"]}
            db.execute("INSERT OR IGNORE INTO trader_snapshots VALUES (?,?,?,?,?)",
                       (r["address"], fetched, "leaderboard", json.dumps(data, sort_keys=True), rid))
    new = sum(store.add_trader(r["address"], "leaderboard", fetched) for r in selected)
    log.info("leaderboard: %d rows, %d selected (%d new traders)", len(rows), len(selected), new)
    return {"rows": len(rows), "selected": len(selected), "new_traders": new, "fetched_at_ms": fetched,
            "response_id": rid, "addresses": [r["address"] for r in selected]}


def latest_candidates(store: SmartMoneyStore) -> list[tuple[str, int]]:
    """(address, rank) of the newest leaderboard selection, plus manual traders (rank None)."""
    row = store.db.execute("SELECT MAX(fetched_at_ms) FROM trader_snapshots WHERE source='leaderboard'").fetchone()
    out: list[tuple[str, int | None]] = []
    if row and row[0] is not None:
        for addr, data in store.db.execute("SELECT address, data_json FROM trader_snapshots"
                                           " WHERE source='leaderboard' AND fetched_at_ms=?", (row[0],)):
            out.append((addr, json.loads(data).get("rank")))
        out.sort(key=lambda x: (x[1] if x[1] is not None else 10**9, x[0]))
    known = {a for a, _ in out}
    for (addr,) in store.db.execute("SELECT address FROM traders WHERE source='manual' ORDER BY address"):
        if addr not in known:
            out.append((addr, None))
    return out
