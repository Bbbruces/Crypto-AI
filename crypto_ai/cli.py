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
    if getattr(args, "champion", None):
        cfg.strategies.champion_file = args.champion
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


def cmd_research(args) -> None:
    """Tournament on the long Binance history: evolve on development, select on validation.
    The final holdout is excluded from the data by construction."""
    import json as _json

    from .config import bars_per_year
    from .research import registry
    from .research.datasets import splits
    from .research.simulate import SimConfig
    from .research.tournament import Tournament, TournamentConfig, block_bootstrap_universe
    from .research.universe_binance import load_binance_universe, market_regimes

    cfg = load_config(args.config)
    tf = "4h"
    universe, funding = load_binance_universe(args.symbols.split(","), tf)
    regimes = market_regimes(universe)
    if args.null:
        universe, funding = block_bootstrap_universe(universe, funding, seed=args.null_seed)
    sp = splits()
    pp = cfg.perps
    sim = SimConfig(bars_per_year=bars_per_year(tf), target_vol=args.target_vol, max_leverage=args.leverage,
                    allow_short=args.short, band=cfg.risk.rebalance_threshold,
                    cost_bps=(pp.taker_fee_bps + pp.slippage_bps) if args.short else
                    (cfg.execution.fee_bps + cfg.execution.slippage_bps),
                    slippage_bps=pp.slippage_bps if args.short else cfg.execution.slippage_bps,
                    gross_tolerance=cfg.risk.gross_drift_tolerance, perp=args.short,
                    funding_rate_annual=pp.funding_rate_annual, maintenance_margin=pp.maintenance_margin,
                    liquidation_fee=pp.liquidation_fee)
    tcfg = TournamentConfig(generations=args.generations, seed=args.seed, workers=args.workers, folds=args.folds,
                            selection="dev_cv_val", cuts=(str(sp["validation"].start), str(sp["validation"].end)),
                            objective=args.objective, core_weight=args.core_weight)
    out = _run_dir(args.out)
    out = out.rename(out.parent / f"research-{out.name}{'-null' if args.null else ''}")
    t = Tournament(universe, sim, tcfg, out, funding=funding, regimes=None if args.null else regimes)
    if not args.null:
        t.prior_trials = registry.cumulative_trials()
    if args.objective == "marginal":
        from .research.tournament import member as _member
        core = tuple(_member(n) for n in sorted(__import__("crypto_ai.strategies", fromlist=["REGISTRY"]).REGISTRY))
        base = t.set_core(core, args.core_weight)
        print(f"doel: MARGINALE bijdrage aan de kernportefeuille 'alle 70 gelijk' (gewicht kandidaat {args.core_weight:.0%}); "
              f"kern dev-fitness {base['devx']['fitness']:+.2f}, val-fitness {base['valx']['fitness']:+.2f}")
    print(f"universe {', '.join(f'{s} {d.index[0]:%Y-%m}' for s, d in universe.items())} → {sp['validation'].end:%Y-%m-%d} "
          f"| {'long/short perps ' + str(args.leverage) + 'x' if args.short else 'long-only spot'} | "
          f"development < {t.cuts[0]:%Y-%m-%d} ≤ validation < {t.cuts[1]:%Y-%m-%d} | holdout: gesloten")
    champ = t.run()
    final = t.finalize_dev_val(champ)
    registry.record(out.name, "timeseries", len(t.evaluated), args.null, champion=final["champion"]["label"],
                    selection="dev_cv_val", universe=list(universe), short=args.short)
    t.save_dev_val(final)
    c, b = final["champion"]["scores"], final["baseline_all_agents"]["scores"]
    fmt = lambda m: (f"rend {m['ret']:+7.1%} | CAGR {m.get('cagr', 0):+6.1%} | Sharpe {m['sharpe']:+5.2f} | "
                     f"Sortino {m.get('sortino', 0):+5.2f} | Calmar {m.get('calmar', 0):+5.2f} | maxDD {m['maxdd']:5.1%} | "
                     f"expo {m['exposure']:.0%}")
    print("\n=== Generaties ===")
    for h in t.history:
        print(f"gen {h['generation']:>2}: {h['evaluated_total']:>5} varianten | beste dev {h['best_train']:+.2f} | "
              f"kampioen val {h['champion_val']:+.2f}  {h['champion'][:70]}")
    print(f"\n=== Kampioen: {final['champion']['label']}")
    for name, key in (("development", "devx"), ("validation", "valx")):
        print(f"  {name:<12} {fmt(c[key])}  fitness {c[key]['fitness']:+.2f}")
        print(f"  {'':<12} perioden " + " ".join(f"{x:+.1f}" for x in c[key]["fold_sharpes"]) +
              "  regimes " + " ".join(f"{k} {v:+.1f}" for k, v in c[key].get("regime_sharpe", {}).items()))
    print(f"  alle 70 (val) {fmt(b['valx'])}")
    print(f"  buy&hold (val) rend {final['buy_and_hold']['valx']['ret']:+7.1%} | Sharpe {final['buy_and_hold']['valx']['sharpe']:+5.2f} | "
          f"maxDD {final['buy_and_hold']['valx']['maxdd']:5.1%}")
    print(f"\n{final['run_trials']} varianten deze run, {final['n_trials']} cumulatief | Deflated Sharpe (val) "
          f"{final['deflated_sharpe_val']:.1%}")
    for k, v in final["verdict"].items():
        print(f"  [{'x' if v else ' '}] {k}")
    print(f"results: {out}")


