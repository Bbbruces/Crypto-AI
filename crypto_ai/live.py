"""Forward running loop for paper or live trading on real exchange data."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from .config import Config
from .data import fetch_ccxt_ohlcv
from .execution import CcxtBroker, PaperBroker
from .orchestrator import Orchestrator

log = logging.getLogger(__name__)


def run_forward(cfg: Config, run_dir: Path, iterations: int | None = None,
                sandbox: bool = True, poll_seconds: int = 30) -> None:
    m = cfg.market
    if cfg.execution.mode == "live":
        broker = CcxtBroker(m.exchange, m.symbol, sandbox=sandbox)
    else:
        broker = PaperBroker(cfg.execution.initial_cash, cfg.execution.fee_bps, cfg.execution.slippage_bps)
    orch = Orchestrator(cfg, broker=broker, journal_path=run_dir / "journal.jsonl")
    bars = max(orch.warmup, cfg.strategies.lookback_window) + 50
    last_bar = None
    done = 0
    while iterations is None or done < iterations:
        df = fetch_ccxt_ohlcv(m.exchange, m.symbol, m.timeframe, bars + 1, cache_dir=run_dir)
        closed = df.iloc[:-1]  # the last candle is still forming
        if closed.index[-1] != last_bar:
            last_bar = closed.index[-1]
            state = orch.step(closed)
            log.info("%s price=%.2f equity=%.2f regime=%s target=%.2f exposure=%.2f",
                     state["timestamp"], state["price"], state["equity"], state["regime"],
                     state["target"], state["exposure"])
            done += 1
        if iterations is None or done < iterations:
            time.sleep(poll_seconds)
