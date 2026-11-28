"""Forward loop: runs the agent network on every newly closed candle.

Modes (cfg.execution.mode):
  paper   — simulated fills at candle close (no external calls besides market data)
  dry_run — simulated ledger, but real Jupiter quotes for every trade (nothing signed)
  live    — real swaps from the bot wallet

Create a file named STOP in the run directory to halt the loop (kill switch).
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

from .config import Config
from .data import fetch_geckoterminal, load_ohlcv
from .execution import Broker, PaperBroker
from .notify import notifier_from_env
from .orchestrator import Orchestrator

log = logging.getLogger(__name__)


def build_broker(cfg: Config) -> Broker:
    mode = cfg.execution.mode
    if mode == "paper":
        return PaperBroker(cfg.execution.initial_cash, cfg.execution.fee_bps, cfg.execution.slippage_bps)
    if mode in ("dry_run", "live"):
        from .solana.broker import SolanaBroker, SolanaLimits
        from .solana.rpc import SolanaRPC

        s = cfg.solana
        limits = SolanaLimits(s.base_mint, s.quote_mint, s.slippage_bps, s.max_trade_usd,
                              s.max_position_usd, s.min_trade_usd, s.max_price_impact_pct,
                              s.max_price_deviation_bps, s.gas_reserve_sol, s.max_priority_lamports)
        keypair = None
        if mode == "live":
            from .solana.wallet import load_keypair

            keypair = load_keypair()
        return SolanaBroker(limits, mode=mode, initial_cash=cfg.execution.initial_cash,
                            keypair=keypair, rpc=SolanaRPC(s.rpc_url))
    raise ValueError(f"unknown execution mode {mode!r}")


def _latest_closed(cfg: Config, bars: int, run_dir: Path):
    m = cfg.market
    if m.source == "geckoterminal":
        return fetch_geckoterminal(m.network, m.pool, m.timeframe, bars, max_age_s=60)
    df = load_ohlcv(m)
    return df.iloc[:-1]  # ccxt/csv: last candle may still be forming


def run_forward(cfg: Config, run_dir: Path, iterations: int | None = None, poll_seconds: int = 60) -> None:
    notifier = notifier_from_env(cfg.notifications.mention) if cfg.notifications.enabled else None
    broker = build_broker(cfg)
    orch = Orchestrator(cfg, broker=broker, journal_path=run_dir / "journal.jsonl", notifier=notifier)
    from .monitoring.store import StateStore  # dashboard data (read-only for the dashboard)
    store = StateStore(run_dir / "state.sqlite")
    store.attach(orch, run_dir.name, cfg.execution.mode, f"{cfg.market.symbol} {cfg.market.timeframe}",
                 flush_every_bar=True)
    label = f"{cfg.market.symbol} {cfg.market.timeframe} ({cfg.execution.mode})"
    try:
        _loop(cfg, orch, run_dir, iterations, poll_seconds, notifier, label)
    except KeyboardInterrupt:
        if notifier:
            notifier.send(f"⏹️ Bot gestopt: {label}", "Handmatig gestopt (Ctrl+C).")
        raise
    except Exception as exc:
        if notifier:
            notifier.send(f"💥 Bot gecrasht: {label}", f"{type(exc).__name__}: {exc}"[:1500],
                          level="error", mention=True)
        raise


def _loop(cfg, orch, run_dir, iterations, poll_seconds, notifier, label) -> None:
    bars = 20_000  # all available history: signals are computed on the full history, as in research
    stop_file = run_dir / "STOP"
    log.info("mode=%s market=%s %s; kill switch: touch %s", cfg.execution.mode, cfg.market.symbol,
             cfg.market.timeframe, stop_file)
    if notifier:
        notifier.send(f"▶️ Bot gestart: {label}", f"Noodstop: `touch {stop_file}`")
    last_bar = None
    done = 0
    failures = 0
    while iterations is None or done < iterations:
        if stop_file.exists():
            log.warning("STOP file found, halting")
            if notifier:
                notifier.send(f"⏹️ Noodstop geactiveerd: {label}", "STOP-bestand gevonden; de bot is gestopt.",
                              level="warning", mention=True)
            return
        try:
            df = _latest_closed(cfg, bars, run_dir)
            failures = 0
        except Exception as exc:  # transient data errors should not kill the loop
            log.warning("market data unavailable: %s", exc)
            df = None
            failures += 1
            if failures == 5 and notifier:
                notifier.send("⚠️ Geen marktdata", f"5 keer achter elkaar mislukt: {exc}"[:1500], level="warning")
        if df is not None and len(df) and df.index[-1] != last_bar:
            if last_bar is None:
                # Warm the engine's state (agent performance, volatility, regime) on history
                # without trading or notifying, then act on the latest bar only.
                quiet = [a for a in (orch.llm, orch.notifier) if a is not None]
                for agent in quiet:
                    agent.active = False
                journal, orch.bus.journal_path = orch.bus.journal_path, None  # warm-up is not a decision
                orch.run(df.iloc[:-1], trade=False)
                orch.bus.journal_path = journal
                for agent in quiet:
                    agent.active = True
            last_bar = df.index[-1]
            state = orch.step(df)
            log.info("%s price=%.4f equity=%.2f regime=%s target=%.2f exposure=%.2f",
                     state["timestamp"], state["price"], state["equity"], state["regime"],
                     state["target"], state["exposure"])
            done += 1
        if iterations is None or done < iterations:
            time.sleep(poll_seconds)