def cmd_analyze_agents(args) -> None:
    """Phase 3.1: correlation, clusters, overlap and marginal contribution of the 70 agents
    on the DEVELOPMENT period only."""
    import json as _json

    from .config import bars_per_year
    from .research.agent_analysis import agent_sleeves, analyse
    from .research.datasets import splits
    from .research.simulate import SimConfig
    from .research.tournament import Tournament, TournamentConfig
    from .research.universe_binance import load_binance_universe, market_regimes

    cfg = load_config(args.config)
    universe, funding = load_binance_universe(args.symbols.split(","), "4h")
    sp = splits()
    pp = cfg.perps
    sim = SimConfig(bars_per_year=2190, target_vol=args.target_vol, max_leverage=args.leverage, allow_short=args.short,
                    band=cfg.risk.rebalance_threshold,
                    cost_bps=(pp.taker_fee_bps + pp.slippage_bps) if args.short else cfg.execution.fee_bps + cfg.execution.slippage_bps,
                    slippage_bps=pp.slippage_bps if args.short else cfg.execution.slippage_bps,
                    gross_tolerance=cfg.risk.gross_drift_tolerance, perp=args.short)
    out = _run_dir(args.out)
    t = Tournament(universe, sim, TournamentConfig(selection="dev_cv_val", workers=args.workers,
                                                   cuts=(str(sp["validation"].start), str(sp["validation"].end))),
                   out, funding=funding, regimes=market_regimes(universe))
    sleeves = agent_sleeves(t, hi=t.cuts[0])
    rep = analyse(sleeves, bars_per_year("4h"), cluster_threshold=args.cluster_threshold)
    name = f"agent_analysis_{'longshort' if args.short else 'longonly'}.json"
    path = Path("research_log") / name
    path.write_text(_json.dumps(rep, indent=2))
    sleeves.to_csv(out / "sleeves_development.csv")
    print(f"agents actief: {rep['agents']} | effectief onafhankelijke strategieën: {rep['effective_independent_bets']} | "
          f"gem. paarcorrelatie {rep['mean_pairwise_corr']:.2f}")
    print(f"Sharpe gelijk gewogen {rep['equal_weight_sharpe']:.2f} | HRP {rep['hrp_sharpe']:.2f}")
    print(f"\n{len(rep['clusters'])} clusters (corr ≳ {1 - 2 * args.cluster_threshold ** 2:.2f}):")
    for c in rep["clusters"][:12]:
        print(f"  [{len(c):>2}] " + ", ".join(c[:10]) + (" …" if len(c) > 10 else ""))
    print(f"\n{len(rep['overlapping_pairs'])} paren met correlatie ≥ 0,8, sterkste:")
    for a, b, r in rep["overlapping_pairs"][:8]:
        print(f"  {a:<20} ~ {b:<20} {r:.2f}")
    mc = list(rep["marginal_contribution"].items())
    print("\nGrootste marginale bijdrage (Sharpe van het geheel daalt het meest zonder dit agent):")
    for n, v in mc[:8]:
        print(f"  {n:<20} {v:+.3f}   (solo Sharpe {rep['standalone_sharpe'][n]:+.2f})")
    print("Meest schadelijk (het geheel wordt béter zonder):")
    for n, v in mc[-6:]:
        print(f"  {n:<20} {v:+.3f}   (solo Sharpe {rep['standalone_sharpe'][n]:+.2f})")
    print(f"\nrapport: {path}")


