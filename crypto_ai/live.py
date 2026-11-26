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
    broker = build_broker(cfg)
    orch = Orchestrator(cfg, broker=broker, journal_path=run_dir / "journal.jsonl")
    bars = max(orch.warmup, cfg.strategies.lookback_window) + 50
    stop_file = run_dir / "STOP"
    log.info("mode=%s market=%s %s; kill switch: touch %s", cfg.execution.mode, cfg.market.symbol,
             cfg.market.timeframe, stop_file)
    last_bar = None
    done = 0
    while iterations is None or done < iterations:
        if stop_file.exists():
            log.warning("STOP file found, halting")
            return
        try:
            df = _latest_closed(cfg, bars, run_dir)
        except Exception as exc:  # transient data errors should not kill the loop
            log.warning("market data unavailable: %s", exc)
            df = None
        if df is not None and len(df) and df.index[-1] != last_bar:
            if last_bar is None:
                # Warm the agents' internal state (performance, vol, regime) on history
                # without trading, then act on the latest bar only.
                real_broker, orch.execution.broker = orch.execution.broker, PaperBroker(0.0)
                if orch.llm is not None:
                    orch.llm.active = False
                for i in range(orch.warmup, len(df) - 1):
                    orch.step(df.iloc[: i + 1])
                orch.execution.broker = real_broker
                if orch.llm is not None:
                    orch.llm.active = True
            last_bar = df.index[-1]
            state = orch.step(df)
            log.info("%s price=%.4f equity=%.2f regime=%s target=%.2f exposure=%.2f",
                     state["timestamp"], state["price"], state["equity"], state["regime"],
                     state["target"], state["exposure"])
            done += 1
        if iterations is None or done < iterations:
            time.sleep(poll_seconds)
