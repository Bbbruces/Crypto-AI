"""Forward league: frozen candidates, scored only on data that arrives AFTER they were
registered. That data cannot have influenced any tournament, so it is the one test
that cannot be overfitted.

Candidates are re-simulated on the full history at every update (all signals are
causal, so this equals paper trading at candle closes), but only returns after
``registered_at`` count.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ..strategies import build_strategy
from .engines import ENGINES, LATEST
from .stats import sharpe_pvalue
from .xsection import XS_REGISTRY

LEAGUE_FILE = Path("forward") / "league.json"


@dataclass
class Entry:
    name: str
    kind: str                    # timeseries | cross_sectional | benchmark
    spec: dict[str, Any]
    tokens: list[str]
    timeframe: str
    registered_at: str           # last closed bar at registration (UTC)
    note: str = ""
    engine_version: int = 1      # simulation rules this entry is scored with (frozen)
    created: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))
    # registration fingerprints (optional; entries registered before 29-11-2026 do not have them)
    code_hash: str = ""          # sha256 over the code that scores the entry (see CODE_FILES)
    spec_hash: str = ""          # sha256 of the canonical JSON of `spec`
    config_snapshot: dict[str, Any] = field(default_factory=dict)  # fully resolved config at registration
    benchmark: str = ""          # name of the entry it is compared with over the same candles


OPTIONAL_FIELDS = ("code_hash", "spec_hash", "config_snapshot", "benchmark")
ROOT = Path(__file__).resolve().parents[2]
CODE_FILES = ("crypto_ai/core/*.py", "crypto_ai/strategies/*.py", "crypto_ai/orchestrator.py", "crypto_ai/config.py",
              "crypto_ai/agents/*.py", "crypto_ai/research/league.py")


def code_manifest(root: Path = ROOT) -> dict[str, str]:
    """sha256 per source file that determines how an engine entry is scored."""
    files = sorted({f for pat in CODE_FILES for f in root.glob(pat)})
    return {str(f.relative_to(root)): hashlib.sha256(f.read_bytes()).hexdigest() for f in files}


def code_hash(root: Path = ROOT) -> str:
    return hashlib.sha256(json.dumps(code_manifest(root), sort_keys=True).encode()).hexdigest()


def spec_hash(spec: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(spec, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def load_league(path: Path = LEAGUE_FILE) -> list[Entry]:
    if not path.exists():
        return []
    return [Entry(**e) for e in json.loads(path.read_text())]


def _record(e: Entry) -> dict[str, Any]:
    d = asdict(e)
    for k in OPTIONAL_FIELDS:          # older entries are written back byte-for-byte as before
        if not d.get(k):
            d.pop(k, None)
    return d


def save_league(entries: list[Entry], path: Path = LEAGUE_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([_record(e) for e in entries], indent=2))


def register(entry: Entry, path: Path = LEAGUE_FILE) -> None:
    entries = load_league(path)
    if any(e.name == entry.name for e in entries):
        raise ValueError(f"a candidate named {entry.name!r} is already registered (entries are frozen)")
    entries.append(entry)
    save_league(entries, path)


def register_engine(name: str, spec: dict[str, Any], note: str, benchmark: str, path: Path = LEAGUE_FILE,
                    histories: dict[str, pd.DataFrame] | None = None) -> Entry:
    """Freeze and register an engine-v2 candidate: spec, resolved config, code and spec hashes,
    benchmark. Forward scoring starts after the last closed bar available NOW, so no forward
    candle can have been seen before the entry was frozen."""
    from .engines import ENGINE_V2
    entries = {e.name: e for e in load_league(path)}
    if name in entries:
        raise ValueError(f"a candidate named {name!r} is already registered (entries are frozen)")
    if benchmark and benchmark not in entries:
        raise ValueError(f"benchmark {benchmark!r} is not a registered entry")
    hist = histories or binance_histories(spec["symbols"], "futures" if spec.get("perps") else "spot")
    last = str(min(d.index[-1] for d in hist.values()))
    snapshot = config_snapshot(spec)
    snapshot["_code_manifest"] = code_manifest()
    entry = Entry(name, "engine", spec, [], "4h", last, note, engine_version=ENGINE_V2, code_hash=code_hash(),
                  spec_hash=spec_hash(spec), config_snapshot=snapshot, benchmark=benchmark)
    register(entry, path)
    return entry


def verify_entry(e: Entry) -> dict[str, bool]:
    """Is the entry still scored by the code and spec it was frozen with?"""
    return {"spec_unchanged": (not e.spec_hash) or spec_hash(e.spec) == e.spec_hash,
            "code_unchanged": (not e.code_hash) or code_hash() == e.code_hash}


def entry_returns(e: Entry, universe: dict[str, pd.DataFrame], sim) -> tuple[pd.Series, pd.Series]:
    """Full-history net returns and exposure of one candidate on its own token list,
    computed with the frozen engine version the entry was registered under."""
    eng = ENGINES[e.engine_version]
    sim = eng.SimConfig(**{k: getattr(sim, k) for k in eng.SimConfig.__dataclass_fields__})
    positions, pnl, Panel, combined_score, simulate_xs = (eng.positions, eng.pnl, eng.Panel,
                                                          eng.combined_score, eng.simulate_xs)
    uni = {s: universe[s] for s in e.tokens if s in universe}
    if e.kind == "timeseries":
        strategies = [build_strategy(m) for m in e.spec["strategies"]]
        rets, expo = {}, {}
        for sym, df in uni.items():
            sig = np.mean([s.signals(df).to_numpy() for s in strategies], axis=0)
            sig[: max(s.warmup for s in strategies)] = 0
            close = df["close"].to_numpy()
            pos = positions(sig, close, sim)
            rets[sym] = pd.Series(pnl(pos, close, sim.cost_bps), index=df.index)
            expo[sym] = pd.Series(pos, index=df.index)
        return pd.DataFrame(rets).mean(axis=1, skipna=True), pd.DataFrame(expo).mean(axis=1, skipna=True)
    if e.kind == "cross_sectional":
        panel = Panel.from_universe(uni)
        factors = [XS_REGISTRY[f["name"]](**f["params"]) for f in e.spec["factors"]]
        ranks = [combined_score([f], panel) for f in factors]
        score = sum(ranks[1:], ranks[0]) / len(ranks)
        return simulate_xs(score, panel, e.spec["portfolio"], sim.bars_per_year, sim.target_vol, sim.cost_bps)
    if e.kind == "benchmark":
        close = pd.DataFrame({s: d["close"] for s, d in uni.items()}).sort_index()
        r = close.pct_change().mean(axis=1, skipna=True).fillna(0)
        if e.spec.get("type") == "cash":
            r = r * 0
        return r, pd.Series(0.0 if e.spec.get("type") == "cash" else 1.0, index=r.index)
    raise ValueError(f"unknown kind {e.kind}")


def binance_histories(symbols: list[str], market: str = "spot", timeframe: str = "4h",
                      end=None) -> dict[str, pd.DataFrame]:
    """Full Binance history per symbol (perps: spot before the perpetual existed)."""
    from ..data.sources.binance_vision import BinanceVision
    end = pd.Timestamp.now(tz="UTC") if end is None else pd.Timestamp(end)
    out = {}
    for sym in symbols:
        spot = BinanceVision("spot").ohlcv(sym, timeframe, "2017-01-01", end)
        df = spot
        if market == "futures":
            fut = BinanceVision("futures").ohlcv(sym, timeframe, "2019-09-01", end)
            df = pd.concat([spot[spot.index < fut.index[0]], fut]) if len(fut) else spot
        df = df[["open", "high", "low", "close", "volume"]]
        out[sym.replace("USDT", "")] = df[~df.index.duplicated(keep="last")].sort_index()
    return out


# Configuration in force when the first engine-v2 entries were frozen (2026-11-27). Applied to
# every engine-v2 entry before its own spec overrides, so later changes to config/default.toml
# never re-score frozen candidates.
V2_FROZEN_DEFAULTS = {
    "risk": {"target_annual_vol": 0.40, "max_leverage": 1.0, "allow_short": False, "max_drawdown": 0.15,
             "cooldown_bars": 48, "halt_drawdown": 0.25, "rebalance_threshold": 0.15, "gross_drift_tolerance": 0.02,
             "high_vol_haircut": 0.5, "band_mode": "absolute", "band_k": 2.0,
             "intrabar_stops": False},
    "execution": {"fee_bps": 10.0, "slippage_bps": 5.0},
    "perps": {"enabled": False, "max_leverage": 5.0, "leverage": 1.0, "taker_fee_bps": 5.0, "slippage_bps": 5.0,
              "funding_rate_annual": 0.10, "funding_mode": "pessimistic", "maintenance_margin": 0.05,
              "liquidation_fee": 0.01, "min_liq_distance_vol": 3.0, "venue": "generic"},
    "portfolio": {"weighting": "equal", "perf_halflife": 168, "min_weight": 0.05, "regime_tilt": 0.5},
}


def _apply(cfg, overrides: dict) -> None:
    for section, values in overrides.items():
        for k, v in values.items():
            setattr(getattr(cfg, section), k, v)


def engine_config(spec: dict[str, Any]):
    """The fully resolved configuration an engine-v2 entry runs with (frozen defaults + its spec)."""
    from ..config import load_config

    cfg = load_config()
    _apply(cfg, V2_FROZEN_DEFAULTS)
    _apply(cfg, spec.get("config", {}))
    cfg.strategies.enabled = list(spec["strategies"])
    cfg.portfolio.weighting = spec.get("weighting", "equal")
    cfg.risk.target_annual_vol = spec.get("target_vol", cfg.risk.target_annual_vol)
    return cfg


def config_snapshot(spec: dict[str, Any]) -> dict[str, Any]:
    cfg = engine_config(spec)
    return json.loads(json.dumps(asdict(cfg), default=str))


def engine_returns(e: Entry, histories: dict[str, pd.DataFrame]) -> tuple[pd.Series, pd.Series]:
    """Engine v2: the frozen spec runs through the real core engine (Orchestrator), exactly as
    paper/live would: warm-up without orders up to registration, trading afterwards, stops on."""
    r = engine_run(e, histories)
    return r["returns"], r["exposure"]


def engine_run(e: Entry, histories: dict[str, pd.DataFrame]) -> dict[str, Any]:
    """engine_returns plus the venue's trading totals AFTER registration (turnover and costs)."""
    from ..core.venue import SimPerpVenue, SimSpotVenue
    from ..orchestrator import Orchestrator

    spec = e.spec
    cfg = engine_config(spec)
    cap = float(spec.get("initial_cash", 10_000.0))
    if spec.get("perps"):
        cfg.perps.enabled, cfg.perps.leverage = True, float(spec.get("leverage", 1.0))
        pp = cfg.perps
        venue = SimPerpVenue(cap, pp.taker_fee_bps, pp.slippage_bps, pp.funding_rate_annual, 2190, pp.funding_mode,
                             pp.maintenance_margin, pp.liquidation_fee)
    else:
        venue = SimSpotVenue(cap, cfg.execution.fee_bps, cfg.execution.slippage_bps)
    orch = Orchestrator(cfg, venue=venue)
    orch.asset = next(iter(histories))
    start = pd.Timestamp(e.registered_at)
    at_start: dict[str, float] = {}

    def snap(state):  # venue totals at the last bar before forward trading starts
        if pd.Timestamp(state["timestamp"]) <= start:
            at_start.update(traded=getattr(venue, "traded_notional", 0.0), fees=getattr(venue, "fees_paid", 0.0),
                            slippage=getattr(venue, "slippage_paid", 0.0), funding=getattr(venue, "funding_paid", 0.0))

    states = orch.run(histories, start=0, trade_after=start, on_step=snap)
    idx = pd.DatetimeIndex([s["timestamp"] for s in states])
    eq = pd.Series([s["equity"] for s in states], index=idx)
    expo = pd.Series([s["exposure"] for s in states], index=idx)
    return {"returns": eq.pct_change().fillna(0.0), "exposure": expo, "equity": eq,
            "traded": getattr(venue, "traded_notional", 0.0) - at_start.get("traded", 0.0),
            "costs": (getattr(venue, "fees_paid", 0.0) - at_start.get("fees", 0.0)
                      + getattr(venue, "slippage_paid", 0.0) - at_start.get("slippage", 0.0)
                      + max(getattr(venue, "funding_paid", 0.0) - at_start.get("funding", 0.0), 0.0))}


