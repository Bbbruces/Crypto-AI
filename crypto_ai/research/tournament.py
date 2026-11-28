"""Evolutionary tournament of trading agents.

Every candidate is either a single agent (one strategy + parameters) or a *team*
(an equal-weight average of several agents' signals). Each generation:

  1. all candidates are simulated on every asset of the universe (net of costs);
  2. they are ranked on the TRAIN period;
  3. the best survive (elites), get mutated parameters, are combined into teams,
     and fresh random agents are added to keep exploring.

Overfitting guards
  * chronological split: train (60%) / validation (20%) / test (20%);
  * evolution only ever sees TRAIN; the champion is picked on VALIDATION;
  * TEST is evaluated exactly once, for the champion and a pre-specified baseline;
  * Deflated Sharpe Ratio corrects the validation result for the number of trials;
  * early stopping when validation stops improving.
"""

from __future__ import annotations

import json
import logging
import math
import random
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ..strategies import REGISTRY, build_strategy
from .simulate import SimConfig, metrics, simulate_asset
from .stats import deflated_sharpe, sharpe_pvalue

log = logging.getLogger(__name__)
PERIODS = ("train", "val", "test")
_FOLDS = 6
_TIME_PENALTY = 0.5
_MIN_EXPOSURE = 0.10
_FUNDING: dict[str, np.ndarray] = {}
_REGIMES: pd.Series | None = None
_VAL_FOLDS = 3
FOLD_CAP = 3.0
_CORE: dict | None = None        # marginal objective: {"res": results of the core, "w": weight, "base": scores}

Member = tuple[str, tuple[tuple[str, Any], ...]]


def member(name: str, params: dict[str, Any] | None = None) -> Member:
    return (name, tuple(sorted((params or {}).items())))


def member_label(m: Member) -> str:
    return build_strategy({"name": m[0], "params": dict(m[1])}).label


@dataclass
class Candidate:
    members: tuple[Member, ...]
    origin: str = "default"
    generation: int = 0
    scores: dict[str, dict[str, Any]] = field(default_factory=dict)

    @property
    def key(self) -> tuple[Member, ...]:
        return tuple(sorted(self.members))

    @property
    def label(self) -> str:
        names = [member_label(m) for m in self.members]
        return names[0] if len(names) == 1 else "TEAM[" + " + ".join(names) + "]"

    def fitness(self, period: str = "train") -> float:
        return self.scores.get(period, {}).get("fitness", -math.inf)

    def to_json(self) -> dict[str, Any]:
        return {"members": [{"name": n, "params": dict(p)} for n, p in self.members],
                "label": self.label, "origin": self.origin, "generation": self.generation,
                "scores": self.scores}


@dataclass
class TournamentConfig:
    generations: int = 15
    patience: int = 4
    elites: int = 15
    mutations_per_elite: int = 2
    teams: int = 20
    immigrants: int = 15
    max_team: int = 8
    split: tuple[float, float] = (0.6, 0.8)
    selection: str = "cv"        # cv: walk-forward folds over the development period | split: train/val
    folds: int = 6
    time_penalty: float = 0.5    # penalise Sharpe that is inconsistent across folds
    min_exposure: float = 0.10   # below this average exposure, fitness is scaled down (no "always flat")
    cuts: tuple[str, str] | None = None  # explicit (validation start, validation end); overrides `split`
    val_folds: int = 3
    shortlist: int = 10          # dev_cv_val: champion = best validation among the top-N on development
    objective: str = "standalone"  # standalone | marginal: improvement of a core portfolio when the candidate joins
    core_weight: float = 0.2       # marginal: sleeve weight given to the candidate inside the core portfolio
    min_trades: int = 3
    consistency_penalty: float = 0.25
    seed: int = 42
    workers: int = 4


# ---------------------------------------------------------------------------------
# worker-side state (inherited by forked processes)
_UNIVERSE: dict[str, pd.DataFrame] = {}
_SIM: SimConfig = SimConfig()
_SIGNAL_CACHE: dict[tuple[Member, str], np.ndarray] = {}


def _signal(m: Member, sym: str) -> np.ndarray:
    key = (m, sym)
    if key not in _SIGNAL_CACHE:
        strat = build_strategy({"name": m[0], "params": dict(m[1])})
        df = _UNIVERSE[sym]
        s = strat.signals(df).to_numpy().copy()
        s[: min(strat.warmup, len(s))] = 0.0
        _SIGNAL_CACHE[key] = s
    return _SIGNAL_CACHE[key]


