"""Date-based dataset governance (config/datasets.toml)."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

DATASETS = Path(__file__).resolve().parents[2] / "config" / "datasets.toml"


@dataclass(frozen=True)
class Period:
    start: pd.Timestamp
    end: pd.Timestamp
    reason: str

    def overlaps(self, start, end) -> bool:
        start = pd.Timestamp(start) if start is not None else pd.Timestamp.min.tz_localize("UTC")
        end = pd.Timestamp(end) if end is not None else pd.Timestamp.max.tz_localize("UTC")
        return start < self.end and end > self.start


def _ts(x) -> pd.Timestamp:
    t = pd.Timestamp(x)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def load(path: Path = DATASETS) -> dict[str, list[Period]]:
    data = tomllib.loads(path.read_text()) if path.exists() else {}
    return {k: [Period(_ts(p["start"]), _ts(p["end"]), p.get("reason", "")) for p in data.get(k, [])]
            for k in ("seen", "burned")}


@dataclass(frozen=True)
class Split:
    name: str
    start: pd.Timestamp
    end: pd.Timestamp
    purpose: str
    status: str


def splits(path: Path = DATASETS) -> dict[str, Split]:
    data = tomllib.loads(path.read_text()) if path.exists() else {}
    return {s["name"]: Split(s["name"], _ts(s["start"]), _ts(s["end"]), s.get("purpose", ""), s.get("status", ""))
            for s in data.get("splits", [])}


def assert_not_holdout(start, end, path: Path = DATASETS) -> None:
    """Research code must call this before touching data: the final holdout is off-limits
    except through the dedicated, logged holdout evaluation."""
    h = splits(path).get("final_holdout")
    if h and _ts(start) < h.end and _ts(end) > h.start:
        raise PermissionError(f"{start} – {end} touches the final holdout ({h.start.date()} – {h.end.date()})")


def burned(start, end, path: Path = DATASETS) -> list[Period]:
    return [p for p in load(path)["burned"] if p.overlaps(_ts(start), _ts(end) if end is not None else None)]


def assert_unseen(start, end, path: Path = DATASETS) -> None:
    """Raise if [start, end) touches data that has already been looked at."""
    hits = [p for p in load(path)["seen"] if p.overlaps(_ts(start), _ts(end))]
    if hits:
        raise PermissionError(f"period {start} – {end} overlaps already-seen data: {hits[0].reason}")