def binance_benchmark_returns(e: Entry, histories: dict[str, pd.DataFrame]) -> tuple[pd.Series, pd.Series]:
    close = pd.DataFrame({s: d["close"] for s, d in histories.items()}).sort_index()
    r = close.pct_change().mean(axis=1, skipna=True).fillna(0)
    if e.spec.get("type") == "cash":
        r = r * 0
    return r, pd.Series(0.0 if e.spec.get("type") == "cash" else 1.0, index=r.index)


def _actual(ret: pd.Series, bpy: int) -> dict[str, float]:
    """Realised forward figures (actual results, not rescaled)."""
    r = ret.to_numpy()
    if len(r) < 2:
        return {"cagr": 0.0, "realized_vol": 0.0}
    eq = np.cumprod(1 + r)
    years = len(r) / bpy
    return {"cagr": float(eq[-1] ** (1 / years) - 1) if eq[-1] > 0 else -1.0,
            "realized_vol": float(r.std() * math.sqrt(bpy))}


def vol_normalised(ret: pd.Series, bench: pd.Series, bpy: int) -> dict[str, float]:
    """COMPARISON MEASURE ONLY: the candidate's returns scaled to the benchmark's realised
    volatility over the same candles. Not a result anyone earned."""
    both = pd.concat([ret, bench], axis=1, join="inner").fillna(0.0)
    if len(both) < 2 or both.iloc[:, 0].std() == 0:
        return {"volnorm_return": float("nan"), "volnorm_max_dd": float("nan")}
    x = both.iloc[:, 0] * (both.iloc[:, 1].std() / both.iloc[:, 0].std())
    eq = (1 + x).cumprod()
    return {"volnorm_return": float(eq.iloc[-1] - 1), "volnorm_max_dd": float((1 - eq / eq.cummax()).max())}