def _simulate(members: tuple[Member, ...]) -> dict[str, pd.Series]:
    out = {}
    for sym, df in _UNIVERSE.items():
        sig = np.mean([_signal(m, sym) for m in members], axis=0)
        ret, expo, _ = simulate_asset(sig, df["close"].to_numpy(), _SIM, df["low"].to_numpy(),
                                      df["high"].to_numpy(), _FUNDING.get(sym))  # same rules as core.Engine
        out[sym] = (pd.Series(ret, index=df.index), pd.Series(expo, index=df.index))
    return out


def _sharpe(r: np.ndarray, bpy: int) -> float:
    r = r[~np.isnan(r)]
    return float(r.mean() / r.std() * math.sqrt(bpy)) if len(r) > 5 and r.std() > 0 else 0.0


def extended_score(results, lo, hi, folds: int, min_trades: int, penalty: float) -> dict[str, Any]:
    """Robust multi-criteria fitness on [lo, hi):
    median and worst of fold Sharpes (each capped at +/-3 so one extreme period cannot win),
    fold dispersion, the worst market regime, a drawdown penalty beyond 50%, an exposure floor
    and a minimum activity; Sortino and Calmar are reported alongside."""
    bpy = _SIM.bars_per_year
    rets = {s: _slice(r, lo, hi) for s, (r, _) in results.items()}
    expo = {s: _slice(e, lo, hi) for s, (_, e) in results.items()}
    port = pd.DataFrame(rets).mean(axis=1, skipna=True).dropna()
    gross = pd.DataFrame(expo).abs().mean(axis=1, skipna=True).reindex(port.index).fillna(0)
    if len(port) < 50:
        return {"fitness": -math.inf}
    m = metrics(port.to_numpy(), gross.to_numpy(), bpy)
    edges = np.linspace(0, len(port), folds + 1).astype(int)
    fs = np.array([_sharpe(port.iloc[a:b].to_numpy(), bpy) for a, b in zip(edges[:-1], edges[1:])])
    fsc = np.clip(fs, -FOLD_CAP, FOLD_CAP)
    regime_sharpe = {}
    if _REGIMES is not None:
        reg = _REGIMES.reindex(port.index, method="ffill")
        for name in ("bull", "bear", "sideways"):
            mask = (reg == name).to_numpy()
            if mask.sum() > 100:
                regime_sharpe[name] = _sharpe(port.to_numpy()[mask], bpy)
    worst_regime = min(np.clip(list(regime_sharpe.values()), -FOLD_CAP, FOLD_CAP)) if regime_sharpe else 0.0
    downside = port[port < 0].std() * math.sqrt(bpy)
    sortino = float(port.mean() * bpy / downside) if downside > 0 else 0.0
    years = len(port) / bpy
    cagr = (1 + m["ret"]) ** (1 / years) - 1 if years > 0 and m["ret"] > -1 else -1.0
    calmar = cagr / m["maxdd"] if m["maxdd"] > 0 else 0.0
    asset_sh = [_sharpe(r.to_numpy(), bpy) for r in rets.values() if len(r) > 50]
    fit = (float(np.median(fsc)) + 0.25 * float(fsc.min()) - 0.25 * float(fsc.std()) + 0.25 * worst_regime
           - penalty * float(np.std(asset_sh)) - 2.0 * max(0.0, m["maxdd"] - 0.5))
    trades = np.mean([int((np.abs(np.diff(e.to_numpy())) > 1e-12).sum()) for e in expo.values()])
    if trades < min_trades:
        fit = min(fit, 0.0)
    if fit > 0 and _MIN_EXPOSURE > 0:
        fit *= min(1.0, m["exposure"] / _MIN_EXPOSURE)
    return {**m, "fitness": float(fit), "fold_sharpes": fs.tolist(), "folds_positive": float((fs > 0).mean()),
            "regime_sharpe": regime_sharpe, "sortino": sortino, "calmar": float(calmar), "cagr": float(cagr),
            "avg_trades": float(trades), "asset_sharpe": dict(zip(rets, asset_sh))}


