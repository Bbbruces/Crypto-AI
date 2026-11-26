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
                               ("bars", "market", "bars"), ("csv", "market", "csv_path")):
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
        cfg.market.source = "ccxt"
    if args.live:
        if input("LIVE trading with real orders. Type 'I UNDERSTAND' to continue: ") != "I UNDERSTAND":
            raise SystemExit("aborted")
        cfg.execution.mode = "live"
    else:
        cfg.execution.mode = "paper"
    run_forward(cfg, _run_dir(args.out), iterations=args.iterations, sandbox=not args.mainnet)


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(prog="crypto-ai", description="Multi-agent quant crypto trading")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p):
        p.add_argument("--config", help="TOML file overriding config/default.toml")
        p.add_argument("--symbol")
        p.add_argument("--timeframe")
        p.add_argument("--exchange")
        p.add_argument("--source", choices=["synthetic", "ccxt", "csv"])
        p.add_argument("--csv", help="path to OHLCV CSV (implies --source csv)")
        p.add_argument("--bars", type=int)
        p.add_argument("--strategies", help=f"comma separated subset of: {','.join(REGISTRY)}")
        p.add_argument("--llm", action="store_true", help="enable the Claude analyst agent")
        p.add_argument("--out", default="runs")

    common(p := sub.add_parser("backtest", help="replay history through the agent network"))
    p.set_defaults(func=cmd_backtest)
    common(p := sub.add_parser("compare", help="each strategy alone vs the ensemble"))
    p.set_defaults(func=cmd_compare)
    common(p := sub.add_parser("run", help="forward paper trading (or --live) on exchange data"))
    p.add_argument("--live", action="store_true", help="send real orders (default: paper)")
    p.add_argument("--mainnet", action="store_true", help="with --live: use mainnet instead of testnet")
    p.add_argument("--iterations", type=int, help="stop after N bars (default: run forever)")
    p.set_defaults(func=cmd_run)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
