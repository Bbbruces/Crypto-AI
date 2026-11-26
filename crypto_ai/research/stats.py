"""Statistics that guard against fooling ourselves when testing many strategies."""

from __future__ import annotations

import math
from statistics import NormalDist

import numpy as np

_N = NormalDist()
EULER = 0.5772156649


def expected_max_sharpe(n_trials: int, sharpe_var: float) -> float:
    """Expected maximum Sharpe of `n_trials` skill-less strategies (per-period units).
    Bailey & López de Prado (2014), 'The Deflated Sharpe Ratio'."""
    if n_trials < 2 or sharpe_var <= 0:
        return 0.0
    a = _N.inv_cdf(1 - 1 / n_trials)
    b = _N.inv_cdf(1 - 1 / (n_trials * math.e))
    return math.sqrt(sharpe_var) * ((1 - EULER) * a + EULER * b)


def deflated_sharpe(returns: np.ndarray, n_trials: int, sharpe_var: float) -> float:
    """Probability that the true Sharpe exceeds what pure luck across n_trials would give."""
    r = np.asarray(returns, dtype=float)
    r = r[~np.isnan(r)]
    if len(r) < 10 or r.std() == 0:
        return 0.0
    sr = r.mean() / r.std()
    skew = float(((r - r.mean()) ** 3).mean() / r.std() ** 3)
    kurt = float(((r - r.mean()) ** 4).mean() / r.std() ** 4)
    sr0 = expected_max_sharpe(n_trials, sharpe_var)
    denom = math.sqrt(max(1 - skew * sr + (kurt - 1) / 4 * sr ** 2, 1e-12))
    return _N.cdf((sr - sr0) * math.sqrt(len(r) - 1) / denom)


def sharpe_pvalue(returns: np.ndarray) -> float:
    """One-sided p-value that the per-period mean return is <= 0 (single, pre-specified test)."""
    r = np.asarray(returns, dtype=float)
    r = r[~np.isnan(r)]
    if len(r) < 10 or r.std() == 0:
        return 1.0
    t = r.mean() / (r.std(ddof=1) / math.sqrt(len(r)))
    return 1 - _N.cdf(t)