def cmd_holdout(args) -> None:
    import json as _json

    from .research import holdout as H

    if args.action == "register":
        spec = _json.loads(Path(args.file).read_text())
        row = H.register(args.name, spec)
        print(f"pre-registered {args.name!r}\n  sha256 {row['spec_sha256']}\n  code {row['code_commit_at_registration']}"
              f"\n  at {row['registered_at']}\nCommit research_log/holdout_registry.json before evaluating.")
        return
    if args.action == "show":
        for r in H._load():
            print(f"{r['name']}: registered {r['registered_at']}, evaluated {r['evaluated_at'] or '—'}"
                  + (f", passed {r['result']['passed']}" if r["result"] else ""))
        return
    res = H.evaluate(args.name)
    f = lambda m: (f"rend {m['return']:+7.1%} | CAGR {m['cagr']:+6.1%} | Sharpe {m['sharpe']:+5.2f} | "
                   f"Sortino {m['sortino']:+5.2f} | Calmar {m['calmar']:+5.2f} | maxDD {m['max_drawdown']:5.1%}")
    print(f"FINAL HOLDOUT {res['period'][0][:10]} → {res['period'][1][:10]}  ({args.name})")
    print(f"  systeem          {f(res['system'])} | trades {res['trades']} | fees ${res['fees_paid']:,.0f}")
    print(f"  buy & hold       {f(res['buy_and_hold'])}")
    print(f"  (zonder stops)   {f(res['diagnostic_without_stops'])}")
    print(f"  p-waarde gemiddeld rendement {res['p_value_mean_return']:.3f} | cumulatieve pogingen {res['cumulative_trials']}")
    for k, v in res["checks"].items():
        print(f"  [{'x' if v else ' '}] {k}")
    print("  => GESLAAGD" if res["passed"] else "  => NIET GESLAAGD")
    print("De holdout is nu als verbrand gemarkeerd in config/datasets.toml.")


def cmd_tournament(args) -> None:
    from .config import bars_per_year
    from .research.simulate import SimConfig
    from .research.tournament import Tournament, TournamentConfig, null_universe
    from .research.universe import DEFAULT_TOKENS, load_universe

    cfg = load_config(args.config)
    tf = args.timeframe or cfg.market.timeframe
    if args.synthetic:
        from .data import synthetic_ohlcv
        universe = {f"SYN{i}": synthetic_ohlcv(2000, tf, seed=i) for i in range(6)}
    else:
        universe = load_universe(args.tokens.split(",") if args.tokens else DEFAULT_TOKENS, tf,
                                 min_bars=args.min_bars)
    if args.null:
        universe = null_universe(universe, seed=args.null_seed)
    if args.long_short:
        cfg.risk.allow_short = True
    sim = SimConfig(bars_per_year=bars_per_year(tf), target_vol=cfg.risk.target_annual_vol,
                    max_leverage=cfg.risk.max_leverage, allow_short=cfg.risk.allow_short,
                    band=cfg.risk.rebalance_threshold,
                    cost_bps=cfg.execution.fee_bps + cfg.execution.slippage_bps,
                    slippage_bps=cfg.execution.slippage_bps, gross_tolerance=cfg.risk.gross_drift_tolerance)
    tcfg = TournamentConfig(generations=args.generations, seed=args.seed, workers=args.workers,
                            selection=args.selection)
    out = _run_dir(args.out)
    out = out.rename(out.parent / f"tournament-{out.name}{'-null' if args.null else ''}")
    t = Tournament(universe, sim, tcfg, out)
    from .research import registry
    if not (args.null or args.synthetic):
        t.prior_trials = registry.cumulative_trials()
    print(f"universe: {', '.join(f'{s}({len(d)})' for s, d in universe.items())} | {tf} | "
          f"{len(t.evaluated) or 'all'} agents | cuts {t.cuts[0]:%Y-%m-%d} / {t.cuts[1]:%Y-%m-%d}")
    champ = t.run()
    final = t.finalize(champ, include_test=not args.no_test)
    if not args.synthetic:
        registry.record(out.name, "timeseries", len(t.evaluated), args.null, champion=final["champion"]["label"],
                        selection=args.selection, test_viewed=not args.no_test)
    if args.no_test:
        c = final["champion"]["scores"]["cv"]
        print(f"\nkampioen: {final['champion']['label']}")
        print(f"CV fitness {c['fitness']:+.2f} | dev Sharpe {c['sharpe']:+.2f} | rendement {c['ret']:+.1%} | "
              f"blootstelling {c['exposure']:.0%} | folds " + " ".join(f"{x:+.1f}" for x in c["fold_sharpes"]))
        print(f"{final['run_trials']} varianten deze run, {final['n_trials']} cumulatief | "
              f"Deflated Sharpe {final['deflated_sharpe_val']:.1%} | testdata NIET bekeken")
        (out / "result.json").write_text(__import__("json").dumps(final, indent=2, default=str))
        print(f"results: {out}")
        return
    if not (args.null or args.synthetic):
        # every look at the test period weakens it: keep count, honestly
        import json as _json
        ledger_path = registry.LOG_DIR / "holdout_ledger.json"
        ledger = _json.loads(ledger_path.read_text()) if ledger_path.exists() else []
        # all test windows run to the end of the data, so any earlier look overlaps this one
        ledger.append({"timeframe": tf, "test_start": str(t.cuts[1]), "run": out.name,
                       "champion": final["champion"]["label"]})
        ledger_path.parent.mkdir(parents=True, exist_ok=True)
        ledger_path.write_text(_json.dumps(ledger, indent=2))
        final["test_views"] = sum(1 for e in ledger if e["timeframe"] == tf)
    t.save(final)
    from .research.report import print_summary, write_markdown

    write_markdown(t, final, out / "report.md")
    print_summary(t, final)
    print(f"\nresults: {out}")


