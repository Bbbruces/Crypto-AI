"""Forward league: frozen candidates, scored only on data that arrives AFTER they were
registered. That data cannot have influenced any tournament, so it is the one test
that cannot be overfitted.

Candidates are re-simulated on the full history at every update (all signals are
causal, so this equals paper trading at candle closes), but only returns after
``registered_at`` count.
"""

from __future__ import annotations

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


def load_league(path: Path = LEAGUE_FILE) -> list[Entry]:
    if not path.exists():
        return []
    return [Entry(**e) for e in json.loads(path.read_text())]


def save_league(entries: list[Entry], path: Path = LEAGUE_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([asdict(e) for e in entries], indent=2))


def register(entry: Entry, path: Path = LEAGUE_FILE) -> None:
    entries = load_league(path)
    if any(e.name == entry.name for e in entries):
        raise ValueError(f"a candidate named {entry.name!r} is already registered (entries are frozen)")
    entries.append(entry)
    save_league(entries, path)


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


def standings(entries: list[Entry], universe: dict[str, pd.DataFrame], sim) -> pd.DataFrame:
    rows = []
    for e in entries:
        metrics = ENGINES[e.engine_version].metrics
        ret, expo = entry_returns(e, universe, sim)
        start = pd.Timestamp(e.registered_at)
        fwd, fexpo = ret[ret.index > start], expo[expo.index > start]
        m = metrics(fwd.to_numpy(), fexpo.to_numpy(), sim.bars_per_year) if len(fwd) > 1 else \
            {"ret": 0.0, "sharpe": 0.0, "maxdd": 0.0, "exposure": 0.0, "trades": 0}
        rows.append({"name": e.name, "kind": e.kind, "engine": e.engine_version, "since": start, "bars": len(fwd),
                     "days": round(len(fwd) * 365 / sim.bars_per_year, 1),
                     "return": m["ret"], "sharpe": m["sharpe"], "max_dd": m["maxdd"],
                     "exposure": m["exposure"], "p_value": sharpe_pvalue(fwd.to_numpy()) if len(fwd) > 10 else 1.0,
                     "note": e.note})
    return pd.DataFrame(rows).sort_values("return", ascending=False).reset_index(drop=True)


def required_days(sharpe: float, bars_per_year: int = 2190) -> float:
    """Days of forward data needed before a true Sharpe of this size becomes significant (p<0.05)."""
    if sharpe <= 0:
        return math.inf
    return (1.645 / sharpe) ** 2 * 365
