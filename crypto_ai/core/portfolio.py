"""Portfolio Manager: combines agent signals into a target exposure per asset."""

from __future__ import annotations

import math

import numpy as np


class PortfolioManager:
    """Weights agents by recent risk-adjusted performance (EWMA Sharpe of each agent's
    own hypothetical PnL) blended with regime affinity, or equally.

    Performance is tracked per (asset, agent)."""

    def __init__(self, halflife: int = 168, min_weight: float = 0.05, regime_tilt: float = 0.5,
                 weighting: str = "adaptive"):
        if weighting not in ("adaptive", "equal"):
            raise ValueError("weighting must be 'adaptive' or 'equal'")
        self.alpha = 1 - math.exp(math.log(0.5) / halflife)
        self.min_weight = min_weight
        self.regime_tilt = regime_tilt
        self.weighting = weighting
        self.prev: dict[tuple[str, str], float] = {}
        self.mean: dict[tuple[str, str], float] = {}
        self.var: dict[tuple[str, str], float] = {}

    def sharpe(self, asset: str, agent: str) -> float:
        k = (asset, agent)
        return self.mean.get(k, 0.0) / math.sqrt(self.var.get(k, 1e-8) + 1e-12)

    def _update(self, k: tuple[str, str], bar_return: float) -> None:
        if k not in self.prev:
            return
        pnl = self.prev[k] * bar_return
        m = self.mean.get(k, 0.0)
        v = self.var.get(k, 1e-8)
        m_new = (1 - self.alpha) * m + self.alpha * pnl
        self.var[k] = (1 - self.alpha) * (v + self.alpha * (pnl - m) ** 2)
        self.mean[k] = m_new

    def combine(self, asset: str, signals: dict[str, float], affinities: dict[str, dict[str, float]],
                regime: str, bar_return: float) -> tuple[float, dict[str, float]]:
        """Update agent performance with the last bar's return, then combine the new signals.
        Returns (raw exposure in [-1, 1], agent weights)."""
        names = list(signals)
        if not names:
            return 0.0, {}
        perf, affinity = [], []
        for n in names:
            k = (asset, n)
            self._update(k, bar_return)
            perf.append(max(self.sharpe(asset, n), 0.0))
            affinity.append(affinities.get(n, {}).get(regime, 1.0))
            self.prev[k] = signals[n]
        values = np.array([signals[n] for n in names], dtype=float)
        if self.weighting == "equal":
            w = np.full(len(names), 1 / len(names))
        else:
            perf_w = np.array(perf)
            perf_w = perf_w / perf_w.sum() if perf_w.sum() > 0 else np.full(len(names), 1 / len(names))
            aff_w = np.array(affinity) / np.sum(affinity)
            w = (1 - self.regime_tilt) * perf_w + self.regime_tilt * aff_w
            w = np.maximum(w, self.min_weight)
            w = w / w.sum()
        return float(np.clip(np.dot(w, values), -1, 1)), dict(zip(names, map(float, w)))

    def state(self) -> dict:
        return {"prev": {f"{a}|{n}": v for (a, n), v in self.prev.items()},
                "mean": {f"{a}|{n}": v for (a, n), v in self.mean.items()},
                "var": {f"{a}|{n}": v for (a, n), v in self.var.items()}}