def cmd_xs_tournament(args) -> None:
    from .config import bars_per_year
    from .research.tournament import null_universe
    from .research.universe import load_universe
    from .research.xs_tournament import XSTournament

    cfg = load_config(args.config)
    tf = args.timeframe or cfg.market.timeframe
    universe = load_universe(args.tokens.split(","), tf, min_bars=args.min_bars)
    if args.null:
        universe = null_universe(universe, seed=args.null_seed)
    out = _run_dir(args.out)
    out = out.rename(out.parent / f"xs-{out.name}{'-null' if args.null else ''}")
    t = XSTournament(universe, bars_per_year(tf), out, cost_bps=cfg.execution.fee_bps + cfg.execution.slippage_bps,
                     target_vol=cfg.risk.target_annual_vol, generations=args.generations, seed=args.seed)
    print(f"universe: {len(universe)} tokens | {tf} | test vanaf {t.test_start:%Y-%m-%d} "
          f"({'wordt bekeken' if args.test else 'blijft ongezien'})")
    from .research import registry
    if not args.null:
        t.prior_trials = registry.cumulative_trials()
    champ = t.run()
    final = t.finalize(champ, include_test=args.test)
    registry.record(out.name, "cross_sectional", len(t.evaluated), args.null,
                    champion=final["champion"]["label"], test_viewed=args.test)
    c = final["champion"]["scores"]["cv"]
    print(f"\nkampioen: {final['champion']['label']}")
    print(f"CV fitness {c['fitness']:+.2f} | dev Sharpe {c['sharpe']:+.2f} | rendement {c['ret']:+.1%} | max DD "
          f"{c['maxdd']:.1%} | blootstelling {c['exposure']:.0%} | folds " + " ".join(f"{x:+.1f}" for x in c["fold_sharpes"]))
    ew = final["equal_weight_dev"]
    print(f"gelijk gewogen universum (dev): rendement {ew['ret']:+.1%} Sharpe {ew['sharpe']:+.2f}")
    print(f"{final['run_trials']} varianten deze run, {final['n_trials']} cumulatief | "
          f"Deflated Sharpe {final['deflated_sharpe_dev']:.1%}")
    if args.test:
        tm = final["test"]
        print(f"TEST: rendement {tm['ret']:+.1%} Sharpe {tm['sharpe']:+.2f} p={final['test_pvalue']:.3f} | "
              f"gelijk gewogen: {final['equal_weight_test']['ret']:+.1%}")
        if final.get("test_burned"):
            print("LET OP: deze testperiode is VERBRAND (config/datasets.toml): geen onafhankelijk bewijs.")
    print(f"results: {out}")


DEFAULT_UNIVERSE = "SOL,JUP,RAY,ORCA,POPCAT,BONK,HNT,TRUMP,PENGU,FARTCOIN,MEW,KMNO,GOAT"


