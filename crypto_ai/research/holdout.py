"""Final-holdout governance: pre-registration, one evaluation, then the holdout is burned.

Rules
  * a candidate must be registered (frozen spec + criteria, hashed, committed) BEFORE the first
    holdout evaluation of any candidate; afterwards no new registrations are accepted
  * each registered candidate can be evaluated exactly once
  * the first evaluation marks the holdout period as burned in config/datasets.toml
  * evaluation = warm-up without orders on all data before the holdout, trading only inside it,
    with the exact frozen configuration (stops on)
"""

from __future__ import annotations

import hashlib
import json
import math
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .datasets import DATASETS, splits
from .registry import LOG_DIR

HOLDOUT_REGISTRY = LOG_DIR / "holdout_registry.json"


def _load(path: Path = HOLDOUT_REGISTRY) -> list[dict[str, Any]]:
    return json.loads(path.read_text()) if path.exists() else []


def _save(rows, path: Path = HOLDOUT_REGISTRY) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, indent=2))


def spec_hash(spec: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()


def _git_head() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        return "unknown"


def register(name: str, spec: dict[str, Any], path: Path = HOLDOUT_REGISTRY) -> dict[str, Any]:
    rows = _load(path)
    if any(r.get("evaluated_at") for r in rows):
        raise PermissionError("the holdout has already been evaluated; new registrations are no longer independent")
    if any(r["name"] == name for r in rows):
        raise ValueError(f"{name!r} is already registered")
    row = {"name": name, "spec": spec, "spec_sha256": spec_hash(spec),
           "registered_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "code_commit_at_registration": _git_head(), "evaluated_at": None, "result": None}
    rows.append(row)
    _save(rows, path)
    return row


def _metrics(eq: pd.Series, bpy: int = 2190) -> dict[str, float]:
    r = eq.pct_change().dropna()
    years = len(r) / bpy
    tot = float(eq.iloc[-1] / eq.iloc[0] - 1)
    cagr = (1 + tot) ** (1 / years) - 1 if years > 0 and tot > -1 else -1.0
    dd = float((1 - eq / eq.cummax()).max())
    sd = r.std()
    down = r[r < 0].std()
    return {"return": tot, "cagr": float(cagr), "sharpe": float(r.mean() / sd * math.sqrt(bpy)) if sd > 0 else 0.0,
            "sortino": float(r.mean() * bpy / (down * math.sqrt(bpy))) if down > 0 else 0.0,
            "max_drawdown": dd, "calmar": float(cagr / dd) if dd > 0 else 0.0, "bars": int(len(r))}


def evaluate(name: str, path: Path = HOLDOUT_REGISTRY, datasets_path: Path = DATASETS,
             histories: dict[str, pd.DataFrame] | None = None) -> dict[str, Any]:
    from ..config import load_config
    from ..core.venue import SimSpotVenue
    from ..orchestrator import Orchestrator
    from .registry import cumulative_trials
    from .stats import sharpe_pvalue

    rows = _load(path)
    row = next((r for r in rows if r["name"] == name), None)
    if row is None:
        raise PermissionError(f"{name!r} is not pre-registered")
    if row["evaluated_at"]:
        raise PermissionError(f"{name!r} was already evaluated on {row['evaluated_at']}; a holdout is used once")
    if spec_hash(row["spec"]) != row["spec_sha256"]:
        raise PermissionError("the registered spec was modified after registration")
    first = min((r["evaluated_at"] for r in rows if r["evaluated_at"]), default=None)
    if first and row["registered_at"] > first:
        raise PermissionError("registered after the holdout was first evaluated")

    spec = row["spec"]
    h = splits(datasets_path)["final_holdout"]
    if histories is None:
        from .league import binance_histories
        histories = binance_histories(spec["symbols"], "spot", end=h.end)
    histories = {s: d[d.index < h.end] for s, d in histories.items()}
    before = [d.index[d.index < h.start] for d in histories.values()]
    warm_until = max(b[-1] for b in before)

    def run(stops: bool) -> pd.Series:
        cfg = load_config()
        for section, values in spec["config"].items():
            for k, v in values.items():
                setattr(getattr(cfg, section), k, v)
        cfg.strategies.enabled = list(spec["strategies"])
        if not stops:
            cfg.risk.max_drawdown = cfg.risk.halt_drawdown = 1.0
        venue = SimSpotVenue(spec["initial_cash"], cfg.execution.fee_bps, cfg.execution.slippage_bps)
        orch = Orchestrator(cfg, venue=venue)
        orch.asset = next(iter(histories))
        states = orch.run(histories, start=0, trade_after=warm_until)
        eq = pd.Series([s["equity"] for s in states], index=pd.DatetimeIndex([s["timestamp"] for s in states]))
        return eq[eq.index >= warm_until], venue

    eq, venue = run(stops=True)
    eq_nostops, _ = run(stops=False)
    close = pd.DataFrame({s: d["close"] for s, d in histories.items()})
    bh = (1 + close.pct_change().mean(axis=1).fillna(0)).cumprod()
    bh = bh[bh.index >= warm_until]
    m, mb, mn = _metrics(eq), _metrics(bh), _metrics(eq_nostops)
    c = spec["criteria"]
    checks = {
        "net_return_positive": m["return"] > c["min_return"],
        "sharpe_above_threshold": m["sharpe"] > c["min_sharpe"],
        "max_drawdown_below_limit": m["max_drawdown"] < c["max_drawdown"],
        "calmar_at_least_buy_and_hold": m["calmar"] >= mb["calmar"],
    }
    result = {"system": m, "buy_and_hold": mb, "diagnostic_without_stops": mn,
              "trades": venue.trades, "fees_paid": venue.fees_paid,
              "p_value_mean_return": sharpe_pvalue(eq.pct_change().dropna().to_numpy()),
              "cumulative_trials": cumulative_trials(), "period": [str(warm_until), str(eq.index[-1])],
              "checks": checks, "passed": all(checks.values())}
    row["evaluated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    row["result"] = result
    _save(rows, path)
    _burn_holdout(h, datasets_path, name)
    return result


def load_burned_holdout(symbols: list[str], datasets_path: Path = DATASETS) -> dict[str, pd.DataFrame]:
    """Read-only access to the final holdout for REPORTING and DIAGNOSIS only. Refuses while the
    holdout is still sealed, so it can never feed a selection before its one evaluation."""
    from .datasets import burned
    from .league import binance_histories

    h = splits(datasets_path)["final_holdout"]
    if not burned(h.start, h.end, datasets_path):
        raise PermissionError("the final holdout is still sealed; evaluate a pre-registered candidate first")
    hist = binance_histories(symbols, "spot", end=h.end)
    return {s: d[d.index < h.end] for s, d in hist.items()}


def _burn_holdout(h, datasets_path: Path, name: str) -> None:
    text = datasets_path.read_text()
    marker = f'reason = "Final holdout geëvalueerd ({name})'
    if marker in text:
        return
    text += (f'\n[[burned]]\nstart = "{h.start.date()}"\nend = "{h.end.date()}"\n'
             f'{marker}, {datetime.now(timezone.utc):%d-%m-%Y}: niet meer onafhankelijk"\n'
             f'\n[[seen]]\nstart = "{h.start.date()}"\nend = "{h.end.date()}"\n'
             f'reason = "Final holdout geëvalueerd ({name})"\n')
    datasets_path.write_text(text)