class RobustPortfolioManager:
    """Portfolio-level agent allocation (phase 3).

    Each bar, every agent's pnl proxy (previous signal x bar return, averaged over assets)
    is recorded. Every `rebalance_every` bars the target weights are rebuilt:

      1. probation: agents observed for fewer than `min_obs` bars get no weight
      2. long-horizon evidence: EWMA Sharpe (halflife `perf_halflife`) shrunk towards zero by
         n / (n + `shrink_bars`), so a few good weeks barely move anything
      3. gate: agents whose shrunk Sharpe is <= `min_sharpe` are excluded
      4. risk budget: Hierarchical Risk Parity over the remaining agents' pnl covariance,
         multiplied by the evidence above the hurdle, (shrunk Sharpe - min_sharpe) ** perf_tilt
         (equal risk across weak and strong clusters destroyed value in development data)
      5. caps: at most `max_weight` per agent and `max_cluster_weight` per correlation
         cluster (clusters re-estimated at each rebalance)
      6. smoothing: weights move a fraction `smoothing` of the way to the target per rebalance

    Until any agent is eligible, all agents are weighted equally.
    """

    def __init__(self, min_obs: int = 540, perf_halflife: int = 1095, shrink_bars: int = 1095,
                 min_sharpe: float = 0.25, perf_tilt: float = 1.0, max_weight: float = 0.15,
                 max_cluster_weight: float = 0.60, cluster_corr: float = 0.5, rebalance_every: int = 42,
                 smoothing: float = 0.25, window: int = 2190, bars_per_year: int = 2190,
                 long_only: bool = False, vol_halflife: int = 48, cost_bps: float = 15.0):
        self.min_obs, self.shrink_bars, self.min_sharpe = min_obs, shrink_bars, min_sharpe
        self.alpha = 1 - math.exp(math.log(0.5) / perf_halflife)
        self.perf_tilt, self.max_weight, self.max_cluster_weight = perf_tilt, max_weight, max_cluster_weight
        self.cluster_dist = math.sqrt(max(0.0, 0.5 * (1 - cluster_corr)))
        self.rebalance_every, self.smoothing, self.window = rebalance_every, smoothing, window
        self.bpy = bars_per_year
        self.long_only = long_only  # judge agents only on the side that can actually be traded
        self.cost = cost_bps / 1e4    # turnover cost per unit of exposure change
        self.vol_alpha = 1 - math.exp(math.log(0.5) / vol_halflife)
        self.asset_var: dict[str, float] = {}
        self.weighting = "robust"
        self.prev: dict[tuple[str, str], float] = {}
        self.history: dict[str, list[float]] = {}
        self.n_obs: dict[str, int] = {}
        self.mean: dict[str, float] = {}
        self.var: dict[str, float] = {}
        self.weights: dict[str, float] = {}
        self._bar = 0
        self._ts = None
        self.last_rebalance: dict = {}

    # -- performance bookkeeping --------------------------------------------------------
    def begin_bar(self, timestamp, bar_returns: dict[str, float], signals: dict[str, dict[str, float]]) -> None:
        if timestamp == self._ts:
            return
        self._ts = timestamp
        agents = {n for sig in signals.values() for n in sig}
        # volatility-normalised bar returns, so agents are compared per unit of risk
        z = {}
        for a, r in bar_returns.items():
            v = self.asset_var.get(a)
            if v is not None and v > 0:
                z[a] = r / math.sqrt(v)
            self.asset_var[a] = r * r if v is None else (1 - self.vol_alpha) * v + self.vol_alpha * r * r
        sig_now = {(a, n): (max(v, 0.0) if self.long_only else v) for a, sig in signals.items() for n, v in sig.items()}
        for n in agents:
            pnl = []
            for a in z:
                if (a, n) not in self.prev:
                    continue
                held = max(self.prev[(a, n)], 0.0) if self.long_only else self.prev[(a, n)]
                turnover = abs(sig_now.get((a, n), 0.0) - held)
                # net of trading costs, in units of volatility (z): a churning agent pays for it
                pnl.append(held * z[a] - self.cost * turnover / math.sqrt(self.asset_var[a]))
            if not pnl:
                continue
            x = float(np.mean(pnl))
            h = self.history.setdefault(n, [])
            h.append(x)
            if len(h) > self.window:
                del h[0]
            self.n_obs[n] = self.n_obs.get(n, 0) + 1
            m, v = self.mean.get(n, 0.0), self.var.get(n, 0.0)
            self.mean[n] = (1 - self.alpha) * m + self.alpha * x
            self.var[n] = (1 - self.alpha) * (v + self.alpha * (x - m) ** 2)
        for a, sig in signals.items():
            for n, v in sig.items():
                self.prev[(a, n)] = v
        if not self.weights:
            self.weights = {n: 1 / len(agents) for n in agents} if agents else {}
        self._bar += 1
        if self._bar % self.rebalance_every == 0:
            self._rebalance(sorted(agents))

    def shrunk_sharpe(self, agent: str) -> float:
        n = self.n_obs.get(agent, 0)
        if n == 0:
            return 0.0
        raw = self.mean.get(agent, 0.0) / math.sqrt(self.var.get(agent, 0.0) + 1e-18) * math.sqrt(self.bpy)
        return raw * n / (n + self.shrink_bars)

    def _rebalance(self, agents: list[str]) -> None:
        from .hrp import average_linkage, cap_weights, clusters_at, corr_distance, hrp_weights

        eligible = [a for a in agents if self.n_obs.get(a, 0) >= self.min_obs]
        if not eligible:
            return  # keep equal weights during the initial observation period
        scores = {a: self.shrunk_sharpe(a) for a in eligible}
        keep = [a for a in eligible if scores[a] > self.min_sharpe]
        target = {a: 0.0 for a in agents}
        if keep:
            L = min(len(self.history[a]) for a in keep)
            X = np.array([self.history[a][-L:] for a in keep]).T
            cov = np.cov(X.T) if len(keep) > 1 else np.array([[X.var()]])
            cov = np.atleast_2d(cov) + np.eye(len(keep)) * 1e-12
            base = hrp_weights(cov)
            # risk budget proportional to the evidence above the hurdle: diversification only
            # pays between sources that each have their own positive edge
            evidence = np.array([scores[a] - self.min_sharpe for a in keep]) ** self.perf_tilt
            w = base * evidence
            groups = None
            if len(keep) > 2:
                sd = np.sqrt(np.diag(cov))
                corr = np.clip(cov / np.outer(sd, sd), -1, 1)
                groups = clusters_at(average_linkage(corr_distance(corr)), len(keep), self.cluster_dist)
            cap = max(self.max_weight, 1.0 / len(keep))  # caps must be feasible
            w = cap_weights(w / w.sum(), cap, groups, self.max_cluster_weight)
            target.update(dict(zip(keep, w)))
        new = {a: (1 - self.smoothing) * self.weights.get(a, 0.0) + self.smoothing * target[a] for a in agents}
        total = sum(new.values())
        self.weights = {a: v / total for a, v in new.items()} if total > 0 else new
        self.last_rebalance = {"eligible": len(eligible), "kept": len(keep), "target": target}

    # -- same interface as PortfolioManager ---------------------------------------------------
    def sharpe(self, asset: str, agent: str) -> float:
        return self.shrunk_sharpe(agent)

    def combine(self, asset: str, signals: dict[str, float], affinities, regime: str,
                bar_return: float) -> tuple[float, dict[str, float]]:
        if not signals:
            return 0.0, {}
        w = {n: self.weights.get(n, 1 / len(signals)) for n in signals}
        total = sum(w.values())
        if total <= 0:
            return 0.0, w
        exp = sum(w[n] * signals[n] for n in signals) / total
        return float(np.clip(exp, -1, 1)), {n: v / total for n, v in w.items()}

    def state(self) -> dict:
        return {"weights": dict(self.weights), "n_obs": dict(self.n_obs), "mean": dict(self.mean),
                "var": dict(self.var)}


