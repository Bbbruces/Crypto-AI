"""SM1.3 market data: asset-context snapshots, funding history, closed candles, perpDexs archive.

* ``snapshot_market``: one ``metaAndAssetCtxs`` call -> one market_snapshots row per main-dex coin,
  joining ``universe[i]`` with ``ctx[i]``. Missing values (``midPx``, ``premium``, ``impactPxs``)
  stay NULL; ``impactPxs`` is split into bid/ask.
* ``sync_funding_history``: per coin, incremental from the newest stored time (first run:
  ``collect.funding_history_backfill_days`` back).
* ``sync_candles``: per coin, incremental; only candles whose close time ``T`` is before our fetch
  time are stored, so the still-open candle is never stored as if it were final.
* ``archive_perp_dexs``: the HIP-3 dex list is archived raw only (HIP-3 collection is out of scope).
"""

from __future__ import annotations

from ..config import SmartMoneyConfig
from ..hyperliquid.client import ApiError, InfoClient, funding_history_key
from ..store import SmartMoneyStore
from .common import DAY_MS, max_time, page_forward

DEX = ""
INTERVAL_MS = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "1h": 3_600_000, "4h": 14_400_000,
               "1d": 86_400_000}


def snapshot_market(client: InfoClient, store: SmartMoneyStore) -> dict:
    fetched = client.now_ms()
    data, rid = client.info({"type": "metaAndAssetCtxs"})
    if not (isinstance(data, list) and len(data) == 2 and isinstance(data[0], dict) and isinstance(data[1], list)):
        raise ApiError("metaAndAssetCtxs: unexpected payload", 200, rid)
    universe, ctxs = data[0].get("universe") or [], data[1]
    if len(universe) != len(ctxs):
        raise ApiError(f"metaAndAssetCtxs: {len(universe)} assets but {len(ctxs)} contexts", 200, rid)
    rows = []
    for u, c in zip(universe, ctxs):
        impact = c.get("impactPxs")
        bid, ask = (impact[0], impact[1]) if isinstance(impact, list) and len(impact) == 2 else (None, None)
        rows.append((fetched, DEX, u["name"], c.get("markPx"), c.get("midPx"), c.get("oraclePx"), c.get("funding"),
                     c.get("openInterest"), c.get("premium"), c.get("dayNtlVlm"), c.get("dayBaseVlm"),
                     c.get("prevDayPx"), bid, ask, u.get("szDecimals"), u.get("maxLeverage"),
                     int(bool(u.get("isDelisted"))), rid))
    with store.tx() as db:
        db.executemany("INSERT OR IGNORE INTO market_snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    return {"coins": len(rows), "fetched_at_ms": fetched}


def market_coins(store: SmartMoneyStore, cfg: SmartMoneyConfig) -> list[str]:
    """Configured coins, else all listed coins of the newest market snapshot."""
    if cfg.collect.market_coins:
        return list(cfg.collect.market_coins)
    return [r[0] for r in store.db.execute(
        "SELECT coin FROM market_snapshots WHERE dex=? AND is_delisted=0 AND fetched_at_ms ="
        " (SELECT MAX(fetched_at_ms) FROM market_snapshots WHERE dex=?) ORDER BY coin", (DEX, DEX))]


def sync_funding_history(client: InfoClient, store: SmartMoneyStore, cfg: SmartMoneyConfig, coin: str,
                         max_pages: int | None = None) -> dict:
    start = max_time(store, "funding_history", "coin=?", (coin,))
    if start is None:
        start = client.now_ms() - cfg.collect.funding_history_backfill_days * DAY_MS
    new = 0

    def on_page(items, fetched, rid):
        nonlocal new
        rows = [(x["coin"], x["time"], x["fundingRate"], x.get("premium"), fetched, rid) for x in items]
        with store.tx() as db:
            before = db.total_changes
            db.executemany("INSERT OR IGNORE INTO funding_history VALUES (?,?,?,?,?,?)", rows)
            new += db.total_changes - before

    res = page_forward(client, {"type": "fundingHistory", "coin": coin},
                       page_size=cfg.api.page_size["fundingHistory"], key=funding_history_key, start_ms=start,
                       max_pages=max_pages or cfg.collect.slice_pages, on_page=on_page)
    return {"done": res["done"], "pages": res["pages"], "new": new, "gaps": res["gaps"]}


def sync_candles(client: InfoClient, store: SmartMoneyStore, cfg: SmartMoneyConfig, coin: str,
                 max_pages: int | None = None) -> dict:
    interval = cfg.collect.candle_interval
    step = INTERVAL_MS[interval]
    page_size = cfg.api.page_size["candleSnapshot"]
    row = store.db.execute("SELECT MAX(open_ms) FROM candles WHERE coin=? AND interval=?", (coin, interval)).fetchone()
    start = row[0] if row and row[0] is not None else client.now_ms() - cfg.collect.candle_backfill_bars * step
    new = skipped_open = pages = 0
    done = False
    while pages < (max_pages or cfg.collect.slice_pages):
        fetched = client.now_ms()
        data, rid = client.info({"type": "candleSnapshot",
                                 "req": {"coin": coin, "interval": interval, "startTime": start, "endTime": fetched}})
        pages += 1
        if not isinstance(data, list):
            raise ApiError("candleSnapshot: expected a list", 200, rid)
        rows = []
        for k in data:
            if k["T"] >= fetched:  # still open: never store a partial candle as final
                skipped_open += 1
                continue
            rows.append((coin, interval, k["t"], k["T"], k["o"], k["h"], k["l"], k["c"], k["v"], k.get("n"),
                         fetched, rid))
        with store.tx() as db:
            before = db.total_changes
            db.executemany("INSERT OR IGNORE INTO candles VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            new += db.total_changes - before
        last = max((k["t"] for k in data), default=None)
        if len(data) < page_size or last is None or last <= start:
            done = True
            break
        start = last
    return {"done": done, "pages": pages, "new": new, "skipped_open": skipped_open}


def archive_perp_dexs(client: InfoClient) -> dict:
    data, rid = client.info({"type": "perpDexs"})
    n = len([d for d in data if d]) if isinstance(data, list) else 0
    return {"dexs": n, "response_id": rid}
