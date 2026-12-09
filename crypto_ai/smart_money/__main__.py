"""SM1 command line: ``python -m crypto_ai.smart_money <command>``.

Kept separate from ``crypto_ai/cli.py`` on purpose, so SM1 does not touch the existing CLI.
All commands are read-only towards Hyperliquid (public info endpoints, no keys, no orders).
"""

from __future__ import annotations

import argparse
import json
import logging
import signal
import sys
from dataclasses import asdict

from .config import load_config
from .hyperliquid.client import InfoClient
from .store import SmartMoneyStore


def _open(args):
    cfg = load_config(args.config)
    store = SmartMoneyStore(args.db or cfg.storage.db_path)
    return cfg, store


def cmd_init_db(args) -> None:
    cfg, store = _open(args)
    print(f"database ready: {store.path} (config {cfg.digest()})")


def cmd_fetch(args) -> None:
    """Archive one info request and print a short summary (manual check of an endpoint)."""
    cfg, store = _open(args)
    body = json.loads(args.body)
    store.start_run("fetch", cfg.digest())
    client = InfoClient.from_config(cfg.api, store)
    try:
        data, rid = client.info(body)
    finally:
        store.end_run(stats=client.stats)
    size = len(data) if isinstance(data, (list, dict)) else 1
    print(f"response_id={rid} type={type(data).__name__} items={size} weight={client.stats['weight']}")


def cmd_verify(args) -> None:
    _, store = _open(args)
    res = store.verify_archive()
    print(json.dumps(res))
    if res["corrupt"]:
        sys.exit(1)


def _client(cfg, store, command: str) -> InfoClient:
    store.start_run(command, cfg.digest(), asdict(cfg))
    return InfoClient.from_config(cfg.api, store)


def cmd_discover(args) -> None:
    """SM1.2: archive the leaderboard and select candidates (rule from [discovery])."""
    from .discovery.leaderboard import discover
    cfg, store = _open(args)
    client = _client(cfg, store, "discover")
    status = "failed"
    try:
        res = discover(client, store, cfg)
        status = "ok"
    finally:
        store.end_run(status, stats=client.stats)
    print(f"leaderboard rows={res['rows']} selected={res['selected']} new_traders={res['new_traders']}")


def cmd_screen(args) -> None:
    """SM1.2: data-availability screen of the latest candidates (portfolio + fill probe)."""
    from .discovery.leaderboard import latest_candidates
    from .discovery.screen import screen_all
    cfg, store = _open(args)
    cands = latest_candidates(store)
    if args.limit:
        cands = cands[: args.limit]
    client = _client(cfg, store, "screen")
    status = "failed"
    try:
        counts = screen_all(client, store, cfg, cands)
        status = "ok"
    finally:
        store.end_run(status, stats=client.stats)
    print(json.dumps(counts, sort_keys=True))


def cmd_collect(args) -> None:
    """SM1.3: collection loop (Ctrl+C to stop; restart resumes). --once for Task Scheduler."""
    from .collect.runner import Collector
    cfg, store = _open(args)
    if hasattr(signal, "SIGBREAK"):  # Windows Ctrl+Break: stop as gracefully as Ctrl+C
        signal.signal(signal.SIGBREAK, signal.default_int_handler)
    client = InfoClient.from_config(cfg.api, store)
    res = Collector(cfg, store, client, max_traders=args.max_traders).run(once=args.once)
    print(json.dumps({k: res[k] for k in ("status", "units", "errors", "position_polls", "jobs_done")},
                     sort_keys=True))
    if res["status"] == "interrupted":
        sys.exit(130)


def cmd_rebuild_events(args) -> None:
    """SM1.4: rebuild position_events from the raw tables (deterministic) and print stats + digest."""
    from .reconstruct import position_events_digest, rebuild_position_events

    cfg, store = _open(args)
    stats = rebuild_position_events(store, args.address.lower() if args.address else None, cfg.reconstruct)
    digest = position_events_digest(store, args.address.lower() if args.address else None)
    print(json.dumps({"digest": digest, "stats": stats}, indent=2, default=str))


def cmd_quality(args) -> None:
    """SM1.5: data-quality report (Markdown + JSON) incl. the measurable SM1 acceptance checks."""
    from .quality import write_report

    cfg, store = _open(args)
    md, js, rep = write_report(store, cfg, args.out)
    print(f"report: {md}\njson:   {js}\nacceptance passed: {rep['acceptance_passed']}")
    for k, v in rep["acceptance"].items():
        print(f"  {'pass' if v else 'FAIL'}  {k}")


def cmd_backfill_fills(args) -> None:
    """SM1.3: sync fills to the present for one address or all tracked traders, print coverage."""
    from .collect.common import tracked_traders
    from .collect.fills import sync_fills
    cfg, store = _open(args)
    addrs = [args.address.lower()] if args.address else tracked_traders(store, cfg.collect.max_traders)
    client = _client(cfg, store, "backfill-fills")
    status = "failed"
    try:
        for a in addrs:
            while True:
                res = sync_fills(client, store, cfg, a)
                if res["done"]:
                    break
            c = res["coverage"]
            print(f"{a} fills={c['n_fills']} complete={c['complete']} reason={c['reason']}")
        status = "ok"
    finally:
        store.end_run(status, stats=client.stats)


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="python -m crypto_ai.smart_money", description="Smart Money Engine SM1")
    p.add_argument("--config", help="TOML overriding config/smart_money.toml")
    p.add_argument("--db", help="SQLite path (default from config)")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("init-db", help="create the SM1 database").set_defaults(func=cmd_init_db)
    f = sub.add_parser("fetch", help='archive one info request, e.g. \'{"type":"metaAndAssetCtxs"}\'')
    f.add_argument("body")
    f.set_defaults(func=cmd_fetch)
    sub.add_parser("verify-archive", help="re-hash every archived body").set_defaults(func=cmd_verify)
    sub.add_parser("discover", help="SM1.2: leaderboard -> candidates").set_defaults(func=cmd_discover)
    sc = sub.add_parser("screen", help="SM1.2: data-availability screen of the latest candidates")
    sc.add_argument("--limit", type=int, default=0, help="screen only the first N candidates")
    sc.set_defaults(func=cmd_screen)
    c = sub.add_parser("collect", help="SM1.3: collection loop (positions, fills, ledger, funding, market)")
    c.add_argument("--once", action="store_true", help="run every due job once and exit")
    c.add_argument("--max-traders", type=int, default=None, help="override collect.max_traders")
    c.set_defaults(func=cmd_collect)
    q = sub.add_parser("quality", help="SM1.5: data-quality report + acceptance checks")
    q.add_argument("--out", default="data_cache/smart_money/reports")
    q.set_defaults(func=cmd_quality)
    r = sub.add_parser("rebuild-events", help="SM1.4: rebuild position_events from raw data")
    r.add_argument("--address")
    r.set_defaults(func=cmd_rebuild_events)
    b = sub.add_parser("backfill-fills", help="SM1.3: sync fills to the present and report coverage")
    b.add_argument("--address", help="one address (default: all tracked traders)")
    b.set_defaults(func=cmd_backfill_fills)
    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
