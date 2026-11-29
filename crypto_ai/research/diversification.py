"""Q2: diversification and added value of agents and families.

Judges agents by what they ADD to the portfolio, not by their stand-alone score: an agent with a
modest Sharpe can be valuable if it lowers the drawdown or pays off when the rest loses.

Inputs are per-bar net return series ("sleeves", one column per agent, from the fast simulator
with exact core-engine parity, see ``agent_analysis.agent_sleeves``). The portfolio proxy is the
equal-weight average of sleeves, which is what "all 70 equal" does at the signal level up to the
risk layer; family-level results are also checked through the real core engine (see
``engine_family_loo``).

Everything here is meant for the DEVELOPMENT period. ``walk_forward_selection`` keeps train and
test inside development; a selection rule may be tested on validation exactly once afterwards.
"""

from __future__ import annotations

import math
from typing import Any, Callable

import numpy as np
import pandas as pd

from .report_metrics import performance_table_row


# ---- metrics ------------------------------------------------------------------------------------
def sleeve_metrics(r: pd.Series, bpy: int = 2190) -> dict[str, float]:
    r = pd.Series(r).fillna(0.0)
    eq = (1 + r).cumprod()
    m = performance_table_row(eq, bars_per_year=bpy)
    return {k: m[k] for k in ("cagr", "sharpe", "sortino", "calmar", "max_drawdown")}


def family_sleeves(sleeves: pd.DataFrame, family_of: dict[str, str]) -> pd.DataFrame:
    fam: dict[str, list[str]] = {}
    for n in sleeves.columns:
        fam.setdefault(family_of.get(n, "other"), []).append(n)
    return pd.DataFrame({f: sleeves[cols].mean(axis=1) for f, cols in sorted(fam.items())})


def correlation_structure(sleeves: pd.DataFrame, family_of: dict[str, str]) -> dict[str, Any]:
    """Average correlation within and between families, plus the family correlation matrix."""
    active = sleeves.loc[:, sleeves.std() > 0]
    c = active.corr()
    names = list(active.columns)
    fams = sorted({family_of.get(n, "other") for n in names})
    within, between = {}, {}
    for f in fams:
        m = [n for n in names if family_of.get(n, "other") == f]
        if len(m) > 1:
            sub = c.loc[m, m].to_numpy()
            within[f] = float(sub[np.triu_indices(len(m), 1)].mean())
    for i, f in enumerate(fams):
        for g in fams[i + 1:]:
            a = [n for n in names if family_of.get(n, "other") == f]
            b = [n for n in names if family_of.get(n, "other") == g]
            between[f"{f}~{g}"] = float(c.loc[a, b].to_numpy().mean())
    fc = family_sleeves(active, family_of).corr()
    eig = np.clip(np.linalg.eigvalsh(np.nan_to_num(fc.to_numpy())), 0, None)
    return {"within_family": within, "between_family": between,
            "family_corr": fc.round(3).to_dict(),
            "effective_family_bets": float(eig.sum() ** 2 / (eig ** 2).sum()) if eig.sum() > 0 else 0.0}


# ---- added value (leave one out) ------------------------------------------------------------------
def added_value(sleeves: pd.DataFrame, groups: dict[str, list[str]], bpy: int = 2190,
                bad_quantile: float = 0.10) -> pd.DataFrame:
    """Per group (one agent, or a family): how the equal-weight portfolio changes WITHOUT it.

    Positive delta = the group adds value (Sharpe/Calmar drop without it, drawdown rises).
    ``hedge`` = the group's mean return on the portfolio's worst bars (bottom `bad_quantile` of
    the rest), in bps: positive means it pays off when the others lose."""
    full = sleeves.mean(axis=1)
    base = sleeve_metrics(full, bpy)
    rows = {}
    for g, cols in groups.items():
        cols = [c for c in cols if c in sleeves.columns]
        rest_cols = [c for c in sleeves.columns if c not in cols]
        if not cols or not rest_cols:
            continue
        rest = sleeves[rest_cols].mean(axis=1)
        own = sleeves[cols].mean(axis=1)
        m = sleeve_metrics(rest, bpy)
        bad = rest <= rest.quantile(bad_quantile)
        rows[g] = {
            "members": len(cols),
            "solo_sharpe": sleeve_metrics(own, bpy)["sharpe"],
            "d_sharpe": base["sharpe"] - m["sharpe"],
            "d_calmar": base["calmar"] - m["calmar"],
            "d_maxdd": m["max_drawdown"] - base["max_drawdown"],   # >0: drawdown is LARGER without it
            "d_sortino": base["sortino"] - m["sortino"],
            "corr_with_rest": float(own.corr(rest)) if own.std() > 0 else 0.0,
            "hedge_bps": float(own[bad].mean() * 1e4),
        }
    out = pd.DataFrame(rows).T
    out.attrs["base"] = base
    return out


