"""Phase A: audit of the regime-specific ensemble (research_log/regime_audit_protocol.md).

Regime labels are causal (bar t uses closes up to t). Selection on development attributes the
return of bar t to the regime known at t-1. Perturbations test robustness only; nothing is chosen.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import ensembles as E

BARS_PER_DAY = 6
LABELS = ("bull", "bear", "sideways")


def regime_labels(close: pd.Series, window_days: int = 90, threshold: float = 0.25,
                  hysteresis: float = 0.0) -> pd.Series:
    """bull / bear / sideways from the trailing log return over `window_days` (closes up to t).
    With `hysteresis` h > 0 a regime is entered at ±threshold and only left when the trend falls
    back inside ±(threshold - h) (sensitivity analysis only)."""
    trend = np.log(close / close.shift(window_days * BARS_PER_DAY)).to_numpy()
    out = np.empty(len(trend), dtype=object)
    state = None
    for i, x in enumerate(trend):
        if np.isnan(x):
            state = None
        elif hysteresis <= 0 or state is None:
            state = "bull" if x > threshold else ("bear" if x < -threshold else "sideways")
        elif state == "bull" and x < threshold - hysteresis:
            state = "bear" if x < -threshold else "sideways"
        elif state == "bear" and x > -(threshold - hysteresis):
            state = "bull" if x > threshold else "sideways"
        elif state == "sideways":
            state = "bull" if x > threshold else ("bear" if x < -threshold else "sideways")
        out[i] = state
    return pd.Series(out, index=close.index, dtype=object)


def delayed(labels: pd.Series, days: int) -> pd.Series:
    """Labels known `days` later (slow detection); still causal."""
    return labels.shift(days * BARS_PER_DAY)


def segments(labels: pd.Series) -> pd.DataFrame:
    lab = labels.dropna()
    if lab.empty:
        return pd.DataFrame(columns=["regime", "start", "end", "bars"])
    change = lab.ne(lab.shift()).cumsum()
    g = lab.groupby(change)
    return pd.DataFrame({"regime": g.first(), "start": g.apply(lambda s: s.index[0]),
                         "end": g.apply(lambda s: s.index[-1]), "bars": g.size()}).reset_index(drop=True)


def mislabeled(labels: pd.Series, frac: float, seed: int) -> pd.Series:
    """Relabel a random `frac` of regime segments to a different regime."""
    rng = np.random.default_rng(seed)
    seg = segments(labels)
    out = labels.copy()
    pick = rng.choice(len(seg), size=max(1, int(round(frac * len(seg)))), replace=False)
    for k in pick:
        s = seg.iloc[k]
        new = rng.choice([x for x in LABELS if x != s["regime"]])
        out.loc[s["start"]:s["end"]] = new
    return out


def rotated(labels: pd.Series, shift: int) -> pd.Series:
    """Adversarial: use the set of another regime (bull->bear->sideways->bull for shift 1)."""
    m = {LABELS[i]: LABELS[(i + shift) % 3] for i in range(3)}
    return labels.map(lambda x: m.get(x, x) if isinstance(x, str) else x)


def _ts(x, index):
    t = pd.Timestamp(x)
    if index.tz is not None and t.tzinfo is None:
        t = t.tz_localize(index.tz)
    return t


def duration_stats(labels: pd.Series, start=None, end=None, whipsaw_days=(3, 7)) -> dict:
    lab = labels
    if start is not None:
        lab = lab[lab.index >= _ts(start, lab.index)]
    if end is not None:
        lab = lab[lab.index < _ts(end, lab.index)]
    seg = segments(lab)
    days = seg["bars"] / BARS_PER_DAY
    years = len(lab.dropna()) / (BARS_PER_DAY * 365.25)
    switches = max(0, len(seg) - 1)
    out = {"segments": int(len(seg)), "mean_days": float(days.mean()), "median_days": float(days.median()),
           "min_days": float(days.min()), "switches_per_year": switches / years if years > 0 else 0.0,
           "share_time": {k: float((lab.dropna() == k).mean()) for k in LABELS}}
    # whipsaw: a switch whose new regime lasts <= d days before switching again
    for d in whipsaw_days:
        out[f"whipsaw_le_{d}d"] = int((days.iloc[1:-1] <= d).sum()) if len(seg) > 2 else 0
    return out


def near_threshold_share(close: pd.Series, window_days: int = 90, threshold: float = 0.25, band: float = 0.025,
                         start=None, end=None) -> float:
    trend = np.log(close / close.shift(window_days * BARS_PER_DAY))
    if start is not None:
        trend = trend[trend.index >= _ts(start, trend.index)]
    if end is not None:
        trend = trend[trend.index < _ts(end, trend.index)]
    t = trend.dropna()
    return float(((t - threshold).abs() <= band).mean() + ((t + threshold).abs() <= band).mean())


def regime_masks(index: pd.DatetimeIndex, labels: pd.Series) -> dict[str, np.ndarray]:
    """Which bars' returns belong to which regime: the regime KNOWN BEFORE the bar (label at t-1)."""
    known = labels.shift(1).reindex(index)
    return {r: (known == r).to_numpy() for r in LABELS}


def select_per_regime(dev_sleeves: pd.DataFrame, labels: pd.Series, cluster_of: dict[str, int], n: int = 15,
                      pool: int = 40, cap: int = 2) -> dict[str, list[str]]:
    """The M16 rule, corrected: the return of bar t counts for the regime known at t-1."""
    masks = regime_masks(dev_sleeves.index, labels)
    out = {}
    for r in LABELS:
        mask = masks[r]
        if mask.sum() < 200:
            continue
        d = dev_sleeves[mask]
        d = d.loc[:, d.std() > 0]
        sc = E.composite_score(E.agent_metrics(d, None), ("sharpe", "sortino", "calmar", "share_positive_halves"))
        out[r] = E.diversified_greedy(d, sc, cluster_of, n=n, pool=pool, cluster_cap=cap)
    return out
