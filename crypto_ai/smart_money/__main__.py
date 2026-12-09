"""SM1 command line: ``python -m crypto_ai.smart_money <command>``.

Kept separate from ``crypto_ai/cli.py`` on purpose, so SM1 does not touch the existing CLI.
All commands are read-only towards Hyperliquid (public info endpoints, no keys, no orders).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys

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
    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