class EnsemblePortfolioManager:
    """Combines agent signals with a configurable ensemble rule (core/ensemble.py).

    Input hygiene, always reported in ``last_diagnostics[asset]`` and counted in ``anomalies``:
      * missing member signal or invalid value (NaN, inf, not a number): treated per ``on_missing``
        ("zero" keeps the weights and uses a neutral 0; "exclude" gives weight 0 and renormalises)
      * extreme value outside [-1, 1]: clipped
      * signals from agents that are not members: ignored
    The returned weights are the EFFECTIVE member weights of this bar. The Risk Manager decides the
    final position independently, as for every other Portfolio Manager.
    """

    def __init__(self, cfg, bars_per_year: int = 2190):
        from dataclasses import asdict, is_dataclass

        from ..config import EnsembleConfig
        from .ensemble import AGGREGATORS, ALIASES, ClusterQuality
        if isinstance(cfg, dict):
            cfg = EnsembleConfig(**cfg)
        self.cfg = cfg
        self.method = ALIASES.get(cfg.method, cfg.method)
        if self.method not in AGGREGATORS:
            raise ValueError(f"unknown ensemble method {cfg.method!r}; known: {sorted(AGGREGATORS)}")
        if cfg.on_missing not in ("zero", "exclude"):
            raise ValueError("ensemble.on_missing must be 'zero' or 'exclude'")
        if self.method in ("cluster_vote", "quality_cluster_vote"):
            missing = [m for m in cfg.members if m not in cfg.clusters]
            if not cfg.clusters or missing:
                raise ValueError(f"cluster methods need a cluster id for every member; missing: {missing[:5]}")
        self.online_quality = self.method == "quality_cluster_vote" and not cfg.cluster_weights
        self.quality = ClusterQuality(cfg.quality_halflife, cfg.quality_min_obs, bars_per_year) if self.online_quality else None
        self.last_diagnostics: dict[str, dict] = {}
        self.anomalies = {"missing": 0, "invalid": 0, "clipped": 0, "ignored": 0}
        self._cfg_dict = asdict(cfg) if is_dataclass(cfg) else dict(cfg)

    def sharpe(self, asset: str, agent: str) -> float:
        """Interface of the other managers (analyst payload); the ensemble does not track agents."""
        return 0.0

    def _inputs(self, signals: dict[str, float]):
        members = list(self.cfg.members) or list(signals)
        values, weights = np.zeros(len(members)), np.zeros(len(members))
        diag = {"missing": [], "invalid": [], "clipped": [], "ignored": sorted(set(signals) - set(members))}
        for i, m in enumerate(members):
            w = float(self.cfg.member_weights.get(m, 1.0))
            if m not in signals:
                diag["missing"].append(m)
                ok = False
            else:
                v = signals[m]
                ok = isinstance(v, (int, float, np.floating, np.integer)) and not isinstance(v, bool) and math.isfinite(float(v))
                if not ok:
                    diag["invalid"].append(m)
                else:
                    v = float(v)
                    if v > 1.0 or v < -1.0:
                        diag["clipped"].append(m)
                        v = min(1.0, max(-1.0, v))
                    values[i] = v
            weights[i] = w if ok or self.cfg.on_missing == "zero" else 0.0
        for k in self.anomalies:
            self.anomalies[k] += len(diag[k])
        return members, values, weights, diag

    def combine(self, asset: str, signals: dict[str, float], affinities, regime: str,
                bar_return: float) -> tuple[float, dict[str, float]]:
        from .ensemble import cluster_votes, combine
        if not signals and not self.cfg.members:
            return 0.0, {}
        members, values, weights, diag = self._inputs(signals)
        cids = np.array([self.cfg.clusters.get(m) for m in members], dtype=object) if self.method in (
            "cluster_vote", "quality_cluster_vote") else None
        cw = {k if not str(k).isdigit() else int(k): float(v) for k, v in self.cfg.cluster_weights.items()} or None
        if self.quality is not None:
            self.quality.update(asset, bar_return)                       # returns up to this bar only
            cw, diag["quality_fallback"] = self.quality.weights(asset, list(dict.fromkeys(cids.tolist())))
        exp = float(combine(values[None, :], self.method, weights, cids, cw, self.cfg.trim)[0])
        if self.quality is not None:
            self.quality.record_votes(asset, cluster_votes(values, weights, cids))
        eff = self._effective_weights(members, values, weights, cids, cw)
        diag["weights_changed"] = bool(diag["missing"] or diag["invalid"]) and self.cfg.on_missing == "exclude"
        self.last_diagnostics[asset] = diag
        return exp, eff

    def _effective_weights(self, members, values, weights, cids, cw) -> dict[str, float]:
        tot = weights.sum()
        if self.method not in ("cluster_vote", "quality_cluster_vote"):
            return {m: (float(w / tot) if tot > 0 else 0.0) for m, w in zip(members, weights)}
        out = {}
        clusters = [c for c in dict.fromkeys(cids.tolist()) if weights[cids == c].sum() > 0]
        cwt = {c: float((cw or {}).get(c, 1.0)) for c in clusters}
        total_c = sum(cwt.values())
        for m, w, c in zip(members, weights, cids):
            ct = weights[cids == c].sum()
            out[m] = float(w / ct * cwt.get(c, 0.0) / total_c) if ct > 0 and total_c > 0 else 0.0
        return out

    def state(self) -> dict:
        return {"config": self._cfg_dict, "anomalies": dict(self.anomalies),
                "quality": self.quality.state() if self.quality else None}
