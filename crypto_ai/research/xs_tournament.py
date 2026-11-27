"""Evolutionary tournament for cross-sectional strategies (same guards as the
single-asset tournament: walk-forward CV on the development period only, DSR,
null runs, one-shot test)."""

from __future__ import annotations

import json
import logging
import math
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .simulate import metrics
from .stats import deflated_sharpe, sharpe_pvalue
from .xsection import PORTFOLIO_DEFAULTS, PORTFOLIO_SPACE, XS_REGISTRY, Panel, combined_score, simulate_xs

log = logging.getLogger(__name__)
Factor = tuple[str, tuple[tuple[str, Any], ...]]


@dataclass
class XSCandidate:
    factors: tuple[Factor, ...]
    port: tuple[tuple[str, int], ...]
    origin: str = "default"
    generation: int = 0
    scores: dict[str, Any] = field(default_factory=dict)

    @property
    def key(self):
        return (tuple(sorted(self.factors)), self.port)

    @property
    def portfolio(self) -> dict[str, int]:
        return {**PORTFOLIO_DEFAULTS, **dict(self.port)}

    def build(self):
        return [XS_REGISTRY[n](**dict(p)) for n, p in self.factors]

    @property
    def label(self) -> str:
        names = [f.label for f in self.build()]
        p = self.portfolio
        core = names[0] if len(names) == 1 else "TEAM[" + " + ".join(names) + "]"
        extra = f" top{p['top_k']} reb{p['rebalance']}" + (" invvol" if p["inv_vol"] else "") + \
                (f" filterMA{p['market_ma']}" if p["market_ma"] >= 20 else "")
        return core + extra

    def to_json(self) -> dict[str, Any]:
        return {"kind": "cross_sectional", "factors": [{"name": n, "params": dict(p)} for n, p in self.factors],
                "portfolio": self.portfolio, "label": self.label, "origin": self.origin,
                "generation": self.generation, "scores": self.scores}


