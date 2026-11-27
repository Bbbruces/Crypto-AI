"""Append-only experiment registry (versioned in git under research_log/).

Every tournament run is recorded with how many variants it evaluated. The Deflated
Sharpe Ratio must account for ALL trials ever run on real data, not just those of the
current run — otherwise each new round silently inflates the evidence.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

LOG_DIR = Path(__file__).resolve().parents[2] / "research_log"
REGISTRY = LOG_DIR / "experiments.jsonl"


def record(run: str, kind: str, n_trials: int, null: bool, **extra: Any) -> dict[str, Any]:
    entry = {"recorded": datetime.now(timezone.utc).isoformat(timespec="seconds"), "run": run,
             "kind": kind, "n_trials": int(n_trials), "null": bool(null), **extra}
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    with REGISTRY.open("a") as fh:
        fh.write(json.dumps(entry, default=str) + "\n")
    return entry


def entries() -> list[dict[str, Any]]:
    if not REGISTRY.exists():
        return []
    return [json.loads(line) for line in REGISTRY.read_text().splitlines() if line.strip()]


def cumulative_trials(include_null: bool = False) -> int:
    """Total variants evaluated on real data across all recorded runs."""
    return sum(e["n_trials"] for e in entries() if include_null or not e["null"])
