"""SM1.3 collection loop: schedules discovery, polls and syncs as small resumable work units.

Jobs and their intervals (``[collect]`` in config/smart_money.toml):

=================  ======================  ================================================
job                interval                work
=================  ======================  ================================================
positions          position_poll_s         clearinghouseState per tracked trader (inline)
market_snapshot    market_snapshot_s       metaAndAssetCtxs
perp_dexs          perp_dexs_s             perpDexs (archived only)
discovery          discovery_s             leaderboard, then screen every candidate
traders            trader_refresh_s        fills, ledger, funding per tracked trader
market_history     market_refresh_s        fundingHistory + candles per coin
=================  ======================  ================================================

Every job except ``positions`` is split into units of at most ``slice_pages`` requests. Units run
one at a time from a queue; before each unit the loop checks whether a position poll is due, so a
long backfill can never starve the polls (all requests share the client's weight limiter). A
unit that is not finished (``done: False``) goes to the back of the queue and continues from its
persisted cursor next time. A failing unit is logged and recorded in the run stats (the failed
HTTP response itself is already archived by the client) and the loop goes on.

The last completion time of each job is persisted (``collect_state``), so a restarted loop or a
``--once`` run (Windows Task Scheduler) only runs jobs whose interval has elapsed. On a fresh
database every job is due.
"""

from __future__ import annotations

import logging
import time
from collections import Counter, deque
from dataclasses import asdict, dataclass
from typing import Callable

from ..config import SmartMoneyConfig
from ..discovery.leaderboard import discover, latest_candidates
from ..discovery.screen import screen_trader
from ..hyperliquid.client import InfoClient
from ..store import SmartMoneyStore
from .common import ensure_collect_schema, get_state, set_state, tracked_traders
from .fills import sync_fills
from .funding import sync_funding
from .ledger import sync_ledger
from .market import archive_perp_dexs, market_coins, snapshot_market, sync_candles, sync_funding_history
from .positions import poll_positions

log = logging.getLogger(__name__)

SCHEDULE = "schedule"
JOB_ORDER = ("market_snapshot", "perp_dexs", "discovery", "traders", "market_history")


@dataclass
class Unit:
    job: str
    key: str
    fn: Callable[[], dict | None]


