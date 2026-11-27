"""Event-driven backtest: replays history bar by bar through the full platform
(SignalBook -> core Engine -> simulated venue). The same Orchestrator code runs in
paper, dry-run and live mode, so what you test is what you trade. Orders fill at the
close of the decision bar (plus slippage); a decision at bar t earns the t -> t+1 move.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from ..config import Config, bars_per_year
from ..execution import PaperBroker
from ..orchestrator import Orchestrator
from .metrics import performance


@dataclass
class BacktestResult:
    curve: pd.DataFrame
    stats: dict[str, float]
    benchmark: dict[str, float]
    broker: Any

    def summary(self) -> str:
        rows = [f"{'metric':<14}{'strategy':>12}{'buy&hold':>12}"]
        for key in self.stats:
            fmt = "{:>12.2f}" if key in ("sharpe", "sortino", "calmar") else "{:>12.1%}"
            rows.append(f"{key:<14}" + fmt.format(self.stats[key]) + fmt.format(self.benchmark[key]))
        rows.append(f"{'trades':<14}{self.broker.trades:>12d}")
        rows.append(f"{'fees paid':<14}{self.broker.fees_paid:>12.2f}")
        rows.append(f"{'avg exposure':<14}{self.curve['exposure'].abs().mean():>12.1%}")
        return "\n".join(rows)


def run_backtest(df: pd.DataFrame, cfg: Config, journal_path: Path | None = None,
                 llm_client: Any | None = None) -> BacktestResult:
    if cfg.perps.enabled:
        orch = Orchestrator(cfg, journal_path=journal_path, llm_client=llm_client)  # SimPerpVenue
        broker = orch.venue
    else:
        broker = PaperBroker(cfg.execution.initial_cash, cfg.execution.fee_bps, cfg.execution.slippage_bps)
        orch = Orchestrator(cfg, broker=broker, journal_path=journal_path, llm_client=llm_client)
    start = orch.warmup
    if len(df) <= start + 10:
        raise ValueError(f"Need more than {start + 10} bars, got {len(df)}")
    records = orch.run(df, start=start)
    curve = pd.DataFrame(records).set_index("timestamp")
    bpy = bars_per_year(cfg.market.timeframe)
    bench_equity = curve["price"] / curve["price"].iloc[0] * cfg.execution.initial_cash
    return BacktestResult(curve, performance(curve["equity"], bpy), performance(bench_equity, bpy), broker)
