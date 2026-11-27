"""Data-quality checks for OHLCV frames (common format)."""

from __future__ import annotations

import numpy as np
import pandas as pd

_STEP = {"1h": "1h", "4h": "4h", "1d": "1D", "15m": "15min"}


def quality_report(df: pd.DataFrame, timeframe: str) -> dict:
    if df.empty:
        return {"bars": 0}
    step = pd.Timedelta(_STEP.get(timeframe, timeframe))
    expected = pd.date_range(df.index[0], df.index[-1], freq=step)
    missing = expected.difference(df.index)
    r = np.log(df["close"]).diff().dropna()
    mad = (r - r.median()).abs().rolling(500, min_periods=50).median() * 1.4826
    outliers = (r.abs() > 10 * mad).sum()
    bad_ohlc = ((df["high"] < df[["open", "close"]].max(axis=1) - 1e-12) |
                (df["low"] > df[["open", "close"]].min(axis=1) + 1e-12) | (df["low"] <= 0)).sum()
    stale = (df["close"].diff() == 0).astype(int).groupby((df["close"].diff() != 0).cumsum()).sum().max()
    gaps = pd.Series(missing).diff().ne(step).cumsum() if len(missing) else pd.Series(dtype=int)
    return {
        "start": str(df.index[0]), "end": str(df.index[-1]), "bars": int(len(df)),
        "years": round((df.index[-1] - df.index[0]).days / 365.25, 2),
        "missing_bars": int(len(missing)), "missing_pct": round(len(missing) / max(len(expected), 1) * 100, 3),
        "gap_episodes": int(gaps.nunique()) if len(missing) else 0,
        "duplicate_bars": int(df.index.duplicated().sum()),
        "bad_ohlc": int(bad_ohlc), "zero_volume_bars": int((df["volume"] <= 0).sum()),
        "return_outliers_10mad": int(outliers), "longest_flat_run": int(stale or 0),
        "max_abs_bar_return_pct": round(float(r.abs().max() * 100), 2),
    }


def compare(a: pd.DataFrame, b: pd.DataFrame) -> dict:
    """Agreement between two sources on their overlapping bars."""
    idx = a.index.intersection(b.index)
    if len(idx) < 10:
        return {"overlap_bars": int(len(idx))}
    ca, cb = a.loc[idx, "close"], b.loc[idx, "close"]
    diff_bps = ((ca / cb - 1).abs() * 1e4)
    ra, rb = np.log(ca).diff().dropna(), np.log(cb).diff().dropna()
    va = a.loc[idx].get("quote_volume", a.loc[idx, "volume"] * ca)
    vb = b.loc[idx].get("quote_volume", b.loc[idx, "volume"] * cb)
    return {"overlap_bars": int(len(idx)), "from": str(idx[0]), "to": str(idx[-1]),
            "close_diff_bps_median": round(float(diff_bps.median()), 2),
            "close_diff_bps_p99": round(float(diff_bps.quantile(0.99)), 2),
            "return_correlation": round(float(ra.corr(rb)), 4),
            "volume_ratio_median": round(float((va / vb.replace(0, np.nan)).median()), 3)}