def blend(core: dict, cand: dict, w: float) -> dict:
    """Portfolio with the candidate's sleeve at weight w and the core at 1 - w (per asset)."""
    out = {}
    for sym in core:
        rc, ec = core[sym]
        rk, ek = cand[sym]
        out[sym] = ((1 - w) * rc + w * rk, (1 - w) * ec + w * ek)
    return out


def _worker_signal(args):
    m, sym = args
    return (m, sym), _signal(m, sym)


def _worker_eval(args):
    members, cuts, periods, penalty, min_trades = args
    try:
        res = _simulate(members)
        out = score(res, cuts, [p for p in periods if p not in ("cv", "devx", "valx")], penalty, min_trades)
        if "cv" in periods:
            out["cv"] = _cv_score(res, cuts, penalty, min_trades)
        if _CORE is not None:
            res = blend(_CORE["res"], res, _CORE["w"])
        if "devx" in periods:
            out["devx"] = extended_score(res, None, cuts[0], _FOLDS, min_trades, penalty)
        if "valx" in periods:
            out["valx"] = extended_score(res, cuts[0], cuts[1], _VAL_FOLDS, min_trades, penalty)
        if _CORE is not None:  # marginal fitness = improvement over the core portfolio alone
            for k in ("devx", "valx"):
                if k in out:
                    out[k]["standalone_fitness"] = None
                    out[k]["fitness"] = out[k]["fitness"] - _CORE["base"][k]["fitness"]
                    out[k]["marginal_sharpe"] = out[k]["sharpe"] - _CORE["base"][k]["sharpe"]
        return out
    except Exception as exc:  # a broken parameter combo should not kill the tournament
        return {"error": f"{type(exc).__name__}: {exc}"}


def period_slices(cuts: tuple[pd.Timestamp, pd.Timestamp]) -> dict[str, tuple[Any, Any]]:
    return {"train": (None, cuts[0]), "val": (cuts[0], cuts[1]), "test": (cuts[1], None),
            "dev": (None, cuts[1])}


def _cv_score(results, cuts, penalty: float, min_trades: int) -> dict[str, Any]:
    """Walk-forward consistency: split the development period (everything before the
    test cut) into consecutive folds and reward strategies that work in most of them."""
    bpy = _SIM.bars_per_year
    port = pd.DataFrame({s: _slice(r, None, cuts[1]) for s, (r, _) in results.items()}).mean(axis=1, skipna=True)
    edges = np.linspace(0, len(port), _FOLDS + 1).astype(int)
    fold_sharpes = []
    for a, b in zip(edges[:-1], edges[1:]):
        r = port.iloc[a:b].to_numpy()
        fold_sharpes.append(float(r.mean() / r.std() * math.sqrt(bpy)) if r.std() > 0 else 0.0)
    fs = np.array(fold_sharpes)
    dev = score(results, cuts, ("dev",), penalty, min_trades)["dev"]
    fitness = float(fs.mean() - _TIME_PENALTY * fs.std()) - penalty * float(np.std(list(dev["asset_sharpe"].values())))
    if dev.get("avg_trades", 0) < min_trades:
        fitness = min(fitness, 0.0)
    if fitness > 0 and _MIN_EXPOSURE > 0:
        fitness *= min(1.0, dev.get("exposure", 0.0) / _MIN_EXPOSURE)
    return {**dev, "fitness": fitness, "fold_sharpes": fold_sharpes,
            "folds_positive": float((fs > 0).mean())}


def _slice(s: pd.Series, lo, hi) -> pd.Series:
    if lo is not None:
        s = s[s.index >= lo]
    if hi is not None:
        s = s[s.index < hi]
    return s


def score(results: dict[str, tuple[pd.Series, pd.Series]], cuts, periods, penalty: float,
          min_trades: int) -> dict[str, dict[str, Any]]:
    bpy = _SIM.bars_per_year
    out: dict[str, dict[str, Any]] = {}
    for period in periods:
        lo, hi = period_slices(cuts)[period]
        rets, asset_sharpes, trades = {}, {}, []
        for sym, (ret, pos) in results.items():
            r, p = _slice(ret, lo, hi), _slice(pos, lo, hi)
            if len(r) < 50:
                continue
            m = metrics(r.to_numpy(), p.to_numpy(), bpy)
            rets[sym] = r
            asset_sharpes[sym] = m["sharpe"]
            trades.append(m["trades"])
        if not rets:
            out[period] = {"fitness": -math.inf}
            continue
        port = pd.DataFrame(rets).mean(axis=1, skipna=True)
        pos_df = pd.DataFrame({s: _slice(results[s][1], lo, hi) for s in rets}).abs().mean(axis=1)
        pm = metrics(port.to_numpy(), pos_df.to_numpy(), bpy)
        sh = np.array(list(asset_sharpes.values()))
        fitness = pm["sharpe"] - penalty * float(sh.std())
        if np.mean(trades) < min_trades:
            fitness = min(fitness, 0.0)
        out[period] = {**pm, "fitness": float(fitness), "assets_positive": float((sh > 0).mean()),
                       "avg_trades": float(np.mean(trades)), "asset_sharpe": asset_sharpes}
    return out


