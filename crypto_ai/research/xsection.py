"""Cross-sectional (relative-value) strategies across a universe of tokens.

Instead of timing one token, rank ALL tokens every rebalance on a factor from the
literature and hold the top-k (long-only spot), with optional market filter and
volatility targeting. Using the whole cross-section gives far more statistical
power than single-asset timing on the same calendar period.

Every factor returns a score panel (time x token, higher = more attractive) that is
causal: the score at t uses data up to and including t only.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

I, F = "int", "float"


@dataclass
class Panel:
    close: pd.DataFrame   # time x token
    volume: pd.DataFrame

    @classmethod
    def from_universe(cls, universe: dict[str, pd.DataFrame]) -> "Panel":
        close = pd.DataFrame({s: d["close"] for s, d in universe.items()}).sort_index()
        volume = pd.DataFrame({s: d["volume"] for s, d in universe.items()}).reindex(close.index)
        return cls(close, volume)

    @property
    def logret(self) -> pd.DataFrame:
        return np.log(self.close).diff()

    @property
    def market(self) -> pd.Series:
        """Equal-weight market return of the tokens available at each bar."""
        return self.logret.mean(axis=1, skipna=True)


class XSFactor:
    name = "xs"
    theory = ""
    defaults: dict[str, Any] = {}
    space: dict[str, tuple[float, float, str]] = {}

    def __init__(self, **params):
        unknown = set(params) - set(self.defaults)
        if unknown:
            raise ValueError(f"{self.name}: unknown params {sorted(unknown)}")
        self.p = {**self.defaults, **params}
        for k, (_, _, kind) in self.space.items():
            if kind == "int":
                self.p[k] = int(round(self.p[k]))

    def score(self, panel: Panel) -> pd.DataFrame:  # pragma: no cover
        raise NotImplementedError

    @property
    def label(self) -> str:
        changed = {k: v for k, v in self.p.items() if v != self.defaults.get(k)}
        if not changed:
            return self.name
        return self.name + "(" + ",".join(f"{k}={v:.3g}" if isinstance(v, float) else f"{k}={v}"
                                          for k, v in changed.items()) + ")"


def _mp(n):  # min periods
    return max(5, int(n * 0.8))


class XSMomentum(XSFactor):
    name = "xs_momentum"
    theory = "Cross-sectional momentum — Jegadeesh & Titman (1993); in crypto: Liu, Tsyvinski & Wu (2022), J. Finance"
    defaults = {"lookback": 42, "skip": 1}
    space = {"lookback": (6, 500, I), "skip": (0, 12, I)}

    def score(self, panel):
        lc = np.log(panel.close)
        return lc.shift(self.p["skip"]) - lc.shift(self.p["lookback"])


class XSReversal(XSFactor):
    name = "xs_reversal"
    theory = "Cross-sectional short-term reversal — Lehmann (1990), QJE; Jegadeesh (1990)"
    defaults = {"lookback": 6}
    space = {"lookback": (1, 60, I)}

    def score(self, panel):
        lc = np.log(panel.close)
        return -(lc - lc.shift(self.p["lookback"]))


class XSLowVol(XSFactor):
    name = "xs_low_vol"
    theory = "Low-volatility anomaly — Ang, Hodrick, Xing & Zhang (2006), J. Finance"
    defaults = {"lookback": 180}
    space = {"lookback": (30, 800, I)}

    def score(self, panel):
        n = self.p["lookback"]
        return -panel.logret.rolling(n, min_periods=_mp(n)).std()


class XSBettingAgainstBeta(XSFactor):
    name = "xs_bab"
    theory = "Betting against beta — Frazzini & Pedersen (2014), J. Financial Economics"
    defaults = {"lookback": 180}
    space = {"lookback": (30, 800, I)}

    def score(self, panel):
        n = self.p["lookback"]
        r, m = panel.logret, panel.market
        cov = r.rolling(n, min_periods=_mp(n)).cov(m)
        return -(cov.div(m.rolling(n, min_periods=_mp(n)).var(), axis=0))


class XSMax(XSFactor):
    name = "xs_max"
    theory = "MAX / lottery effect — Bali, Cakici & Whitelaw (2011), J. Financial Economics"
    defaults = {"lookback": 42}
    space = {"lookback": (6, 300, I)}

    def score(self, panel):
        n = self.p["lookback"]
        return -panel.logret.rolling(n, min_periods=_mp(n)).max()


class XSSkew(XSFactor):
    name = "xs_skew"
    theory = "Skewness preference — Boyer, Mitton & Vorkink (2010), Review of Financial Studies"
    defaults = {"lookback": 180}
    space = {"lookback": (40, 800, I)}

    def score(self, panel):
        n = self.p["lookback"]
        return -panel.logret.rolling(n, min_periods=_mp(n)).skew()


class XSIlliquidity(XSFactor):
    name = "xs_illiquidity"
    theory = "Illiquidity premium — Amihud (2002), J. Financial Markets"
    defaults = {"lookback": 180}
    space = {"lookback": (30, 800, I)}

    def score(self, panel):
        n = self.p["lookback"]
        illiq = panel.logret.abs() / panel.volume.replace(0, np.nan)
        return np.log(illiq.rolling(n, min_periods=_mp(n)).mean())


class XSAttention(XSFactor):
    name = "xs_attention"
    theory = "Investor attention / volume growth — Da, Engelberg & Gao (2011); crypto: Liu & Tsyvinski (2021), RFS"
    defaults = {"short": 42, "long": 180}
    space = {"short": (6, 120, I), "long": (60, 800, I)}

    def score(self, panel):
        v = panel.volume.replace(0, np.nan)
        s, lg = self.p["short"], self.p["long"]
        return np.log(v.rolling(s, min_periods=_mp(s)).mean() / v.rolling(lg, min_periods=_mp(lg)).mean())


class XSSharpeMomentum(XSFactor):
    name = "xs_sharpe_mom"
    theory = "Risk-adjusted momentum — Rachev, Jašić, Stoyanov & Fabozzi (2007); Barroso & Santa-Clara (2015)"
    defaults = {"lookback": 180}
    space = {"lookback": (20, 800, I)}

    def score(self, panel):
        n = self.p["lookback"]
        r = panel.logret
        return r.rolling(n, min_periods=_mp(n)).mean() / r.rolling(n, min_periods=_mp(n)).std()


class XSFrogInThePan(XSFactor):
    name = "xs_frog"
    theory = "Frog-in-the-pan / information discreteness — Da, Gurun & Warachka (2014), RFS"
    defaults = {"lookback": 180}
    space = {"lookback": (30, 800, I)}

    def score(self, panel):
        n = self.p["lookback"]
        r = panel.logret
        pret = r.rolling(n, min_periods=_mp(n)).sum()
        pos = (r > 0).astype(float).where(r.notna()).rolling(n, min_periods=_mp(n)).mean()
        neg = (r < 0).astype(float).where(r.notna()).rolling(n, min_periods=_mp(n)).mean()
        discreteness = np.sign(pret) * (neg - pos)
        return pret * (1 - discreteness)  # reward smooth, continuous momentum


class XS52WeekHigh(XSFactor):
    name = "xs_52w_high"
    theory = "52-week-high momentum — George & Hwang (2004), J. Finance"
    defaults = {"lookback": 2190}
    space = {"lookback": (200, 2500, I)}

    def score(self, panel):
        return panel.close / panel.close.rolling(self.p["lookback"], min_periods=150).max()


class XSResidualMomentum(XSFactor):
    name = "xs_residual_mom"
    theory = "Residual momentum — Blitz, Huij & Martens (2011), J. Empirical Finance"
    defaults = {"lookback": 180}
    space = {"lookback": (30, 800, I)}

    def score(self, panel):
        n = self.p["lookback"]
        r, m = panel.logret, panel.market
        beta = r.rolling(n, min_periods=_mp(n)).cov(m).div(m.rolling(n, min_periods=_mp(n)).var(), axis=0)
        resid = r - beta.mul(m, axis=0)
        return resid.rolling(n, min_periods=_mp(n)).sum() / resid.rolling(n, min_periods=_mp(n)).std()


class XSRelativeStrength(XSFactor):
    name = "xs_rel_strength"
    theory = "Relative strength vs moving average — Faber (2010), Relative Strength Strategies for Investing"
    defaults = {"ma": 120}
    space = {"ma": (20, 600, I)}

    def score(self, panel):
        n = self.p["ma"]
        return np.log(panel.close / panel.close.rolling(n, min_periods=_mp(n)).mean())


XS_REGISTRY: dict[str, type[XSFactor]] = {c.name: c for c in (
    XSMomentum, XSReversal, XSLowVol, XSBettingAgainstBeta, XSMax, XSSkew, XSIlliquidity,
    XSAttention, XSSharpeMomentum, XSFrogInThePan, XS52WeekHigh, XSResidualMomentum, XSRelativeStrength)}

# portfolio-construction parameters, evolved alongside the factors
PORTFOLIO_DEFAULTS = {"rebalance": 6, "top_k": 3, "inv_vol": 0, "market_ma": 0}
PORTFOLIO_SPACE = {"rebalance": (1, 84, I), "top_k": (1, 6, I), "inv_vol": (0, 1, I), "market_ma": (0, 400, I)}


def combined_score(factors: list[XSFactor], panel: Panel) -> pd.DataFrame:
    """Teams average the members' cross-sectional percentile ranks."""
    ranks = [f.score(panel).replace([np.inf, -np.inf], np.nan).rank(axis=1, pct=True) for f in factors]
    out = ranks[0]
    for r in ranks[1:]:
        out = out.add(r, fill_value=np.nan)
    return out / len(ranks)