class XSTournament:
    def __init__(self, universe: dict[str, pd.DataFrame], bars_per_year: int, out_dir: Path,
                 cost_bps: float = 15.0, target_vol: float = 0.40, generations: int = 20, patience: int = 4,
                 folds: int = 6, time_penalty: float = 0.5, min_exposure: float = 0.10,
                 elites: int = 12, mutations: int = 3, teams: int = 15, immigrants: int = 12,
                 max_team: int = 5, test_fraction: float = 0.2, seed: int = 42):
        self.panel = Panel.from_universe(universe)
        self.universe = universe
        self.bpy = bars_per_year
        self.out = out_dir
        self.out.mkdir(parents=True, exist_ok=True)
        self.cost, self.tv = cost_bps, target_vol
        self.gens, self.patience, self.folds = generations, patience, folds
        self.time_penalty, self.min_exposure = time_penalty, min_exposure
        self.n_elites, self.n_mut, self.n_teams, self.n_imm, self.max_team = elites, mutations, teams, immigrants, max_team
        self.rng = random.Random(seed)
        idx = self.panel.close.index
        self.test_start = idx[0] + (idx[-1] - idx[0]) * (1 - test_fraction)
        self.evaluated: dict[Any, XSCandidate] = {}
        self.prior_trials = 0  # trials of earlier real-data runs (from the registry)
        self.history: list[dict[str, Any]] = []
        self._score_cache: dict[Factor, pd.DataFrame] = {}

    # ---- simulation ------------------------------------------------------------------
    def _rank(self, f: Factor) -> pd.DataFrame:
        if f not in self._score_cache:
            self._score_cache[f] = combined_score([XS_REGISTRY[f[0]](**dict(f[1]))], self.panel)
        return self._score_cache[f]

    def returns(self, c: XSCandidate) -> tuple[pd.Series, pd.Series]:
        ranks = [self._rank(f) for f in c.factors]
        score = sum(ranks[1:], ranks[0]) / len(ranks) if len(ranks) > 1 else ranks[0]
        return simulate_xs(score, self.panel, c.portfolio, self.bpy, self.tv, self.cost)

    def _cv(self, ret: pd.Series, gross: pd.Series) -> dict[str, Any]:
        dev = ret[ret.index < self.test_start]
        g = gross[gross.index < self.test_start]
        start = int(np.argmax(g.to_numpy() > 0)) if (g > 0).any() else 0
        dev, g = dev.iloc[start:], g.iloc[start:]  # ignore warm-up before the first position
        m = metrics(dev.to_numpy(), g.to_numpy(), self.bpy)
        edges = np.linspace(0, len(dev), self.folds + 1).astype(int)
        fs = []
        for a, b in zip(edges[:-1], edges[1:]):
            r = dev.iloc[a:b].to_numpy()
            fs.append(float(r.mean() / r.std() * math.sqrt(self.bpy)) if len(r) > 5 and r.std() > 0 else 0.0)
        fs = np.array(fs)
        fit = float(fs.mean() - self.time_penalty * fs.std())
        if fit > 0:
            fit *= min(1.0, m["exposure"] / self.min_exposure)
        if m["trades"] < 5:
            fit = min(fit, 0.0)
        return {**m, "fitness": fit, "fold_sharpes": fs.tolist(), "folds_positive": float((fs > 0).mean())}

    def evaluate(self, cands: list[XSCandidate]) -> None:
        for c in cands:
            if c.key in self.evaluated:
                continue
            try:
                ret, gross = self.returns(c)
            except Exception as exc:
                log.debug("failed %s: %s", c.label, exc)
                continue
            c.scores = {"cv": self._cv(ret, gross)}
            self.evaluated[c.key] = c

    def ranked(self, pool=None) -> list[XSCandidate]:
        pool = list(self.evaluated.values()) if pool is None else pool
        return sorted(pool, key=lambda c: c.scores["cv"]["fitness"], reverse=True)

    # ---- variation ---------------------------------------------------------------------
    def _jitter(self, params: dict, defaults: dict, space: dict, scale=0.35) -> dict:
        p = {**defaults, **params}
        for k, (lo, hi, kind) in space.items():
            if self.rng.random() < 0.5:
                v = p[k]
                v = v * math.exp(self.rng.gauss(0, scale)) if lo > 0 and v > 0 else v + self.rng.gauss(0, scale * (hi - lo) / 2)
                v = min(max(v, lo), hi)
                p[k] = int(round(v)) if kind == "int" else float(v)
        return {k: v for k, v in p.items() if v != defaults[k]}

    def _mutate(self, c: XSCandidate, gen: int) -> XSCandidate:
        factors = list(c.factors)
        if self.rng.random() < 0.6:
            i = self.rng.randrange(len(factors))
            n, p = factors[i]
            cls = XS_REGISTRY[n]
            factors[i] = (n, tuple(sorted(self._jitter(dict(p), cls.defaults, cls.space).items())))
            port = c.port
        else:
            port = tuple(sorted(self._jitter(dict(c.port), PORTFOLIO_DEFAULTS, PORTFOLIO_SPACE).items()))
        return XSCandidate(tuple(factors), port, "mutation", gen)

    def _team(self, pool: list[XSCandidate], gen: int) -> XSCandidate:
        size = self.rng.randint(2, self.max_team)
        fs: list[Factor] = []
        for c in self.rng.sample(pool, min(len(pool), size * 2)):
            for f in c.factors:
                if f[0] not in {x[0] for x in fs}:
                    fs.append(f)
        return XSCandidate(tuple(fs[:size]), self.rng.choice(pool).port, "team", gen)

    def _immigrant(self, gen: int) -> XSCandidate:
        n = self.rng.choice(sorted(XS_REGISTRY))
        cls = XS_REGISTRY[n]
        p = {k: (int(round(v)) if kind == "int" else v) for k, (lo, hi, kind) in cls.space.items()
             for v in [math.exp(self.rng.uniform(math.log(max(lo, 1e-9)), math.log(hi))) if lo > 0 else self.rng.uniform(lo, hi)]}
        port = {k: int(round(self.rng.uniform(lo, hi))) for k, (lo, hi, _) in PORTFOLIO_SPACE.items()}
        return XSCandidate(((n, tuple(sorted(p.items()))),), tuple(sorted(port.items())), "immigrant", gen)

    # ---- main loop -------------------------------------------------------------------
    def run(self) -> XSCandidate:
        pop = []
        for n in sorted(XS_REGISTRY):
            for port in ({}, {"market_ma": 120}, {"rebalance": 42}):
                pop.append(XSCandidate(((n, ()),), tuple(sorted(port.items())), "default", 0))
        best, stale = -math.inf, 0
        for gen in range(self.gens):
            self.evaluate(pop)
            champ = self.ranked()[0]
            f = champ.scores["cv"]["fitness"]
            improved = f > best + 0.01
            best, stale = (f, 0) if improved else (best, stale + 1)
            self.history.append({"generation": gen, "evaluated_total": len(self.evaluated),
                                 "champion": champ.label, "champion_fitness": f})
            log.info("xs gen %2d | %4d evaluated | champion %.2f %s", gen, len(self.evaluated), f, champ.label[:90])
            if stale >= self.patience:
                break
            elites = self.ranked([c for c in pop if c.key in self.evaluated])[: self.n_elites]
            nxt = list(elites)
            nxt += [self._mutate(e, gen + 1) for e in elites for _ in range(self.n_mut)]
            nxt += [self._team(elites, gen + 1) for _ in range(self.n_teams)]
            nxt += [self._immigrant(gen + 1) for _ in range(self.n_imm)]
            seen, pop = set(), []
            for c in nxt:
                if c.key not in seen:
                    seen.add(c.key)
                    pop.append(self.evaluated.get(c.key, c))
        return self.ranked()[0]

    def finalize(self, champ: XSCandidate, include_test: bool) -> dict[str, Any]:
        ret, gross = self.returns(champ)
        dev = ret[ret.index < self.test_start]
        sharpes = np.array([c.scores["cv"]["sharpe"] for c in self.evaluated.values()]) / math.sqrt(self.bpy)
        n_trials = self.prior_trials + len(self.evaluated)
        dsr = deflated_sharpe(dev[gross[gross.index < self.test_start].cumsum() > 0].to_numpy(),
                              n_trials, float(sharpes.var()))
        out: dict[str, Any] = {"champion": champ.to_json(), "n_trials": n_trials,
                               "run_trials": len(self.evaluated),
                               "deflated_sharpe_dev": dsr, "test_start": str(self.test_start),
                               "test_evaluated": include_test}
        ew = self.panel.close.pct_change().mean(axis=1, skipna=True).fillna(0)
        dev_mask = ew.index < self.test_start
        out["equal_weight_dev"] = metrics(ew[dev_mask].to_numpy(), np.ones(dev_mask.sum()), self.bpy)
        if include_test:
            t = ret[ret.index >= self.test_start]
            g = gross[gross.index >= self.test_start]
            out["test"] = metrics(t.to_numpy(), g.to_numpy(), self.bpy)
            out["test_pvalue"] = sharpe_pvalue(t.to_numpy())
            out["equal_weight_test"] = metrics(ew[~dev_mask].to_numpy(), np.ones((~dev_mask).sum()), self.bpy)
            from .datasets import burned
            out["test_burned"] = bool(burned(self.test_start, None))
        (self.out / "xs_result.json").write_text(json.dumps(out, indent=2, default=str))
        (self.out / "champion.json").write_text(json.dumps(champ.to_json(), indent=2, default=str))
        rows = [{"label": c.label, "origin": c.origin, "gen": c.generation,
                 **{k: c.scores["cv"].get(k) for k in ("fitness", "sharpe", "ret", "maxdd", "exposure", "folds_positive")}}
                for c in self.ranked()]
        pd.DataFrame(rows).to_csv(self.out / "leaderboard.csv", index=False)
        pd.DataFrame(self.history).to_csv(self.out / "generations.csv", index=False)
        return out
