"""SM1 configuration: config/smart_money.toml, optionally overlaid by a local TOML file."""

from __future__ import annotations

import hashlib
import json
import tomllib
from dataclasses import asdict, dataclass, field, fields, is_dataclass
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "config" / "smart_money.toml"


@dataclass
class ApiConfig:
    info_url: str = "https://api.hyperliquid.xyz/info"
    leaderboard_url: str = "https://stats-data.hyperliquid.xyz/Mainnet/leaderboard"
    timeout_s: float = 60.0
    max_retries: int = 5
    backoff_s: float = 2.0
    weight_budget_per_min: int = 900
    page_size: dict = field(default_factory=lambda: {
        "userFillsByTime": 2000, "userNonFundingLedgerUpdates": 2000, "userFunding": 500,
        "fundingHistory": 500, "candleSnapshot": 5000})


@dataclass
class StorageConfig:
    db_path: str = "data_cache/smart_money/sm1.sqlite"


@dataclass
class DiscoveryConfig:
    max_candidates: int = 300
    max_fills_per_day: int = 500
    min_perp_vlm_month: float = 0.0
    min_history_days: int = 180
    # Candidate selection from the leaderboard (never by volume: volume selects market makers).
    rank_window: str = "allTime"          # day | week | month | allTime: rank by this window's pnl
    min_account_value: float = 10_000.0
    min_rank_pnl: float = 0.0             # pnl in rank_window must be strictly above this
    fill_probe_hours: int = 24            # screen: one userFillsByTime page over this look-back


@dataclass
class CollectConfig:
    position_poll_s: int = 120
    market_snapshot_s: int = 300
    max_traders: int = 100                # tracked = eligible screened traders (+ manual), best rank first
    discovery_s: int = 86_400             # leaderboard + screen
    trader_refresh_s: int = 1_800         # fills, ledger, funding per tracked trader
    market_refresh_s: int = 3_600         # fundingHistory + candles per coin
    perp_dexs_s: int = 86_400
    slice_pages: int = 3                  # pages per work unit, so position polls are never starved
    fills_backfill_start_ms: int = 0      # first fill backfill starts here (0 = from the beginning)
    coverage_tolerance_days: float = 1.0  # oldest fill vs account start for complete=1
    funding_history_backfill_days: int = 60
    candle_interval: str = "1h"
    candle_backfill_bars: int = 5000      # the API only keeps the most recent 5000 candles
    market_coins: list = field(default_factory=list)  # empty = all listed main-dex perps
    max_errors_in_stats: int = 200
    retry_after_error_s: int = 900
    account_history_backfill_days: int = 180


@dataclass
class ReconstructConfig:
    # Tolerances for comparing position sizes (decimal strings, parsed as Decimal).
    # Two sizes match when |a - b| <= max(abs_tol, rel_tol * max(|a|, |b|)).
    rel_tol: str = "1e-9"
    abs_tol: str = "1e-12"


@dataclass
class SmartMoneyConfig:
    api: ApiConfig = field(default_factory=ApiConfig)
    storage: StorageConfig = field(default_factory=StorageConfig)
    discovery: DiscoveryConfig = field(default_factory=DiscoveryConfig)
    collect: CollectConfig = field(default_factory=CollectConfig)
    reconstruct: ReconstructConfig = field(default_factory=ReconstructConfig)

    def digest(self) -> str:
        """Stable hash of the effective config, stored with every collection run."""
        blob = json.dumps(asdict(self), sort_keys=True).encode()
        return hashlib.sha256(blob).hexdigest()[:16]


def _merge(obj, data: dict) -> None:
    known = {f.name for f in fields(obj)}
    for key, value in data.items():
        if key not in known:
            raise ValueError(f"unknown smart_money config key {key!r} in {type(obj).__name__}")
        current = getattr(obj, key)
        if is_dataclass(current) and isinstance(value, dict):
            _merge(current, value)
        elif isinstance(current, dict) and isinstance(value, dict):
            current.update(value)
        else:
            setattr(obj, key, value)


def load_config(path: str | Path | None = None) -> SmartMoneyConfig:
    cfg = SmartMoneyConfig()
    if DEFAULT_PATH.exists():
        _merge(cfg, tomllib.loads(DEFAULT_PATH.read_text(encoding="utf-8")))
    if path:
        _merge(cfg, tomllib.loads(Path(path).read_text(encoding="utf-8")))
    return cfg