def _league_context(args):
    from .config import bars_per_year
    from .research.simulate import SimConfig

    cfg = load_config(args.config)
    tf = cfg.market.timeframe
    sim = SimConfig(bars_per_year=bars_per_year(tf), target_vol=cfg.risk.target_annual_vol,
                    max_leverage=cfg.risk.max_leverage, allow_short=False, band=cfg.risk.rebalance_threshold,
                    cost_bps=cfg.execution.fee_bps + cfg.execution.slippage_bps)
    return cfg, tf, sim


def cmd_league(args) -> None:
    import json as _json

    from .research.league import Entry, load_league, register, required_days, standings
    from .research.universe import load_universe

    cfg, tf, sim = _league_context(args)
    tokens = (args.tokens or DEFAULT_UNIVERSE).split(",")

    if args.action == "add":
        if not args.file or not args.name:
            raise SystemExit("usage: crypto-ai league add --file champion.json --name NAME [--note ...]")
        spec = _json.loads(Path(args.file).read_text())
        kind = "cross_sectional" if spec.get("kind") == "cross_sectional" else "timeseries"
        universe = load_universe(tokens, tf, min_bars=1, max_age_s=900)
        last = max(d.index[-1] for d in universe.values())
        from .research.engines import LATEST
        register(Entry(args.name, kind, spec, tokens, tf, str(last), args.note or "", engine_version=LATEST))
        print(f"registered {args.name!r} ({kind}); forward scoring starts after {last}")
        return
    if args.action in ("add-engine", "add-binance-benchmarks"):
        from .research.engines import ENGINE_V2
        from .research.league import binance_histories
        symbols = (args.symbols or "BTCUSDT,ETHUSDT,SOLUSDT").split(",")
        market = "futures" if args.short else "spot"
        hist = binance_histories(symbols, market)
        last = str(min(d.index[-1] for d in hist.values()))
        if args.action == "add-binance-benchmarks":
            for name, typ in (("BIN buy&hold BTC/ETH/SOL", "equal_weight"), ("BIN cash (USDT)", "cash")):
                try:
                    register(Entry(name, "binance_benchmark", {"type": typ, "symbols": symbols}, [], "4h", last,
                                   "benchmark", engine_version=ENGINE_V2))
                    print(f"registered {name} (forward from {last})")
                except ValueError as exc:
                    print(exc)
            return
        if not args.name:
            raise SystemExit("--name is required")
        if args.file:
            strategies = _json.loads(Path(args.file).read_text())["strategies"]
        else:
            from .strategies import REGISTRY
            strategies = sorted(REGISTRY)
        spec = {"strategies": strategies, "weighting": args.weighting, "symbols": symbols, "perps": bool(args.short),
                "leverage": args.leverage, "target_vol": args.target_vol, "initial_cash": 10_000.0,
                "config": {"risk": {"rebalance_threshold": args.band}} if args.band is not None else {}}
        register(Entry(args.name, "engine", spec, [], "4h", last, args.note or "", engine_version=ENGINE_V2))
        print(f"registered {args.name!r} (engine v2, {len(strategies)} agents, {market}); forward from {last}")
        return
    if args.action == "add-spec":
        from .research.league import register_engine
        if not (args.file and args.name):
            raise SystemExit("usage: crypto-ai league add-spec --file spec.json --name NAME [--benchmark NAME] [--note ...]")
        e = register_engine(args.name, _json.loads(Path(args.file).read_text()), args.note or "", args.benchmark or "")
        print(f"registered {e.name!r}: forward from {e.registered_at}\n  code {e.code_hash}\n  spec {e.spec_hash}"
              f"\n  benchmark {e.benchmark or '-'}")
        return
    if args.action == "add-benchmarks":
        from .research.engines import LATEST
        universe = load_universe(tokens, tf, min_bars=1, max_age_s=900)
        last = str(max(d.index[-1] for d in universe.values()))
        for name, spec, toks in (("cash (USDC)", {"type": "cash"}, tokens),
                                 ("buy&hold universum", {"type": "equal_weight"}, tokens),
                                 ("buy&hold SOL", {"type": "equal_weight"}, ["SOL"])):
            try:
                register(Entry(name, "benchmark", spec, toks, tf, last, "benchmark", engine_version=LATEST))
                print(f"registered {name}")
            except ValueError as exc:
                print(exc)
        return

    entries = load_league()
    if not entries:
        raise SystemExit("league is empty: use `crypto-ai league add` / `add-benchmarks`")
    all_tokens = sorted({t for e in entries for t in e.tokens})
    universe = (load_universe(all_tokens, tf, min_bars=1, max_age_s=900 if args.action == "update" else 1e9)
                if all_tokens else {})
    table = standings(entries, universe, sim)
    Path("forward").mkdir(exist_ok=True)
    table.to_csv(Path("forward") / "leaderboard.csv", index=False)
    print(f"Forward league ({tf}) — alleen data NA registratie telt\n")
    print(f"{'#':<3}{'kandidaat':<34}{'sinds':<18}{'dagen':>6}{'rendement':>11}{'Sharpe':>8}{'maxDD':>8}{'expo':>6}{'p':>7}")
    for i, r in table.iterrows():
        print(f"{i + 1:<3}{r['name'][:33]:<34}{str(r['since'])[:16]:<18}{r['days']:>6.1f}{r['return']:>+11.2%}"
              f"{r['sharpe']:>+8.2f}{r['max_dd']:>8.1%}{r['exposure']:>6.0%}{r['p_value']:>7.3f}")
    bench_rows = table[table["benchmark"].astype(str).str.len() > 0]
    for _, r in bench_rows.iterrows():
        print(f"\n{r['name']} tegenover {r['benchmark']} — dezelfde candles vanaf {str(r['since'])[:16]} ({r['bars']} bars)")
        print("  WERKELIJK  kandidaat: CAGR {:+.2%}  Sharpe {:+.2f}  maxDD {:.1%}  vol {:.1%}  expo {:.0%}  turnover {}  kosten ${:,.2f}".format(
            r["cagr"], r["sharpe"], r["max_dd"], r["realized_vol"], r["exposure"],
            "-" if r["turnover_per_year"] != r["turnover_per_year"] else f"{r['turnover_per_year']:.1f}x/jr", r["costs"]))
        print("             benchmark: rendement {:+.2%}  Sharpe {:+.2f}  maxDD {:.1%}  vol {:.1%}".format(
            r["bench_return"], r["bench_sharpe"], r["bench_max_dd"], r["bench_realized_vol"]))
        print("  VERGELIJKINGSMAAT (geen werkelijk resultaat; kandidaat geschaald naar de vol van de benchmark): "
              "rendement {}  maxDD {}".format(
                  "-" if r["volnorm_return"] != r["volnorm_return"] else f"{r['volnorm_return']:+.2%}",
                  "-" if r["volnorm_max_dd"] != r["volnorm_max_dd"] else f"{r['volnorm_max_dd']:.1%}"))
    days = table["days"].max()
    print(f"\nNodig voor significantie bij een echte Sharpe van 1,5: ~{required_days(1.5):.0f} dagen; "
          f"bij 3: ~{required_days(3):.0f} dagen. Nu: {days:.0f} dagen.")
    if args.notify:
        from .notify import notifier_from_env

        n = notifier_from_env(cfg.notifications.mention)
        lines = [f"`{i + 1}.` **{r['name'][:40]}** {r['return']:+.2%} (Sharpe {r['sharpe']:+.1f})"
                 for i, r in table.head(10).iterrows()]
        n.send(f"🏆 Forward league — {days:.0f} dagen", "\n".join(lines))


