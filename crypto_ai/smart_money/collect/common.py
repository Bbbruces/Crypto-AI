"""Shared collector helpers: collector state table, page-by-page time sync, tracked traders.

``collect_state`` is the only mutable table SM1.3 adds. It holds resumable cursors (fill backfill
position, recorded gaps) and the scheduler's last completion time per job. It is bookkeeping, not
data: every value in it can be re-derived by re-running the collectors against the raw archive.
It lives here (not in store/schema.py) so the shared schema stays untouched.
"""

from __future__ import annotations

import json
from typing import Any, Callable

from ..hyperliquid.client import InfoClient, paginate_by_time
from ..store import SmartMoneyStore

DAY_MS = 86_400_000
HOUR_MS = 3_600_000

COLLECT_SCHEMA = """
CREATE TABLE IF NOT EXISTS collect_state (
    job          TEXT NOT NULL,          -- fills | schedule
    key          TEXT NOT NULL,          -- address, or job name for the scheduler
    value_ms     INTEGER,                -- next start time (cursor) or last completion time
    info_json    TEXT,
    updated_ms   INTEGER NOT NULL,
    PRIMARY KEY (job, key)
);
"""


def ensure_collect_schema(store: SmartMoneyStore) -> None:
    store.db.executescript(COLLECT_SCHEMA)


def get_state(store: SmartMoneyStore, job: str, key: str) -> tuple[int | None, dict] | None:
    ensure_collect_schema(store)
    row = store.db.execute("SELECT value_ms, info_json FROM collect_state WHERE job=? AND key=?",
                           (job, key)).fetchone()
    if row is None:
        return None
    return row[0], json.loads(row[1] or "{}")


def set_state(store: SmartMoneyStore, job: str, key: str, value_ms: int | None, info: dict | None,
              now: int) -> None:
    ensure_collect_schema(store)
    with store.tx() as db:
        db.execute("INSERT OR REPLACE INTO collect_state VALUES (?,?,?,?,?)",
                   (job, key, value_ms, json.dumps(info or {}, sort_keys=True), now))


def page_forward(client: InfoClient, body: dict, *, page_size: int, key: Callable[[dict], Any], start_ms: int,
                 max_pages: int, on_page: Callable[[list[dict], int, int | None], None]) -> dict:
    """Sync an oldest-first time endpoint forward from ``start_ms``, one page per request.

    Uses ``paginate_by_time`` one page at a time so every stored item keeps the response id and
    fetch time of the page it came from. A stalled page (more than ``page_size`` items in one
    millisecond) is recorded in ``gaps`` and paging continues 1 ms later, so a sync never loops
    on the same millisecond; the caller must treat ranges with gaps as incomplete.

    Returns ``{"done", "pages", "n_items", "newest_ms", "next_start_ms", "gaps"}``; ``done`` is
    True when the exchange returned a short page (caught up to now).
    """
    start = start_ms
    pages = n_items = 0
    newest = None
    gaps: list[int] = []
    done = False
    while pages < max_pages:
        fetched = client.now_ms()
        res = paginate_by_time(client, body, page_size=page_size, key=key, start_ms=start, max_pages=1)
        pages += 1
        rid = res["response_ids"][-1] if res["response_ids"] else None
        if res["items"]:
            on_page(res["items"], fetched, rid)
            n_items += len(res["items"])
            newest = res["newest_ms"]
        if res["stopped"] == "complete":
            done = True
            if newest is not None:
                start = newest
            break
        if res["stopped"] == "stalled":
            gaps.append(res["newest_ms"])
            start = res["newest_ms"] + 1
        else:  # full page: continue from its last timestamp (inclusive, duplicates are ignored)
            start = res["newest_ms"]
    return {"done": done, "pages": pages, "n_items": n_items, "newest_ms": newest, "next_start_ms": start,
            "gaps": gaps}


def max_time(store: SmartMoneyStore, table: str, where: str, args: tuple) -> int | None:
    """Newest stored time_ms in ``table`` (fixed table names only, never user input)."""
    row = store.db.execute(f"SELECT MAX(time_ms) FROM {table} WHERE {where}", args).fetchone()
    return row[0] if row else None


def latest_snapshot(store: SmartMoneyStore, address: str, source: str) -> dict | None:
    row = store.db.execute("SELECT data_json FROM trader_snapshots WHERE address=? AND source=?"
                           " ORDER BY fetched_at_ms DESC LIMIT 1", (address.lower(), source)).fetchone()
    return json.loads(row[0]) if row else None


def tracked_traders(store: SmartMoneyStore, max_traders: int) -> list[str]:
    """Traders to collect: manual traders first, then screened-eligible ones by leaderboard rank.

    Eligibility comes from each trader's latest ``screen`` snapshot only (data availability).
    """
    manual = [r[0] for r in store.db.execute(
        "SELECT address FROM traders WHERE source='manual' ORDER BY first_seen_ms, address")]
    rows = store.db.execute(
        "SELECT s.address, s.data_json FROM trader_snapshots s WHERE s.source='screen' AND s.fetched_at_ms ="
        " (SELECT MAX(fetched_at_ms) FROM trader_snapshots WHERE address=s.address AND source='screen')").fetchall()
    eligible = []
    for addr, data in rows:
        d = json.loads(data)
        if d.get("eligible"):
            rank = d.get("leaderboard_rank")
            eligible.append((rank if rank is not None else 10**9, addr))
    out = list(manual)
    for _, addr in sorted(eligible):
        if addr not in out:
            out.append(addr)
    return out[:max_traders] if max_traders else out


def to_float(x: Any) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None
