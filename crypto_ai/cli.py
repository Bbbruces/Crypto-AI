"""Command line interface: ``crypto-ai backtest | compare | run``."""

from __future__ import annotations

import argparse
import copy
import logging
from datetime import datetime, timezone
from pathlib import Path

from .backtest import run_backtest
from .config import load_config
from .data import load_ohlcv
from .strategies import REGISTRY


def _run_dir(base: str) -> Path:
    path = Path(base) / datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    path.mkdir(parents=True, exist_ok=True)
    return path


def _apply_overrides(cfg, args) -> None:
    for attr, section, key in (("symbol", "market", "symbol"), ("timeframe", "market", "timeframe"),
                               ("source", "market", "source"), ("exchange", "market", "exchange"),
                               ("bars", "market", "bars"), ("csv", "market", "csv_path"),
                               ("network", "market", "network"), ("pool", "market", "pool")):
        value = getattr(args, attr, None)
        if value is not None:
            setattr(getattr(cfg, section), key, value)
            if attr == "csv":
                cfg.market.source = "csv"
    if getattr(args, "llm", False):
        cfg.llm.enabled = True
    if getattr(args, "strategies", None):
        cfg.strategies.enabled = args.strategies.split(",")


def cmd_backtest(args) -> None:
    cfg = load_config(args.config)
    _apply_overrides(cfg, args)
    df = load_ohlcv(cfg.market)
    run_dir = _run_dir(args.out)
    result = run_backtest(df, cfg, journal_path=run_dir / "journal.jsonl")
    result.curve.to_csv(run_dir / "equity_curve.csv")
    print(f"{cfg.market.symbol} {cfg.market.timeframe} | {len(df)} bars | source={cfg.market.source}")
    print(result.summary())
    print(f"\nresults: {run_dir}")


def cmd_compare(args) -> None:
    """Each strategy on its own vs. the full agent ensemble."""
    cfg = load_config(args.config)
    _apply_overrides(cfg, args)
    df = load_ohlcv(cfg.market)
    print(f"{'setup':<22}{'return':>10}{'sharpe':>9}{'maxDD':>9}{'trades':>8}")
    setups = [[n] for n in cfg.strategies.enabled] + [cfg.strategies.enabled]
    for names in setups:
        c = copy.deepcopy(cfg)
        c.strategies.enabled = names
        r = run_backtest(df, c)
        label = names[0] if len(names) == 1 else "ENSEMBLE"
        s = r.stats
        print(f"{label:<22}{s['total_return']:>10.1%}{s['sharpe']:>9.2f}{s['max_drawdown']:>9.1%}{r.broker.trades:>8d}")
    b = r.benchmark
    print(f"{'buy & hold':<22}{b['total_return']:>10.1%}{b['sharpe']:>9.2f}{b['max_drawdown']:>9.1%}")


def cmd_run(args) -> None:
    from .live import run_forward

    cfg = load_config(args.config)
    _apply_overrides(cfg, args)
    if cfg.market.source == "synthetic":
        raise SystemExit("forward trading needs real market data; use --source geckoterminal")
    cfg.execution.mode = args.mode.replace("-", "_")
    if cfg.execution.mode == "live":
        s = cfg.solana
        print(f"LIVE trading {cfg.market.symbol} on Solana with REAL funds.\n"
              f"  max per swap: ${s.max_trade_usd:.0f}, max position: ${s.max_position_usd:.0f}, "
              f"slippage: {s.slippage_bps} bps")
        if input("Type 'I UNDERSTAND' to continue: ") != "I UNDERSTAND":
            raise SystemExit("aborted")
    run_forward(cfg, _run_dir(args.out), iterations=args.iterations, poll_seconds=args.poll)