def cmd_dashboard(args) -> None:
    """Build the static read-only dashboard (phase 1)."""
    import pandas as pd

    from .monitoring.dashboard import build, latest_signals
    signals = None
    if args.backtest:
        from .monitoring.store import StateStore
        from .research.benchmarks import run_period
        from .research.datasets import splits
        from .research.holdout import _load
        from .research.league import _apply
        from .research.universe_binance import load_binance_universe
        from .strategies import build_strategy
        spec = next(r for r in _load() if r["name"] == "alle 70 gelijk (spot)")["spec"]
        cfg = load_config(args.config)
        _apply(cfg, spec["config"])
        sp = splits()
        a, b = (("2018-01-01", sp["validation"].start) if args.backtest == "development"
                else (sp["validation"].start, sp["validation"].end))
        hist, _ = load_binance_universe(spec["symbols"])
        strategies = [build_strategy(n) for n in spec["strategies"]]
        store = StateStore(args.store)
        run_id = f"backtest-{args.backtest}"
        run_period(cfg, hist, a, b, strategies,
                   setup=lambda o: store.attach(o, run_id, "backtest", f"alle 70 gelijk (spot), {args.backtest}",
                                                record_from=pd.Timestamp(a, tz="UTC") if isinstance(a, str) else a))
        end = pd.Timestamp(b)
        signals = latest_signals(strategies, {k: d[d.index < end] for k, d in hist.items()})
        store.save_snapshot(run_id, "signals", signals["asof"], signals)
        store.close()
        args.run = run_id
    out = build(args.store, args.out, run_id=args.run, signals=signals)
    print(f"dashboard: {out}")


