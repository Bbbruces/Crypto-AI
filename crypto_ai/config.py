"""Typed configuration loaded from TOML."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any

DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config" / "default.toml"


@dataclass
class MarketConfig:
    exchange: str = "binance"
    symbol: str = "BTC/USDT"
    timeframe: str = "1h"
    source: str = "synthetic"
    csv_path: str = ""
    bars: int = 4000


@dataclass
class StrategiesConfig:
    enabled: list[str] = field(
        default_factory=lambda: ["momentum", "mean_reversion", "breakout", "trend_ma"]
    )
    lookback_window: int = 300


@dataclass
class PortfolioConfig:
    perf_halflife: int = 168
    min_weight: float = 0.05
    regime_tilt: float = 0.5


@dataclass
class RiskConfig:
    target_annual_vol: float = 0.40
    max_leverage: float = 1.0
    allow_short: bool = False
    max_drawdown: float = 0.25
    cooldown_bars: int = 48
    rebalance_threshold: float = 0.05


@dataclass
class ExecutionConfig:
    mode: str = "paper"
    initial_cash: float = 10_000.0
    fee_bps: float = 10.0
    slippage_bps: float = 5.0


@dataclass
class LLMConfig:
    enabled: bool = False
    model: str = "claude-opus-5-5"
    effort: str = "medium"
    interval_bars: int = 24


@dataclass
class Config:
    market: MarketConfig = field(default_factory=MarketConfig)
    strategies: StrategiesConfig = field(default_factory=StrategiesConfig)
    portfolio: PortfolioConfig = field(default_factory=PortfolioConfig)
    risk: RiskConfig = field(default_factory=RiskConfig)
    execution: ExecutionConfig = field(default_factory=ExecutionConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)


def _merge(obj: Any, data: dict[str, Any]) -> Any:
    known = {f.name: f for f in fields(obj)}
    for key, value in data.items():
        if key not in known:
            raise ValueError(f"Unknown config key: {key!r} in {type(obj).__name__}")
        current = getattr(obj, key)
        if is_dataclass(current) and isinstance(value, dict):
            _merge(current, value)
        else:
            setattr(obj, key, value)
    return obj


def load_config(path: str | Path | None = None) -> Config:
    """Load defaults, then overlay the given TOML file (if any)."""
    cfg = Config()
    if DEFAULT_CONFIG.exists():
        _merge(cfg, tomllib.loads(DEFAULT_CONFIG.read_text()))
    if path:
        _merge(cfg, tomllib.loads(Path(path).read_text()))
    return cfg


BARS_PER_YEAR = {
    "1m": 525_600, "5m": 105_120, "15m": 35_040, "30m": 17_520,
    "1h": 8_760, "2h": 4_380, "4h": 2_190, "6h": 1_460, "12h": 730, "1d": 365,
}


def bars_per_year(timeframe: str) -> int:
    try:
        return BARS_PER_YEAR[timeframe]
    except KeyError as exc:
        raise ValueError(f"Unsupported timeframe {timeframe!r}") from exc
