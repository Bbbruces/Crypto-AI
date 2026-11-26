"""Performance statistics."""

from __future__ import annotations

import numpy as np
import pandas as pd


def max_drawdown(equity: pd.Series) -> float:
    return float((1 - equity / equity.cummax()).max())


def performance(equity: pd.Series, bars_per_year: int) -> dict[str, float]:
    rets = equity.pct_change().dropna()
    years = len(rets) / bars_per_year
    total = float(equity.iloc[-1] / equity.iloc[0] - 1)
    vol = float(rets.std() * np.sqrt(bars_per_year))
    downside = float(rets[rets < 0].std() * np.sqrt(bars_per_year)) if (rets < 0).any() else 0.0
    mean = float(rets.mean() * bars_per_year)
    cagr = float((1 + total) ** (1 / years) - 1) if years > 0 and total > -1 else -1.0
    mdd = max_drawdown(equity)
    return {
        "total_return": total,
        "cagr": cagr,
        "ann_vol": vol,
        "sharpe": mean / vol if vol > 0 else 0.0,
        "sortino": mean / downside if downside > 0 else 0.0,
        "max_drawdown": mdd,
        "calmar": cagr / mdd if mdd > 0 else 0.0,
    }