def cmd_wallet(args) -> None:
    from .solana.rpc import SolanaRPC
    from .solana.tokens import SOL_MINT
    from .solana.wallet import DEFAULT_KEYPAIR_PATH, create_keypair, load_keypair

    if args.action == "new":
        path = Path(args.path or DEFAULT_KEYPAIR_PATH)
        kp = create_keypair(path)
        print(f"New bot wallet created: {kp.pubkey()}\n  keyfile: {path} (chmod 600)\n"
              "Fund it with a small amount of USDC plus ~0.05 SOL for fees.\n"
              "To watch it in Phantom: `crypto-ai wallet export` and import the private key there.")
        return
    kp = load_keypair()
    if args.action == "export":
        print("WARNING: anyone with this key controls the wallet. Never share it or paste it into a chat.")
        if input("Type 'SHOW' to print the private key: ") == "SHOW":
            print(str(kp))  # base58, importable in Phantom
        return
    cfg = load_config(args.config)
    rpc = SolanaRPC(cfg.solana.rpc_url)
    owner = str(kp.pubkey())
    print(f"address: {owner}")
    print(f"SOL:  {rpc.sol_balance(owner):.6f}")
    if cfg.solana.base_mint != SOL_MINT:
        print(f"base: {rpc.token_balance(owner, cfg.solana.base_mint):.6f}")
    print(f"USDC: {rpc.token_balance(owner, cfg.solana.quote_mint):.2f}")


def cmd_notify_test(args) -> None:
    from .notify import notifier_from_env

    cfg = load_config(args.config)
    notifier = notifier_from_env(cfg.notifications.mention)
    if not notifier.enabled:
        raise SystemExit("DISCORD_WEBHOOK_URL is not set. In Discord: Channel settings -> Integrations -> "
                         "Webhooks -> New webhook -> Copy URL, then: export DISCORD_WEBHOOK_URL='...'")
    ok = notifier.send("✅ Crypto-AI testmelding", "Discord-meldingen werken.",
                       fields={"Markt": cfg.market.symbol, "Timeframe": cfg.market.timeframe})
    print("sent" if ok else "FAILED (see log)")


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(prog="crypto-ai", description="Multi-agent quant crypto trading")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p):
        p.add_argument("--config", help="TOML file overriding config/default.toml")
        p.add_argument("--symbol")
        p.add_argument("--timeframe")
        p.add_argument("--exchange")
        p.add_argument("--source", choices=["geckoterminal", "synthetic", "csv", "ccxt"])
        p.add_argument("--network", help="GeckoTerminal network id, e.g. solana")
        p.add_argument("--pool", help="DEX pool address on that network")
        p.add_argument("--csv", help="path to OHLCV CSV (implies --source csv)")
        p.add_argument("--bars", type=int)
        p.add_argument("--strategies", help=f"comma separated subset of: {','.join(REGISTRY)}")
        p.add_argument("--llm", action="store_true", help="enable the Claude analyst agent")
        p.add_argument("--out", default="runs")

    common(p := sub.add_parser("backtest", help="replay history through the agent network"))
    p.set_defaults(func=cmd_backtest)
    common(p := sub.add_parser("compare", help="each strategy alone vs the ensemble"))
    p.set_defaults(func=cmd_compare)
    common(p := sub.add_parser("run", help="forward trading on live market data"))
    p.add_argument("--mode", choices=["paper", "dry-run", "live"], default="paper",
                   help="paper: simulated; dry-run: real Jupiter quotes, nothing signed; live: real swaps")
    p.add_argument("--iterations", type=int, help="stop after N bars (default: run forever)")
    p.add_argument("--poll", type=int, default=60, help="seconds between data polls")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("notify-test", help="send a test message to the Discord webhook")
    p.add_argument("--config")
    p.set_defaults(func=cmd_notify_test)

    p = sub.add_parser("wallet", help="Solana bot wallet: new | show | export")
    p.add_argument("action", choices=["new", "show", "export"])
    p.add_argument("--path", help="keyfile path for `new`")
    p.add_argument("--config")
    p.set_defaults(func=cmd_wallet)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
