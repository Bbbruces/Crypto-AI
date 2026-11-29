"""Typed configuration loaded from TOML."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any

DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config" / "default.toml"


@dataclass
class MarketConfig:
    exchange: str = ""
    symbol: str = "SOL/USDC"
    timeframe: str = "4h"
    source: str = "synthetic"
    network: str = "solana"
    pool: str = "Czfq3xZZDmsdGdUyrNLtRhGc47cXcZtLG4crryfu44zE"  # Orca SOL/USDC
    csv_path: str = ""
    bars: int = 4000


@dataclass
class StrategiesConfig:
    enabled: list[str] = field(
        default_factory=lambda: ["momentum", "mean_reversion", "breakout", "trend_ma"]
    )
    lookback_window: int = 300
    champion_file: str = ""   # tournament output; overrides `enabled` when set


@dataclass
class EnsembleConfig:
    """Used only with portfolio.weighting = "ensemble" (see core/ensemble.py)."""
    method: str = "mean"          # mean | trimmed_mean | median | cluster_vote | quality_cluster_vote
    members: list = field(default_factory=list)          # agent labels; empty = every agent that signals
    member_weights: dict = field(default_factory=dict)   # label -> weight (default 1)
    trim: float = 0.2             # trimmed_mean: share dropped at EACH end
    clusters: dict = field(default_factory=dict)         # label -> cluster id (cluster methods)
    cluster_weights: dict = field(default_factory=dict)  # cluster id -> weight, fixed before use;
                                                         # empty + quality_cluster_vote = online quality
    quality_halflife: int = 168   # online quality: EWMA half-life in bars
    quality_min_obs: int = 500    # online quality: bars before a cluster's record counts
    on_missing: str = "zero"      # member without a valid signal: "zero" (neutral, weights unchanged)
                                  # or "exclude" (weight 0, the rest renormalised); always reported


@dataclass
class PortfolioConfig:
    perf_halflife: int = 168
    min_weight: float = 0.05
    regime_tilt: float = 0.5
    weighting: str = "adaptive"  # adaptive (performance + regime) | equal | robust | ensemble
    ensemble: EnsembleConfig = field(default_factory=EnsembleConfig)


@dataclass
class RiskConfig:
    target_annual_vol: float = 0.40
    max_leverage: float = 1.0
    allow_short: bool = False
    max_drawdown: float = 0.15      # soft breaker: flatten + cooldown, then resume (peak resets)
    cooldown_bars: int = 48
    halt_drawdown: float = 0.25     # HARD stop from the all-time high: flat until a human resets it
    rebalance_threshold: float = 0.15
    high_vol_haircut: float = 0.5      # exposure multiplier in the high_vol regime
    gross_drift_tolerance: float = 0.02  # rebalance when drift pushes gross exposure this far over the cap
    band_mode: str = "absolute"        # absolute | relative | dynamic (see core/execution.py)
    band_k: float = 2.0                # scale of the dynamic band
    intrabar_stops: bool = False       # check the drawdown stops on sub-bars (e.g. 15m) inside each bar
    forced_exit_slippage_bps: float = 50.0  # extra slippage on intrabar stop exits (forced, fast market)


@dataclass
class ExecutionConfig:
    mode: str = "paper"
    initial_cash: float = 1_000.0
    fee_bps: float = 10.0
    slippage_bps: float = 5.0


@dataclass
class SolanaConfig:
    rpc_url: str = "https://api.mainnet-beta.solana.com"
    base_mint: str = "So11111111111111111111111111111111111111112"
    quote_mint: str = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
    slippage_bps: int = 50
    max_trade_usd: float = 100.0
    max_position_usd: float = 1_000.0
    min_trade_usd: float = 5.0
    max_price_impact_pct: float = 0.5
    max_price_deviation_bps: float = 300.0
    gas_reserve_sol: float = 0.05
    max_priority_lamports: int = 1_000_000


@dataclass
class PerpsConfig:
    """Perpetual futures (long/short with leverage). Simulation only until a live perp
    venue is built; the hard ceiling below is a user decision (2026-11-27)."""
    enabled: bool = False
    max_leverage: float = 5.0         # absolute ceiling, never exceeded
    leverage: float = 1.0             # cap used in backtest/paper; live follows the evidence ladder
    taker_fee_bps: float = 5.0
    slippage_bps: float = 5.0
    funding_rate_annual: float = 0.10
    funding_mode: str = "pessimistic"  # pessimistic: longs AND shorts pay | signed: longs pay, shorts receive
    maintenance_margin: float = 0.05  # fraction of notional (calibrate per venue)
    liquidation_fee: float = 0.01     # fraction of notional lost when liquidated
    min_liq_distance_vol: float = 3.0  # liquidation must be >= this many daily st.devs away
    venue: str = "generic"            # generic (cross-margin model) | jupiter (Jupiter Perps JLP markets)
    jupiter_borrow_rate_annual: float = 0.14
    funding_files: dict = field(default_factory=dict)  # asset -> funding CSV (historical funding, generic venue)


@dataclass
class LLMConfig:
    enabled: bool = False
    model: str = "claude-opus-5-5"
    effort: str = "medium"
    interval_bars: int = 24


@dataclass
class NotificationsConfig:
    enabled: bool = True          # only active when DISCORD_WEBHOOK_URL is set
    on_regime_change: bool = True
    summary_every_bars: int = 6   # 6 x 4h = daily
    mention: str = ""             # e.g. "<@123456789>" or "<@&roleid>" for critical alerts


@dataclass
class Config:
    market: MarketConfig = field(default_factory=MarketConfig)
    strategies: StrategiesConfig = field(default_factory=StrategiesConfig)
    portfolio: PortfolioConfig = field(default_factory=PortfolioConfig)
    risk: RiskConfig = field(default_factory=RiskConfig)
    execution: ExecutionConfig = field(default_factory=ExecutionConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    solana: SolanaConfig = field(default_factory=SolanaConfig)
    perps: PerpsConfig = field(default_factory=PerpsConfig)
    notifications: NotificationsConfig = field(default_factory=NotificationsConfig)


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