def portfolio_returns(members: tuple[Member, ...], cuts, period: str) -> pd.Series:
    lo, hi = period_slices(cuts)[period]
    res = _simulate(members)
    return pd.DataFrame({s: _slice(r, lo, hi) for s, (r, _) in res.items()}).mean(axis=1, skipna=True)


# ---------------------------------------------------------------------------------
class Tournament:
    def __init__(self, universe: dict[str, pd.DataFrame], sim: SimConfig, cfg: TournamentConfig,
                 out_dir: Path, funding: dict[str, np.ndarray] | None = None, regimes: pd.Series | None = None):
        global _UNIVERSE, _SIM, _FOLDS, _TIME_PENALTY, _MIN_EXPOSURE, _FUNDING, _REGIMES, _VAL_FOLDS
        _UNIVERSE, _SIM, _FOLDS, _TIME_PENALTY = universe, sim, cfg.folds, cfg.time_penalty
        _MIN_EXPOSURE, _FUNDING, _REGIMES, _VAL_FOLDS = cfg.min_exposure, funding or {}, regimes, cfg.val_folds
        _SIGNAL_CACHE.clear()
        self.universe = universe
        self.sim = sim
        self.cfg = cfg
        self.out = out_dir
        self.out.mkdir(parents=True, exist_ok=True)
        self.rng = random.Random(cfg.seed)
        self.prior_trials = 0  # trials of earlier real-data runs (from the registry)
        self.evaluated: dict[tuple[Member, ...], Candidate] = {}
        self.history: list[dict[str, Any]] = []
        global _CORE
        _CORE = None
        start = min(df.index[0] for df in universe.values())
        end = max(df.index[-1] for df in universe.values())
        span = end - start
        self.cuts = (start + span * cfg.split[0], start + span * cfg.split[1])
        if cfg.cuts:
            self.cuts = tuple(pd.Timestamp(c, tz="UTC") if pd.Timestamp(c).tzinfo is None else pd.Timestamp(c)
                              for c in cfg.cuts)
        if cfg.selection == "dev_cv_val":
            self.sel, self.pick, self.eval_periods = "devx", "valx", ("devx", "valx")
        elif cfg.selection == "cv":
            self.sel, self.pick, self.eval_periods = "cv", "cv", ("cv",)
        else:
            self.sel, self.pick, self.eval_periods = "train", "val", ("train", "val")

    def set_core(self, members: tuple[Member, ...], weight: float) -> dict[str, Any]:
        """Marginal objective: score candidates by how much they improve this core portfolio."""
        global _CORE
        _CORE = None
        self._evaluate([Candidate(members, "core")], periods=("devx",))  # warms the signal cache
        res = _simulate(members)
        base = {"devx": extended_score(res, None, self.cuts[0], _FOLDS, self.cfg.min_trades, self.cfg.consistency_penalty),
                "valx": extended_score(res, self.cuts[0], self.cuts[1], _VAL_FOLDS, self.cfg.min_trades,
                                       self.cfg.consistency_penalty)}
        self.evaluated.clear()
        _CORE = {"res": res, "w": weight, "base": base}
        return base

    # ---- variation operators ---------------------------------------------------
    def _mutate_member(self, m: Member, scale: float = 0.3) -> Member:
        cls = REGISTRY[m[0]]
        params = dict(cls.defaults, **dict(m[1]))
        for k, (lo, hi, kind) in cls.space.items():
            if self.rng.random() < 0.5:
                v = params[k]
                if lo > 0:
                    v = v * math.exp(self.rng.gauss(0, scale))
                else:
                    v = v + self.rng.gauss(0, scale * (hi - lo) / 2)
                v = min(max(v, lo), hi)
                params[k] = int(round(v)) if kind == "int" else float(v)
        return member(m[0], {k: v for k, v in params.items() if v != cls.defaults[k]})

    def _random_member(self) -> Member:
        name = self.rng.choice(sorted(REGISTRY))
        cls = REGISTRY[name]
        params = {}
        for k, (lo, hi, kind) in cls.space.items():
            if lo > 0 and hi / lo > 10:
                v = math.exp(self.rng.uniform(math.log(lo), math.log(hi)))
            else:
                v = self.rng.uniform(lo, hi)
            params[k] = int(round(v)) if kind == "int" else float(v)
        return member(name, params)

    def _team(self, pool: list[Candidate]) -> tuple[Member, ...]:
        size = self.rng.randint(2, self.cfg.max_team)
        members: list[Member] = []
        for c in self.rng.sample(pool, min(len(pool), size * 2)):
            for m in c.members:
                if m[0] not in {x[0] for x in members}:
                    members.append(m)
            if len(members) >= size:
                break
        return tuple(members[:size])

    # ---- evaluation --------------------------------------------------------------
    def _evaluate(self, cands: list[Candidate], periods=None) -> None:
        periods = periods or self.eval_periods
        todo = [c for c in cands if c.key not in self.evaluated]
        args = [(c.members, self.cuts, periods, self.cfg.consistency_penalty, self.cfg.min_trades) for c in todo]
        need = sorted({(m, sym) for c in todo for m in c.members for sym in _UNIVERSE if (m, sym) not in _SIGNAL_CACHE},
                      key=str)
        if need and self.cfg.workers > 1:
            # compute signals in parallel once; later forks inherit the filled cache
            with ProcessPoolExecutor(self.cfg.workers) as ex:
                for key, sig in ex.map(_worker_signal, need, chunksize=2):
                    _SIGNAL_CACHE[key] = sig
        if self.cfg.workers > 1 and len(todo) > 8:
            # warm the signal cache for single agents in the parent so forks inherit it
            with ProcessPoolExecutor(self.cfg.workers) as ex:
                results = list(ex.map(_worker_eval, args, chunksize=4))
        else:
            results = [_worker_eval(a) for a in args]
        for c, res in zip(todo, results):
            if "error" in res:
                log.debug("candidate %s failed: %s", c.label, res["error"])
                continue
            c.scores = res
            self.evaluated[c.key] = c

    def ranked(self, period: str = "train", pool=None) -> list[Candidate]:
        pool = list(self.evaluated.values()) if pool is None else pool
        return sorted(pool, key=lambda c: c.fitness(period), reverse=True)

    def champion(self) -> Candidate:
        if self.sel == "devx":  # optimise on development, select on validation among the shortlist
            short = [c for c in self.ranked("devx")[: self.cfg.shortlist] if c.fitness("devx") > 0]
            return self.ranked("valx", short)[0] if short else self.ranked("devx")[0]
        if self.sel == "cv":
            return self.ranked("cv")[0]
        eligible = [c for c in self.evaluated.values() if c.fitness("train") > 0]
        return self.ranked("val", eligible or None)[0]

    # ---- main loop -----------------------------------------------------------------
    def run(self) -> Candidate:
        cfg = self.cfg
        population = [Candidate((member(n),), "default", 0) for n in sorted(REGISTRY)]
        best_val, stale = -math.inf, 0
        for gen in range(cfg.generations):
            self._evaluate(population)
            ranked = self.ranked(self.sel, [c for c in population if c.key in self.evaluated])
            top = self.ranked(self.sel)[0]
            champ = self.champion()
            objective = top.fitness(self.sel) if self.sel == "devx" else champ.fitness(self.pick)
            improved = objective > best_val + 0.01
            best_val, stale = (objective, 0) if improved else (best_val, stale + 1)
            self.history.append({
                "generation": gen, "evaluated_total": len(self.evaluated), "population": len(population),
                "best_train": top.fitness(self.sel), "best_train_label": top.label,
                "best_train_val": top.fitness(self.pick),
                "champion": champ.label, "champion_val": champ.fitness(self.pick),
                "champion_train": champ.fitness(self.sel),
            })
            log.info("gen %2d | evaluated %4d | best %s %.2f (%s) | champion %s %.2f %s",
                     gen, len(self.evaluated), self.sel, top.fitness(self.sel), top.label[:60], self.pick,
                     champ.fitness(self.pick), "↑" if improved else "")
            if stale >= cfg.patience:
                log.info("early stop: validation has not improved for %d generations", cfg.patience)
                break
            elites = ranked[: cfg.elites]
            nxt: list[Candidate] = list(elites)
            for e in elites:
                for _ in range(cfg.mutations_per_elite):
                    i = self.rng.randrange(len(e.members))
                    ms = list(e.members)
                    ms[i] = self._mutate_member(ms[i])
                    nxt.append(Candidate(tuple(ms), "mutation", gen + 1))
            for _ in range(cfg.teams):
                nxt.append(Candidate(self._team(elites), "team", gen + 1))
            for _ in range(cfg.immigrants):
                nxt.append(Candidate((self._random_member(),), "immigrant", gen + 1))
            seen, population = set(), []
            for c in nxt:
                if c.key not in seen:
                    seen.add(c.key)
                    population.append(self.evaluated.get(c.key, c))
        return self.champion()

    # ---- final, one-shot test ------------------------------------------------------
    def finalize(self, champ: Candidate, include_test: bool = True) -> dict[str, Any]:
        baseline = Candidate(tuple(member(n) for n in sorted(REGISTRY)), "baseline")
        periods = PERIODS + ("dev",) if include_test else ("train", "val", "dev")
        for c in (champ, baseline):
            res = _simulate(c.members)
            c.scores = score(res, self.cuts, periods, self.cfg.consistency_penalty, self.cfg.min_trades)
            c.scores["cv"] = _cv_score(res, self.cuts, self.cfg.consistency_penalty, self.cfg.min_trades)
        bh = {}
        for period in [p for p in periods if p != "dev"]:
            lo, hi = period_slices(self.cuts)[period]
            rets = pd.DataFrame({s: _slice(df["close"].pct_change(), lo, hi) for s, df in self.universe.items()})
            port = rets.mean(axis=1, skipna=True).fillna(0).to_numpy()
            bh[period] = metrics(port, np.ones(len(port)), self.sim.bars_per_year)

        n_trials = self.prior_trials + len(self.evaluated)
        sel_period = "dev" if self.sel == "cv" else "val"
        key = "cv" if self.sel == "cv" else "val"
        val_sharpes = np.array([c.scores[key].get("sharpe", 0.0) for c in self.evaluated.values()
                                if key in c.scores]) / math.sqrt(self.sim.bars_per_year)
        val_ret = portfolio_returns(champ.members, self.cuts, sel_period).to_numpy()
        dsr = deflated_sharpe(val_ret, n_trials, float(val_sharpes.var()))
        if not include_test:
            return {"selection": self.cfg.selection, "run_trials": len(self.evaluated), "champion": champ.to_json(), "n_trials": n_trials,
                    "deflated_sharpe_val": dsr, "test_evaluated": False, "buy_and_hold": bh,
                    "baseline_all_agents": baseline.to_json(), "cuts": [str(c) for c in self.cuts]}
        test_ret = portfolio_returns(champ.members, self.cuts, "test").to_numpy()
        p_test = sharpe_pvalue(test_ret)
        t = champ.scores["test"]
        verdict = {
            "test_return_positive": t["ret"] > 0,
            "test_sharpe_positive": t["sharpe"] > 0,
            "beats_buy_and_hold_risk_adjusted": t["sharpe"] > bh["test"]["sharpe"],
            "validation_survives_deflation": dsr > 0.95,
            "test_significant_5pct": p_test < 0.05,
        }
        from .datasets import burned
        burned_hits = burned(self.cuts[1], None)
        verdict["test_period_independent"] = not burned_hits
        verdict["profitable_system"] = all(verdict[k] for k in ("test_return_positive",
                                                                 "validation_survives_deflation",
                                                                 "test_significant_5pct",
                                                                 "test_period_independent"))
        return {"selection": self.cfg.selection, "run_trials": len(self.evaluated), "champion": champ.to_json(), "baseline_all_agents": baseline.to_json(), "buy_and_hold": bh,
                "n_trials": n_trials, "deflated_sharpe_val": dsr, "test_pvalue": p_test, "verdict": verdict,
                "cuts": [str(c) for c in self.cuts]}

    def finalize_dev_val(self, champ: Candidate) -> dict[str, Any]:
        """Development + validation report. The final holdout is not part of the data at all."""
        baseline = Candidate(tuple(member(n) for n in sorted(REGISTRY)), "baseline")
        for c in (champ, baseline):
            res = _simulate(c.members)
            c.scores["devx"] = extended_score(res, None, self.cuts[0], _FOLDS, self.cfg.min_trades,
                                              self.cfg.consistency_penalty)
            c.scores["valx"] = extended_score(res, self.cuts[0], self.cuts[1], _VAL_FOLDS, self.cfg.min_trades,
                                              self.cfg.consistency_penalty)
        bh = {}
        for name, (lo, hi) in {"devx": (None, self.cuts[0]), "valx": (self.cuts[0], self.cuts[1])}.items():
            rets = pd.DataFrame({s: _slice(df["close"].pct_change(), lo, hi) for s, df in self.universe.items()})
            port = rets.mean(axis=1, skipna=True).dropna().to_numpy()
            bh[name] = metrics(port, np.ones(len(port)), self.sim.bars_per_year)
        n_trials = self.prior_trials + len(self.evaluated)
        val_sharpes = np.array([c.scores["valx"].get("sharpe", 0.0) for c in self.evaluated.values()
                                if "valx" in c.scores]) / math.sqrt(self.sim.bars_per_year)
        val_ret = portfolio_returns(champ.members, self.cuts, "val").to_numpy()
        dsr = deflated_sharpe(val_ret, n_trials, float(val_sharpes.var()))
        v = champ.scores["valx"]
        verdict = {
            "validation_return_positive": v["ret"] > 0,
            "validation_sharpe_positive": v["sharpe"] > 0,
            "beats_buy_and_hold_risk_adjusted": v["sharpe"] > bh["valx"]["sharpe"],
            "validation_survives_deflation": dsr > 0.95,
            "holdout_sealed": True,
        }
        verdict["candidate_for_holdout"] = all(verdict[k] for k in ("validation_return_positive",
                                                                     "validation_survives_deflation",
                                                                     "beats_buy_and_hold_risk_adjusted"))
        return {"selection": "dev_cv_val", "run_trials": len(self.evaluated), "n_trials": n_trials,
                "champion": champ.to_json(), "baseline_all_agents": baseline.to_json(), "buy_and_hold": bh,
                "deflated_sharpe_val": dsr, "verdict": verdict, "cuts": [str(c) for c in self.cuts]}

    def save_dev_val(self, final: dict[str, Any]) -> None:
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        (self.out / "champion.json").write_text(json.dumps({
            "created": stamp, "weighting": "equal", "strategies": final["champion"]["members"],
            "label": final["champion"]["label"], "verdict": final["verdict"]}, indent=2))
        (self.out / "result.json").write_text(json.dumps(final, indent=2, default=str))
        rows = [{"label": c.label, "origin": c.origin, "gen": c.generation, "n_agents": len(c.members),
                 **{f"{p}_{k}": c.scores.get(p, {}).get(k) for p in ("devx", "valx")
                    for k in ("fitness", "sharpe", "sortino", "calmar", "ret", "maxdd", "exposure", "folds_positive")}}
                for c in self.ranked("devx")]
        pd.DataFrame(rows).to_csv(self.out / "leaderboard.csv", index=False)
        pd.DataFrame(self.history).to_csv(self.out / "generations.csv", index=False)
        gen0 = [c for c in self.evaluated.values() if c.origin == "default"]
        pd.DataFrame([{"agent": c.members[0][0], "category": REGISTRY[c.members[0][0]].category,
                       "theory": REGISTRY[c.members[0][0]].theory,
                       **{f"{p}_{k}": c.scores.get(p, {}).get(k) for p in ("devx", "valx")
                          for k in ("fitness", "sharpe", "folds_positive")},
                       **{f"dev_{r}": c.scores.get("devx", {}).get("regime_sharpe", {}).get(r) for r in ("bull", "bear", "sideways")}}
                      for c in gen0]).sort_values("devx_fitness", ascending=False).to_csv(self.out / "theories.csv", index=False)

    # ---- reporting ---------------------------------------------------------------------
    def save(self, final: dict[str, Any]) -> None:
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        (self.out / "champion.json").write_text(json.dumps({
            "created": stamp, "weighting": "equal",
            "strategies": final["champion"]["members"], "label": final["champion"]["label"],
            "verdict": final["verdict"]}, indent=2))
        (self.out / "result.json").write_text(json.dumps(final, indent=2, default=str))
        rows = []
        for c in self.ranked("val"):
            rows.append({"label": c.label, "origin": c.origin, "gen": c.generation, "n_agents": len(c.members),
                         **{f"{p}_{k}": c.scores.get(p, {}).get(k) for p in ("train", "val", "cv")
                            for k in ("fitness", "sharpe", "ret", "maxdd", "avg_trades", "exposure")}})
        pd.DataFrame(rows).to_csv(self.out / "leaderboard.csv", index=False)
        pd.DataFrame(self.history).to_csv(self.out / "generations.csv", index=False)
        gen0 = [c for c in self.evaluated.values() if c.origin == "default"]
        theory = pd.DataFrame([{
            "agent": c.members[0][0], "category": REGISTRY[c.members[0][0]].category,
            "theory": REGISTRY[c.members[0][0]].theory,
            "train_sharpe": c.scores[self.sel].get("sharpe"), "val_sharpe": c.scores[self.pick].get("sharpe"),
            "train_fitness": c.fitness(self.sel), "val_fitness": c.fitness(self.pick),
            "assets_positive_val": c.scores[self.pick].get("assets_positive"),
            "folds_positive": c.scores.get("cv", {}).get("folds_positive"),
        } for c in gen0]).sort_values("val_fitness", ascending=False)
        theory.to_csv(self.out / "theories.csv", index=False)


