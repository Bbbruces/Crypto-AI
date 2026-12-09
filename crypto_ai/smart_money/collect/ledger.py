"""SM1.3 non-funding ledger updates (deposits, withdrawals, transfers ...) per trader, incremental.

Each sync continues from the newest stored ``time_ms`` (inclusive; INSERT OR IGNORE keeps the
first fetch time and response id of every row).
"""

from __future__ import annotations

import json

from ..config import SmartMoneyConfig
from ..hyperliquid.client import InfoClient, ledger_key
from ..store import SmartMoneyStore
from .common import max_time, page_forward


def sync_ledger(client: InfoClient, store: SmartMoneyStore, cfg: SmartMoneyConfig, address: str,
                max_pages: int | None = None) -> dict:
    address = address.lower()
    # first sync starts collect.account_history_backfill_days back, not at 0: vault/treasury-like accounts
    # have hundreds of thousands of ledger rows (smoke test 9 Dec 2026)
    floor = client.now_ms() - cfg.collect.account_history_backfill_days * 86_400_000
    start = max_time(store, "ledger_updates", "address=?", (address,)) or floor
    new = 0

    def on_page(items, fetched, rid):
        nonlocal new
        rows = []
        for x in items:
            delta = x.get("delta") or {}
            rows.append((address, x["time"], x.get("hash"), delta.get("type"), json.dumps(delta, sort_keys=True),
                         fetched, rid))
        with store.tx() as db:
            before = db.total_changes
            db.executemany("INSERT OR IGNORE INTO ledger_updates VALUES (?,?,?,?,?,?,?)", rows)
            new += db.total_changes - before

    res = page_forward(client, {"type": "userNonFundingLedgerUpdates", "user": address},
                       page_size=cfg.api.page_size["userNonFundingLedgerUpdates"], key=ledger_key, start_ms=start,
                       max_pages=max_pages or cfg.collect.slice_pages, on_page=on_page)
    return {"done": res["done"], "pages": res["pages"], "new": new, "gaps": res["gaps"]}