class Collector:
    def __init__(self, cfg: SmartMoneyConfig, store: SmartMoneyStore, client: InfoClient, *,
                 max_traders: int | None = None, sleep: Callable[[float], None] = time.sleep):
        self.cfg = cfg
        self.store = store
        self.client = client
        self.sleep = sleep
        self.max_traders = cfg.collect.max_traders if max_traders is None else max_traders
        ensure_collect_schema(store)
        c = cfg.collect
        self.intervals_s = {"positions": c.position_poll_s, "market_snapshot": c.market_snapshot_s,
                            "perp_dexs": c.perp_dexs_s, "discovery": c.discovery_s,
                            "traders": c.trader_refresh_s, "market_history": c.market_refresh_s}
        self.last_done: dict[str, int | None] = {}
        for job in self.intervals_s:
            st = get_state(store, SCHEDULE, job)
            self.last_done[job] = st[0] if st else None
        self.queue: deque[Unit] = deque()
        self.pending: Counter = Counter()
        self.failed: dict[str, bool] = {}
        self.stats: dict = {"units": 0, "errors": 0, "position_polls": 0, "jobs_done": Counter(), "error_list": []}

    # ---- scheduling --------------------------------------------------------------------------
    def is_due(self, job: str, now: int) -> bool:
        last = self.last_done.get(job)
        return self.pending[job] == 0 and (last is None or now - last >= self.intervals_s[job] * 1000)

    def mark_done(self, job: str) -> None:
        now = self.client.now_ms()
        if self.failed.pop(job, False) and job != "positions":
            # a job with errors is retried after retry_after_error_s instead of a full interval
            retry = min(self.cfg.collect.retry_after_error_s, self.intervals_s[job])
            now = now - (self.intervals_s[job] - retry) * 1000
        self.last_done[job] = now
        set_state(self.store, SCHEDULE, job, now, None, now)
        self.stats["jobs_done"][job] += 1

    def enqueue_due(self, now: int) -> None:
        for job in JOB_ORDER:
            if self.is_due(job, now):
                self.queue.append(Unit(job, "plan", self._planner(job)))
                self.pending[job] += 1

    def _planner(self, job: str) -> Callable[[], dict]:
        """Units are planned lazily, so e.g. ``traders`` sees the result of a discovery that ran first."""
        cfg, client, store = self.cfg, self.client, self.store
        if job == "market_snapshot":
            return lambda: snapshot_market(client, store)
        if job == "perp_dexs":
            return lambda: archive_perp_dexs(client)

        if job == "discovery":
            def plan_discovery():
                res = discover(client, store, cfg)
                res.pop("addresses", None)
                res["follow_up"] = [Unit("discovery", f"screen:{a}",
                                         (lambda a=a, r=r: screen_trader(client, store, cfg, a, r)))
                                    for a, r in latest_candidates(store)]
                return res
            return plan_discovery

        if job == "traders":
            def plan_traders():
                units = []
                for a in tracked_traders(store, self.max_traders):
                    units += [Unit(job, f"fills:{a}", lambda a=a: sync_fills(client, store, cfg, a)),
                              Unit(job, f"ledger:{a}", lambda a=a: sync_ledger(client, store, cfg, a)),
                              Unit(job, f"funding:{a}", lambda a=a: sync_funding(client, store, cfg, a))]
                return {"follow_up": units}
            return plan_traders

        if job == "market_history":
            def plan_market():
                units = []
                for coin in market_coins(store, cfg):
                    units += [Unit(job, f"fundingHistory:{coin}",
                                   lambda c=coin: sync_funding_history(client, store, cfg, c)),
                              Unit(job, f"candles:{coin}", lambda c=coin: sync_candles(client, store, cfg, c))]
                return {"follow_up": units}
            return plan_market
        raise ValueError(f"unknown job {job!r}")

    # ---- execution ---------------------------------------------------------------------------
    def _record_error(self, job: str, key: str, exc: Exception) -> None:
        self.stats["errors"] += 1
        self.failed[job] = True
        log.warning("%s %s failed: %s: %s", job, key, type(exc).__name__, exc)
        if len(self.stats["error_list"]) < self.cfg.collect.max_errors_in_stats:
            self.stats["error_list"].append({"job": job, "key": key, "error": f"{type(exc).__name__}: {exc}"[:300],
                                             "response_id": getattr(exc, "response_id", None),
                                             "at_ms": self.client.now_ms()})

    def run_unit(self, unit: Unit) -> None:
        self.stats["units"] += 1
        try:
            res = unit.fn() or {}
        except Exception as exc:  # one trader/coin must never stop the loop
            self._record_error(unit.job, unit.key, exc)
            res = {}
        follow = res.get("follow_up") or []
        for u in reversed(follow):  # depth-first: a job's own units run before later jobs
            self.queue.appendleft(u)
        self.pending[unit.job] += len(follow)
        if res.get("done") is False:
            self.queue.append(unit)  # unfinished slice: continue later, after other work
            return
        self.pending[unit.job] -= 1
        if self.pending[unit.job] == 0:
            self.mark_done(unit.job)
            log.info("job %s done (units so far %d, errors %d, weight %d)", unit.job, self.stats["units"],
                     self.stats["errors"], self.client.stats["weight"])
        elif self.stats["units"] % 25 == 0:
            log.info("progress: %d units, %d queued, last %s %s, errors %d, weight %d", self.stats["units"],
                     len(self.queue), unit.job, unit.key, self.stats["errors"], self.client.stats["weight"])

    def poll_all_positions(self) -> None:
        traders = tracked_traders(self.store, self.max_traders)
        if not traders:
            return  # nothing tracked yet (fresh database): poll as soon as discovery has run
        for a in traders:
            try:
                poll_positions(self.client, self.store, a)
                self.stats["position_polls"] += 1
            except Exception as exc:
                self._record_error("positions", a, exc)
        self.mark_done("positions")

    def _idle_s(self, now: int) -> float:
        waits = [(self.last_done[j] or 0) + self.intervals_s[j] * 1000 - now for j in self.intervals_s]
        return min(1.0, max(0.05, min(waits) / 1000))  # short naps keep Ctrl+C responsive

    def run(self, once: bool = False) -> dict:
        """Run until Ctrl+C, or (``once``) until every due job has finished."""
        self.store.start_run("collect --once" if once else "collect", self.cfg.digest(), asdict(self.cfg))
        status = "ok"
        try:
            if once:
                self.enqueue_due(self.client.now_ms())
            while True:
                now = self.client.now_ms()
                if not once and self.is_due("positions", now):
                    self.poll_all_positions()
                if not once:
                    self.enqueue_due(now)
                if self.queue:
                    self.run_unit(self.queue.popleft())
                elif once:
                    if self.is_due("positions", self.client.now_ms()):
                        self.poll_all_positions()  # --once: one round at the end, after discovery and backfill
                    break
                else:
                    self.sleep(self._idle_s(now))
        except KeyboardInterrupt:
            status = "interrupted"
            log.info("collect: interrupted, state is saved; restart resumes")
        except BaseException:
            status = "failed"
            raise
        finally:
            stats = dict(self.stats, client=dict(self.client.stats), jobs_done=dict(self.stats["jobs_done"]),
                         queued=len(self.queue))
            self.store.end_run(status, stats)
        return dict(stats, status=status)
