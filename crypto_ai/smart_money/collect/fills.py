"""SM1.3 fills: resumable backfill + incremental sync and measured coverage.

One cursor per trader (``collect_state`` job ``fills``): the first sync starts at
``collect.fills_backfill_start_ms`` (default 0, i.e. the oldest retrievable fill) and every later
slice continues from the newest synced fill time (inclusive; duplicates are ignored by the
primary key). Backfill and incremental are therefore the same operation; ``slice_pages`` bounds
the work per call so the runner can poll positions in between.

Coverage (``fill_coverage``) is written after every sync and is complete=1 ONLY when all hold:
the sync has caught up (last page short), no stalled millisecond was skipped, the backfill
started at or before the account start, and the oldest stored fill is within
``collect.coverage_tolerance_days`` of the account start (from the latest screen snapshot).
Hyperliquid only serves a capped number of recent fills, so for active accounts the oldest
retrievable fill is far after the account start and coverage is ``history_cap``.
"""

from __future__ import annotations

from ..config import SmartMoneyConfig
from ..hyperliquid.client import InfoClient, fill_key
from ..store import SmartMoneyStore
from .common import DAY_MS, get_state, latest_snapshot, page_forward, set_state

JOB = "fills"


def sync_fills(client: InfoClient, store: SmartMoneyStore, cfg: SmartMoneyConfig, address: str,
               max_pages: int | None = None) -> dict:
    address = address.lower()
    state = get_state(store, JOB, address)
    if state is None:
        start = cfg.collect.fills_backfill_start_ms
        info = {"backfill_start_ms": start, "gaps": [], "caught_up": False}
    else:
        start, info = state
    new = 0

    def on_page(items, fetched, rid):
        nonlocal new
        new += store.add_fills(address, items, fetched, rid)

    res = page_forward(client, {"type": "userFillsByTime", "user": address, "aggregateByTime": False},
                       page_size=cfg.api.page_size["userFillsByTime"], key=fill_key, start_ms=start,
                       max_pages=max_pages or cfg.collect.slice_pages, on_page=on_page)
    info["gaps"] = sorted(set(info.get("gaps", [])) | set(res["gaps"]))
    info["caught_up"] = res["done"]
    now = client.now_ms()
    set_state(store, JOB, address, res["next_start_ms"], info, now)
    cov = write_coverage(store, cfg, address, now)
    return {"done": res["done"], "pages": res["pages"], "new_fills": new, "coverage": cov}


def coverage_status(store: SmartMoneyStore, cfg: SmartMoneyConfig, address: str) -> dict:
    """Compute (not write) the coverage row for ``address`` from stored fills and sync state."""
    address = address.lower()
    oldest, newest, n = store.db.execute(
        "SELECT MIN(time_ms), MAX(time_ms), COUNT(*) FROM raw_fills WHERE address=?", (address,)).fetchone()
    screen = latest_snapshot(store, address, "screen") or {}
    start_ms = screen.get("account_start_ms")
    state = get_state(store, JOB, address)
    info = state[1] if state else {}
    tol = cfg.collect.coverage_tolerance_days * DAY_MS
    if state is None:
        reason = "not_synced"
    elif not info.get("caught_up"):
        reason = "in_progress"
    elif info.get("gaps"):
        reason = "stalled"
    elif start_ms is None:
        reason = "no_account_start"
    elif info.get("backfill_start_ms", 0) > start_ms:
        reason = "backfill_started_after_account_start"
    elif n == 0:
        reason = "no_fills"
    elif oldest - start_ms > tol:
        reason = "high_frequency" if screen.get("high_frequency") else "history_cap"
    else:
        reason = "complete"
    return {"address": address, "oldest_fill_ms": oldest, "newest_fill_ms": newest, "n_fills": n,
            "account_start_ms": start_ms, "complete": int(reason == "complete"), "reason": reason}


def write_coverage(store: SmartMoneyStore, cfg: SmartMoneyConfig, address: str, now: int) -> dict:
    c = coverage_status(store, cfg, address)
    with store.tx() as db:
        db.execute("INSERT OR REPLACE INTO fill_coverage VALUES (?,?,?,?,?,?,?,?)",
                   (c["address"], now, c["oldest_fill_ms"], c["newest_fill_ms"], c["n_fills"],
                    c["account_start_ms"], c["complete"], c["reason"]))
    return c