def classify_value(row: pd.Series, eps: float = 0.0) -> str:
    """Labels used in the report (descriptive, not a selection rule)."""
    better_sharpe = row["d_sharpe"] > eps
    lower_dd = row["d_maxdd"] > 0
    if better_sharpe and lower_dd:
        return "adds return and lowers drawdown"
    if lower_dd:
        return "diversifier (lowers drawdown, costs Sharpe)"
    if better_sharpe:
        return "adds return, raises drawdown"
    return "no added value"


# ---- walk-forward selection inside development -----------------------------------------------------
def drop_harmful(train: pd.DataFrame, bpy: int = 2190) -> list[str]:
    """Rule: drop an agent only if the portfolio is better without it on BOTH Sharpe and max DD
    in the training window (conservative: equal weight stays unless the evidence is two-sided)."""
    av = added_value(train, {c: [c] for c in train.columns}, bpy)
    harmful = av[(av["d_sharpe"] < 0) & (av["d_maxdd"] < 0)].index
    return [c for c in train.columns if c not in harmful]


def walk_forward_selection(sleeves: pd.DataFrame, rule: Callable[[pd.DataFrame], list[str]] = drop_harmful,
                           train_bars: int = 2190 * 2, test_bars: int = 1095, bpy: int = 2190) -> pd.DataFrame:
    """Rolling (train, test) folds; the rule sees only the train window. Returns per fold the
    test-window metrics of the selected subset and of all-equal."""
    rows = []
    start = train_bars
    while start + test_bars <= len(sleeves):
        train = sleeves.iloc[start - train_bars:start]
        test = sleeves.iloc[start:start + test_bars]
        keep = rule(train.loc[:, train.std() > 0]) or list(sleeves.columns)
        sel, allm = sleeve_metrics(test[keep].mean(axis=1), bpy), sleeve_metrics(test.mean(axis=1), bpy)
        rows.append({"test_start": str(test.index[0]), "test_end": str(test.index[-1]), "kept": len(keep),
                     "dropped": sorted(set(sleeves.columns) - set(keep)),
                     "sharpe_selected": sel["sharpe"], "sharpe_all": allm["sharpe"],
                     "maxdd_selected": sel["max_drawdown"], "maxdd_all": allm["max_drawdown"],
                     "calmar_selected": sel["calmar"], "calmar_all": allm["calmar"]})
        start += test_bars
    return pd.DataFrame(rows)


def walk_forward_verdict(wf: pd.DataFrame, min_win_rate: float = 0.75) -> dict[str, Any]:
    """Pre-set bar: the rule must beat all-equal on Sharpe AND not worsen max DD in >= 75% of folds,
    and on average. Otherwise equal weight remains the default."""
    if wf.empty:
        return {"folds": 0, "adopt": False}
    win = (wf["sharpe_selected"] > wf["sharpe_all"]) & (wf["maxdd_selected"] <= wf["maxdd_all"] + 1e-9)
    mean_d_sharpe = float((wf["sharpe_selected"] - wf["sharpe_all"]).mean())
    mean_d_dd = float((wf["maxdd_selected"] - wf["maxdd_all"]).mean())
    return {"folds": int(len(wf)), "win_rate": float(win.mean()), "mean_d_sharpe": mean_d_sharpe,
            "mean_d_maxdd": mean_d_dd,
            "adopt": bool(win.mean() >= min_win_rate and mean_d_sharpe > 0 and mean_d_dd <= 0)}