def cmd_jupiter_snapshot(args) -> None:
    """Read-only: record Jupiter Perps custody state (utilisation, borrow parameters, caps)."""
    from .solana.jupiter_perps_data import append_snapshot, snapshot
    if args.print:
        for r in snapshot():
            print(json.dumps(r))
        return
    n = append_snapshot(args.out)
    print(f"{n} custody rows appended to {args.out}")


def cmd_data(args) -> None:
    """Download history from a source and write a coverage/quality report (research_log/data/)."""
    import json as _json

    import pandas as pd

    from .data.quality import quality_report
    from .data.sources import get_source

    out_dir = Path("research_log") / "data"
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {}
    end = pd.Timestamp.now(tz="UTC")
    for market in args.markets.split(","):
        src = get_source(f"binance_{market}")
        for sym in args.symbols.split(","):
            for tf in args.timeframes.split(","):
                df = src.ohlcv(sym, tf, args.start, end)
                key = f"binance_{market}:{sym}:{tf}"
                report[key] = quality_report(df, tf)
                if len(df):
                    df.to_csv(Path("data_cache") / f"{key.replace(':', '_')}.csv", index_label="timestamp")
                print(key, report[key].get("bars"), report[key].get("start", "")[:10], "→",
                      report[key].get("end", "")[:10], f"missing {report[key].get('missing_pct', 0)}%")
            if market == "futures":
                f = src.funding(sym, args.start, end)
                key = f"binance_futures:{sym}:funding"
                if len(f):
                    f.to_csv(Path("data_cache") / f"{key.replace(':', '_')}.csv", index_label="timestamp")
                    ann = f["funding_rate"] * (24 / f["interval_hours"].astype(float)) * 365
                    report[key] = {"start": str(f.index[0]), "end": str(f.index[-1]), "events": int(len(f)),
                                   "mean_annualized": round(float(ann.mean()), 4),
                                   "share_negative": round(float((f["funding_rate"] < 0).mean()), 3)}
                    print(key, report[key])
    path = out_dir / "binance_coverage.json"
    path.write_text(_json.dumps(report, indent=2))
    print(f"report: {path}")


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
        p.add_argument("--champion", help="champion.json from a tournament")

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

    p = sub.add_parser("tournament", help="evolve 70 theory-based agents and pick a champion")
    p.add_argument("--config")
    p.add_argument("--timeframe")
    p.add_argument("--tokens", help="comma separated Solana tokens (default: built-in universe)")
    p.add_argument("--generations", type=int, default=15)
    p.add_argument("--min-bars", type=int, default=1000, help="skip tokens with less history")
    p.add_argument("--selection", choices=["cv", "split"], default="cv",
                   help="cv: walk-forward folds (robust) | split: single train/validation split")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--null", action="store_true", help="run on shuffled noise: shows how much is luck")
    p.add_argument("--null-seed", type=int, default=0)
    p.add_argument("--no-test", action="store_true", help="do not evaluate the test period (keeps it unseen)")
    p.add_argument("--long-short", action="store_true", help="research: allow short positions (perps)")
    p.add_argument("--synthetic", action="store_true", help="offline smoke test on synthetic data")
    p.add_argument("--out", default="runs")
    p.set_defaults(func=cmd_tournament)

    p = sub.add_parser("research", help="tournament on the long Binance history (dev → validation; holdout sealed)")
    p.add_argument("--config")
    p.add_argument("--symbols", default="BTCUSDT,ETHUSDT,SOLUSDT")
    p.add_argument("--short", action="store_true", help="long/short on perps with real funding")
    p.add_argument("--leverage", type=float, default=1.0)
    p.add_argument("--target-vol", type=float, default=0.40)
    p.add_argument("--generations", type=int, default=15)
    p.add_argument("--folds", type=int, default=8)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--null", action="store_true", help="joint block-bootstrap null (no predictability)")
    p.add_argument("--null-seed", type=int, default=0)
    p.add_argument("--objective", choices=["standalone", "marginal"], default="standalone")
    p.add_argument("--core-weight", type=float, default=0.2)
    p.add_argument("--out", default="runs")
    p.set_defaults(func=cmd_research)

    p = sub.add_parser("analyze-agents", help="phase 3.1: correlation/clusters/marginal contribution (development only)")
    p.add_argument("--config")
    p.add_argument("--symbols", default="BTCUSDT,ETHUSDT,SOLUSDT")
    p.add_argument("--short", action="store_true")
    p.add_argument("--leverage", type=float, default=1.0)
    p.add_argument("--target-vol", type=float, default=0.40)
    p.add_argument("--cluster-threshold", type=float, default=0.5)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--out", default="runs")
    p.set_defaults(func=cmd_analyze_agents)

    p = sub.add_parser("holdout", help="final holdout: pre-register, evaluate once")
    p.add_argument("action", choices=["register", "evaluate", "show"])
    p.add_argument("--name")
    p.add_argument("--file")
    p.set_defaults(func=cmd_holdout)

    p = sub.add_parser("xs-tournament", help="evolve cross-sectional (token ranking) strategies")
    p.add_argument("--config")
    p.add_argument("--timeframe")
    p.add_argument("--tokens", default="SOL,JUP,RAY,ORCA,POPCAT,BONK,HNT,TRUMP,PENGU,FARTCOIN,MEW,KMNO,GOAT")
    p.add_argument("--min-bars", type=int, default=500)
    p.add_argument("--generations", type=int, default=20)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--null", action="store_true")
    p.add_argument("--null-seed", type=int, default=0)
    p.add_argument("--test", action="store_true", help="also evaluate the (once-only) test period")
    p.add_argument("--out", default="runs")
    p.set_defaults(func=cmd_xs_tournament)

    p = sub.add_parser("league", help="forward league: score frozen candidates on new data only")
    p.add_argument("action", choices=["add", "add-benchmarks", "add-engine", "add-binance-benchmarks", "add-spec",
                                          "update", "show"])
    p.add_argument("--symbols", help="Binance symbols for add-engine (default BTCUSDT,ETHUSDT,SOLUSDT)")
    p.add_argument("--short", action="store_true", help="add-engine: long/short on perps")
    p.add_argument("--leverage", type=float, default=1.0)
    p.add_argument("--target-vol", type=float, default=0.40)
    p.add_argument("--weighting", default="equal")
    p.add_argument("--band", type=float, help="add-engine: no-trade band frozen into the entry")
    p.add_argument("--file", help="champion.json (time-series or cross-sectional)")
    p.add_argument("--name")
    p.add_argument("--note")
    p.add_argument("--tokens", help="token universe frozen with the entry")
    p.add_argument("--notify", action="store_true", help="post the leaderboard to Discord")
    p.add_argument("--benchmark", help="add-spec: registered entry compared over the same candles")
    p.add_argument("--config")
    p.set_defaults(func=cmd_league)

    p = sub.add_parser("data", help="download history (Binance Public Data) + quality report")
    p.add_argument("--symbols", default="BTCUSDT,ETHUSDT,SOLUSDT")
    p.add_argument("--markets", default="spot,futures")
    p.add_argument("--timeframes", default="4h,1d")
    p.add_argument("--start", default="2017-01-01")
    p.set_defaults(func=cmd_data)

    p = sub.add_parser("dashboard", help="build the static read-only dashboard (HTML)")
    p.add_argument("action", choices=["build"])
    p.add_argument("--store", default="runs/state.sqlite", help="StateStore (SQLite) to read")
    p.add_argument("--out", default="dashboard/index.html")
    p.add_argument("--run", default=None, help="run id in the store (default: the latest)")
    p.add_argument("--backtest", choices=["development", "validation"], default=None,
                   help="first write a backtest of the registered candidate into the store")
    p.add_argument("--config", default=None)
    p.set_defaults(func=cmd_dashboard)

    p = sub.add_parser("jupiter-snapshot", help="read-only: record Jupiter Perps custody state (run hourly)")
    p.add_argument("--out", default="data/jupiter_perps/custody_snapshots.jsonl")
    p.add_argument("--print", action="store_true", help="print instead of appending")
    p.set_defaults(func=cmd_jupiter_snapshot)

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