def null_universe(universe: dict[str, pd.DataFrame], seed: int = 0) -> dict[str, pd.DataFrame]:
    """Same assets, lengths and volatility, but returns are shuffled noise: no edge exists."""
    rng = np.random.default_rng(seed)
    out = {}
    for sym, df in universe.items():
        r = np.log(df["close"]).diff().dropna().to_numpy()
        r = rng.permutation(r - r.mean())
        close = df["close"].iloc[0] * np.exp(np.concatenate([[0.0], np.cumsum(r)]))
        ratio = close / df["close"].to_numpy()
        fake = df.copy()
        for col in ("open", "high", "low", "close"):
            fake[col] = df[col].to_numpy() * ratio
        out[sym] = fake
    return out


def block_bootstrap_universe(universe: dict[str, pd.DataFrame], funding: dict[str, np.ndarray] | None = None,
                             block: int = 42, seed: int = 0) -> tuple[dict[str, pd.DataFrame], dict[str, np.ndarray]]:
    """Null data with NO predictability but realistic structure: whole blocks of bars are
    resampled jointly for all assets (keeping cross-asset correlation and volatility
    clustering within blocks); returns are demeaned so there is no drift to harvest either.
    Each asset keeps its own availability window; funding is resampled with the same blocks."""
    rng = np.random.default_rng(seed)
    index = sorted(set().union(*[df.index for df in universe.values()]))
    idx = pd.DatetimeIndex(index)
    logret = pd.DataFrame({s: np.log(df["close"]).diff().reindex(idx) for s, df in universe.items()})
    logret = logret - logret.mean()
    common = logret.dropna().index
    pool = logret.index.get_indexer(common)
    n = len(idx)
    starts = rng.choice(pool[: max(1, len(pool) - block)], size=n // block + 2)
    order = np.concatenate([np.arange(s0, s0 + block) for s0 in starts])[:n]
    order = np.clip(order, 0, n - 1)
    out, fund = {}, {}
    for sym, df in universe.items():
        r = logret[sym].to_numpy()[order]
        r = pd.Series(r, index=idx).reindex(df.index).fillna(0.0).to_numpy().copy()
        r[0] = 0.0
        r[1:] -= r[1:].mean()  # exactly zero drift after resampling
        close = df["close"].iloc[0] * np.exp(np.cumsum(r))
        ratio = close / df["close"].to_numpy()
        fake = df.copy()
        for col in ("open", "high", "low", "close"):
            fake[col] = df[col].to_numpy() * ratio
        out[sym] = fake
        if funding and sym in funding:
            f_all = pd.Series(funding[sym], index=df.index).reindex(idx).to_numpy()[order]
            fund[sym] = pd.Series(f_all, index=idx).reindex(df.index).to_numpy()
    return out, fund