# ---- sleeve diagnosis ------------------------------------------------------------------------------
def carry_decomposition(spot: pd.Series, perp: pd.Series, funding: pd.Series, sleeve: pd.DataFrame,
                        regimes: pd.Series | None = None, perp_leverage: float = 2.0,
                        cost_bps: float = 25.0) -> dict[str, Any]:
    """Split the carry P&L into funding earned, basis change (spot - perp) and trading costs, per
    regime; count entries. Uses exactly the positions of ``carry_sleeve``."""
    idx = sleeve.index
    notional = perp_leverage / (1 + perp_leverage)
    on = (sleeve["exposure"] > 0).astype(float).to_numpy()
    held = np.concatenate([[0.0], on[:-1]])
    rs = spot.reindex(idx).pct_change().fillna(0).to_numpy()
    rp = perp.reindex(idx).pct_change().fillna(0).to_numpy()
    f = np.nan_to_num(funding.reindex(idx).to_numpy())
    parts = pd.DataFrame({"funding": held * notional * f, "basis": held * notional * (rs - rp),
                          "costs": -np.abs(np.diff(on, prepend=0.0)) * notional * cost_bps / 1e4,
                          "entry": np.diff(on, prepend=0.0) > 0, "held": held}, index=idx)
    def agg(d):
        return {"funding": float(d["funding"].sum()), "basis": float(d["basis"].sum()), "costs": float(d["costs"].sum()),
                "entries": int(d["entry"].sum()), "bars_held": int(d["held"].sum()),
                "avg_hold_bars": float(d["held"].sum() / max(1, d["entry"].sum()))}
    out = {"total": agg(parts)}
    if regimes is not None:
        reg = regimes.reindex(idx, method="ffill")
        for k in sorted(reg.dropna().unique()):
            out[str(k)] = agg(parts[reg == k])
    return out


def adf_stat(x: np.ndarray) -> float:
    """Augmented Dickey-Fuller t-statistic with one lag (no trend). Critical value ~ -2.86 (5%)."""
    x = np.asarray(x, dtype=float)
    x = x[~np.isnan(x)]
    if len(x) < 30:
        return float("nan")
    dx = np.diff(x)
    y = dx[1:]
    X = np.column_stack([np.ones(len(y)), x[1:-1], dx[:-1]])
    try:
        beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    except np.linalg.LinAlgError:
        return float("nan")
    resid = y - X @ beta
    s2 = resid @ resid / (len(y) - X.shape[1])
    try:
        cov = s2 * np.linalg.inv(X.T @ X)
    except np.linalg.LinAlgError:          # degenerate (e.g. constant) series: no test possible
        return float("nan")
    return float(beta[1] / math.sqrt(cov[1, 1])) if cov[1, 1] > 0 else float("nan")


def half_life(x: np.ndarray) -> float:
    """Ornstein-Uhlenbeck half-life (bars) of a spread: dx = a + b x; hl = -ln 2 / b."""
    x = np.asarray(x, dtype=float)
    x = x[~np.isnan(x)]
    dx, lag = np.diff(x), x[:-1]
    b = np.polyfit(lag, dx, 1)[0]
    return float(-math.log(2) / b) if b < 0 else float("inf")


def pairs_diagnosis(close_a: pd.Series, close_b: pd.Series, window: int = 540, step: int = 540) -> dict[str, Any]:
    """Was the precondition of pairs trading (a mean-reverting log ratio) met? Rolling ADF and
    half-life on non-overlapping windows of the strategy's own lookback."""
    idx = close_a.index.intersection(close_b.index)
    x = np.log(close_a.reindex(idx) / close_b.reindex(idx)).to_numpy()
    stats, hls = [], []
    for s in range(0, len(x) - window + 1, step):
        stats.append(adf_stat(x[s:s + window]))
        hls.append(half_life(x[s:s + window]))
    stats_a = np.array(stats)
    return {"windows": len(stats), "share_stationary_5pct": float(np.mean(stats_a < -2.86)) if len(stats) else float("nan"),
            "median_adf": float(np.nanmedian(stats_a)) if len(stats) else float("nan"),
            "median_half_life_bars": float(np.median(hls)) if hls else float("nan"),
            "full_period_adf": adf_stat(x)}
