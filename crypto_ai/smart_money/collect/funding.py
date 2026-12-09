"""SM1.3 funding payments per trader (userFunding), incremental from the newest stored time."""

from __future__ import annotations

from ..config import SmartMoneyConfig
from ..hyperliquid.client import InfoClient, funding_key
from ..store import SmartMoneyStore
from .common import max_time, page_forward


def sync_funding(client: InfoClient, store: SmartMoneyStore, cfg: SmartMoneyConfig, address: str,
                 max_pages: int | None = None) -> dict:
    address = address.lower()
    # first sync starts collect.account_history_backfill_days back, not at 0: vault/treasury-like accounts
    # have hundreds of thousands of ledger rows (smoke test 9 Dec 2026)
    floor = client.now_ms() - cfg.collect.account_history_backfill_days * 86_400_000
    start = max_time(store, "funding_payments", "address=?", (address,)) or floor
    new = 0

    def on_page(items, fetched, rid):
        nonlocal new
        rows = []
        for x in items:
            d = x.get("delta") or {}
            if not d.get("coin"):
                continue
            n = d.get("nSamples")
            rows.append((address, x["time"], x.get("hash"), d["coin"], d.get("usdc"), d.get("szi"),
                         d.get("fundingRate"), None if n is None else int(n), fetched, rid))
        with store.tx() as db:
            before = db.total_changes
            db.executemany("INSERT OR IGNORE INTO funding_payments VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
            new += db.total_changes - before

    res = page_forward(client, {"type": "userFunding", "user": address},
                       page_size=cfg.api.page_size["userFunding"], key=funding_key, start_ms=start,
                       max_pages=max_pages or cfg.collect.slice_pages, on_page=on_page)
    return {"done": res["done"], "pages": res["pages"], "new": new, "gaps": res["gaps"]}
