"""Evidence ladder: live leverage grows only as a strategy proves itself on forward data
(user decision 2026-11-27: start at 1x, up to a hard ceiling of 5x).

Thresholds use forward-league data only (data that no tournament has seen). The p-value
is the one-sided test that mean forward return <= 0.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Rung:
    leverage: float
    min_days: float
    min_sharpe: float
    max_pvalue: float


LADDER: tuple[Rung, ...] = (
    Rung(1.0, 0, -float("inf"), 1.0),
    Rung(2.0, 90, 1.0, 0.10),
    Rung(3.0, 180, 1.0, 0.05),
    Rung(5.0, 365, 1.5, 0.01),
)


def allowed_leverage(forward_days: float, forward_sharpe: float, p_value: float, max_leverage: float = 5.0,
                     max_drawdown_hit: bool = False) -> float:
    """Highest rung whose evidence requirements are all met, never above max_leverage.
    A strategy that hit its drawdown limit forward drops back to the first rung."""
    if max_drawdown_hit:
        return min(LADDER[0].leverage, max_leverage)
    lev = LADDER[0].leverage
    for rung in LADDER:
        if forward_days >= rung.min_days and forward_sharpe >= rung.min_sharpe and p_value <= rung.max_pvalue:
            lev = rung.leverage
    return min(lev, max_leverage)