def simulate_xs(score: pd.DataFrame, panel: Panel, port: dict[str, Any], bars_per_year: int,
                target_vol: float = 0.40, cost_bps: float = 15.0, max_gross: float = 1.0,
                min_trade: float = 0.02, tradable: pd.DataFrame | None = None,
                delist_haircut: float | None = None) -> tuple[pd.Series, pd.Series]:
    """Long-only top-k portfolio with drifting weights, rebalanced every `rebalance` bars.
    Returns (net return series, gross exposure series).

    Point-in-time options (Q6, off by default so frozen candidates are unchanged):
    ``tradable`` (time x token bool) restricts selection to the universe at t; with
    ``delist_haircut`` a held token whose price disappears (delisting / gap) is force-sold at its
    last close minus the haircut, instead of being carried at a stale price."""
    close = panel.close
    simple = close.pct_change().to_numpy()
    sc = score.reindex_like(close).to_numpy()
    if tradable is not None:
        sc = np.where(tradable.reindex_like(close).fillna(False).to_numpy(dtype=bool), sc, np.nan)
    vol = panel.logret.rolling(72, min_periods=24).std().to_numpy() * math.sqrt(bars_per_year)
    T, N = close.shape
    use_filter = port["market_ma"] >= 20
    if use_filter:
        idx = panel.market.fillna(0).cumsum()
        ok_market = (idx > idx.rolling(port["market_ma"], min_periods=20).mean()).to_numpy()
    w = np.zeros(N)
    rets = np.zeros(T)
    gross = np.zeros(T)
    reb, k = max(1, port["rebalance"]), max(1, port["top_k"])
    cost = cost_bps / 1e4
    for t in range(T):
        if t > 0:
            if delist_haircut is not None:
                gone = (w > 0) & np.isnan(simple[t])
                if gone.any():  # forced exit at the last close minus the haircut, plus costs
                    rets[t] -= float(w[gone].sum()) * (delist_haircut + cost_bps / 1e4)
                    w = np.where(gone, 0.0, w)
            r = np.nan_to_num(simple[t])
            port_r = float(np.dot(w, r))
            rets[t] += port_r
            grown = w * (1 + r)
            total = 1 + rets[t]   # includes a forced-exit loss, if any (else equal to 1 + port_r)
            w = grown / total if total > 0 else grown
        if t % reb == 0:
            s = sc[t]
            valid = ~np.isnan(s) & ~np.isnan(vol[t]) & ~np.isnan(simple[t])
            target = np.zeros(N)
            if valid.sum() >= k + 1 and (not use_filter or ok_market[t]):
                order = np.argsort(np.where(valid, s, -np.inf))[::-1][:k]
                raw = 1 / vol[t, order] if port["inv_vol"] else np.ones(k)
                raw = raw / raw.sum()
                port_vol = float(np.dot(raw, vol[t, order]))  # conservative: ignores diversification
                scale = min(max_gross, target_vol / port_vol) if port_vol > 0 else 0.0
                target[order] = raw * scale
            delta = target - w
            if np.abs(delta).sum() >= min_trade or (target.sum() == 0 and w.sum() > 0):
                rets[t] -= np.abs(delta).sum() * cost
                w = target
        gross[t] = w.sum()
    return pd.Series(rets, index=close.index), pd.Series(gross, index=close.index)