def standings(entries: list[Entry], universe: dict[str, pd.DataFrame], sim) -> pd.DataFrame:
    rows = []
    hist_cache: dict[tuple, dict] = {}
    series: dict[str, pd.Series] = {}
    extra: dict[str, dict[str, float]] = {}
    for e in entries:
        metrics = ENGINES[min(e.engine_version, max(ENGINES))].metrics
        traded = costs = float("nan")
        if e.kind in ("engine", "binance_benchmark"):
            key = (tuple(e.spec["symbols"]), "futures" if e.spec.get("perps") else "spot")
            if key not in hist_cache:
                hist_cache[key] = binance_histories(list(key[0]), key[1])
            if e.kind == "engine":
                run = engine_run(e, hist_cache[key])
                ret, expo, traded, costs = run["returns"], run["exposure"], run["traded"], run["costs"]
                eq = run["equity"]
            else:
                ret, expo = binance_benchmark_returns(e, hist_cache[key])
        else:
            ret, expo = entry_returns(e, universe, sim)
        start = pd.Timestamp(e.registered_at)
        fwd, fexpo = ret[ret.index > start], expo[expo.index > start]
        series[e.name] = fwd
        m = metrics(fwd.to_numpy(), fexpo.to_numpy(), sim.bars_per_year) if len(fwd) > 1 else \
            {"ret": 0.0, "sharpe": 0.0, "maxdd": 0.0, "exposure": 0.0, "trades": 0}
        a = _actual(fwd, sim.bars_per_year)
        years = len(fwd) / sim.bars_per_year
        avg_eq = float(eq[eq.index > start].mean()) if e.kind == "engine" and len(fwd) else float("nan")
        extra[e.name] = {"cagr": a["cagr"], "realized_vol": a["realized_vol"],
                         "turnover_per_year": traded / avg_eq / years if years > 0 and avg_eq == avg_eq and avg_eq > 0 else float("nan"),
                         "costs": costs}
        rows.append({"name": e.name, "kind": e.kind, "engine": e.engine_version, "since": start, "bars": len(fwd),
                     "days": round(len(fwd) * 365 / sim.bars_per_year, 1),
                     "return": m["ret"], "sharpe": m["sharpe"], "max_dd": m["maxdd"],
                     "exposure": m["exposure"], "p_value": sharpe_pvalue(fwd.to_numpy()) if len(fwd) > 10 else 1.0,
                     "note": e.note})
    table = pd.DataFrame(rows)
    # actual figures (all entries) and, separately, the comparison with the benchmark over the SAME candles
    for col in ("cagr", "realized_vol", "turnover_per_year", "costs"):
        table[col] = [extra[n][col] for n in table["name"]]
    bench_of = {e.name: e.benchmark for e in entries}
    for col in ("benchmark", "bench_return", "bench_sharpe", "bench_max_dd", "bench_realized_vol",
                "volnorm_return", "volnorm_max_dd"):
        table[col] = float("nan") if col != "benchmark" else ""
    for i, n in enumerate(table["name"]):
        b = bench_of.get(n)
        if not b or b not in series:
            continue
        cand = series[n]
        bench = series[b][series[b].index > pd.Timestamp(table.at[i, "since"])].reindex(cand.index).dropna()
        cand = cand.reindex(bench.index)
        bm = ENGINES[max(ENGINES)].metrics(bench.to_numpy(), np.ones(len(bench)), sim.bars_per_year) if len(bench) > 1 else \
            {"ret": 0.0, "sharpe": 0.0, "maxdd": 0.0}
        table.at[i, "benchmark"] = b
        table.loc[i, ["bench_return", "bench_sharpe", "bench_max_dd"]] = [bm["ret"], bm["sharpe"], bm["maxdd"]]
        table.at[i, "bench_realized_vol"] = _actual(bench, sim.bars_per_year)["realized_vol"]
        vn = vol_normalised(cand, bench, sim.bars_per_year)
        table.at[i, "volnorm_return"], table.at[i, "volnorm_max_dd"] = vn["volnorm_return"], vn["volnorm_max_dd"]
    return table.sort_values("return", ascending=False).reset_index(drop=True)


def required_days(sharpe: float, bars_per_year: int = 2190) -> float:
    """Days of forward data needed before a true Sharpe of this size becomes significant (p<0.05)."""
    if sharpe <= 0:
        return math.inf
    return (1.645 / sharpe) ** 2 * 365
