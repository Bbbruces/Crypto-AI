"""Market regime classification (trend / range / high_vol), shared by every mode."""

from __future__ import annotations

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

ER_WINDOW, VOL_WINDOW, VOL_LOOKBACK, TREND_ER, HIGH_VOL_PCT = 96, 48, 300, 0.30, 0.85


def classify(close: np.ndarray, er_window: int = ER_WINDOW, vol_window: int = VOL_WINDOW,
             vol_lookback: int = VOL_LOOKBACK, trend_er: float = TREND_ER,
             high_vol_pct: float = HIGH_VOL_PCT) -> dict:
    """Classify the latest bar from the trailing closes (Kaufman efficiency ratio +
    volatility percentile)."""
    close = np.asarray(close, dtype=float)[-max(vol_lookback, er_window) - 1:]
    if len(close) <= er_window + vol_window:
        return {"regime": "range", "efficiency": 0.0, "vol_percentile": 0.5}
    window = close[-er_window - 1:]
    er = abs(window[-1] - window[0]) / (np.abs(np.diff(window)).sum() + 1e-12)
    rets = np.diff(np.log(close))
    rolling_vol = sliding_window_view(rets, vol_window).std(axis=1)
    pct = float((rolling_vol < rolling_vol[-1]).mean())
    if pct >= high_vol_pct:
        regime = "high_vol"
    elif er >= trend_er:
        regime = "trend"
    else:
        regime = "range"
    return {"regime": regime, "efficiency": float(er), "vol_percentile": pct}


def regime_series(close: pd.Series) -> pd.DataFrame:
    """Regime for every bar, each computed only from data up to that bar."""
    c = close.to_numpy(dtype=float)
    rows = [classify(c[: i + 1]) for i in range(len(c))]
    return pd.DataFrame(rows, index=close.index)
