"""One set of performance metrics for every strategy and benchmark (uniform reporting)."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

BPY = 2190


def performance_table_row(equity: pd.Series, exposure: pd.Series | None = None, traded_notional: float = 0.0,
                          costs: float = 0.0, bars_per_year: int = BPY) -> dict[str, float]:
    """CAGR, Sharpe, Sortino, Calmar, max drawdown, average exposure, annual turnover
    (traded value / average equity per year) and total trading costs (fees + slippage)."""
    eq = equity.dropna()
    r = eq.pct_change().dropna()
    years = max(len(r) / bars_per_year, 1e-9)
    total = float(eq.iloc[-1] / eq.iloc[0] - 1)
    cagr = (1 + total) ** (1 / years) - 1 if total > -1 else -1.0
    sd = float(r.std())
    downside = float(r[r < 0].std()) if (r < 0).any() else 0.0
    dd = float((1 - eq / eq.cummax()).max())
    return {
        "total_return": total,
        "cagr": float(cagr),
        "sharpe": float(r.mean() / sd * math.sqrt(bars_per_year)) if sd > 0 else 0.0,
        "sortino": float(r.mean() / downside * math.sqrt(bars_per_year)) if downside > 0 else 0.0,
        "calmar": float(cagr / dd) if dd > 0 else 0.0,
        "max_drawdown": dd,
        "avg_exposure": float(np.abs(exposure).mean()) if exposure is not None and len(exposure) else 0.0,
        "turnover_per_year": float(traded_notional / eq.mean() / years) if eq.mean() > 0 else 0.0,
        "total_costs": float(costs),
        "total_costs_pct_of_start": float(costs / eq.iloc[0]) if eq.iloc[0] > 0 else 0.0,
        "years": float(years),
    }
