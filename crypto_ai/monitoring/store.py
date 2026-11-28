"""StateStore: what the core engine did, per bar, in one SQLite file (dashboard data layer).

Written by a subscriber on the Orchestrator's message bus, so backtest, paper, dry-run and live
produce the same tables. The dashboard opens the file READ ONLY (``StateStore.open_readonly``).
No secrets are stored: only prices, positions, fills, risk state and events.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, mode TEXT, started TEXT, label TEXT,
    assets TEXT, config TEXT, provenance TEXT);
CREATE TABLE IF NOT EXISTS equity (run_id TEXT, ts TEXT, equity REAL, gross REAL, target REAL,
    drawdown_ath REAL, drawdown_peak REAL, halted INTEGER, cooldown INTEGER, leverage_cap REAL,
    funding_paid REAL, fees_paid REAL, slippage_paid REAL);
CREATE TABLE IF NOT EXISTS positions (run_id TEXT, ts TEXT, asset TEXT, units REAL, exposure REAL,
    target REAL, price REAL, realized_vol REAL);
CREATE TABLE IF NOT EXISTS fills (run_id TEXT, ts TEXT, asset TEXT, side TEXT, qty REAL, price REAL,
    notional REAL, fee REAL, extra TEXT);
CREATE TABLE IF NOT EXISTS risk_events (run_id TEXT, ts TEXT, type TEXT, details TEXT);
CREATE TABLE IF NOT EXISTS snapshots (run_id TEXT, key TEXT, ts TEXT, data TEXT, PRIMARY KEY (run_id, key));
CREATE INDEX IF NOT EXISTS ix_equity ON equity(run_id, ts);
CREATE INDEX IF NOT EXISTS ix_positions ON positions(run_id, ts);
"""


class StateStore:
    def __init__(self, path: str | Path, readonly: bool = False):
        self.path = Path(path)
        if readonly:
            self.db = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True)
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(self.path)
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.executescript(SCHEMA)
        self.readonly = readonly
        self._pending = 0

    @classmethod
    def open_readonly(cls, path: str | Path) -> "StateStore":
        return cls(path, readonly=True)

    # ---- writing ---------------------------------------------------------------------------
    def start_run(self, run_id: str, mode: str, label: str = "", assets: list[str] | None = None,
                  config: dict | None = None, provenance: dict | None = None) -> None:
        self.db.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?,?,?)",
                        (run_id, mode, datetime.now(timezone.utc).isoformat(timespec="seconds"), label,
                         json.dumps(assets or []), json.dumps(config or {}, default=str),
                         json.dumps(provenance or {}, default=str)))
        self.db.commit()

    def _exec(self, sql: str, row: tuple) -> None:
        self.db.execute(sql, row)
        self._pending += 1
        if self._pending >= 500:
            self.flush()

    def flush(self) -> None:
        self.db.commit()
        self._pending = 0

    def close(self) -> None:
        if not self.readonly:
            self.flush()
        self.db.close()

    def attach(self, orch, run_id: str, mode: str, label: str = "", flush_every_bar: bool = False,
               record_from=None) -> None:
        """Subscribe to an Orchestrator's bus; every decision cycle becomes rows in the store.
        Paper/live pass ``flush_every_bar=True`` so each bar is on disk immediately. Bars before
        ``record_from`` (warm-up without orders) are not recorded."""
        import pandas as pd
        cutoff = pd.Timestamp(record_from) if record_from is not None else None

        def live(ts) -> bool:
            return cutoff is None or pd.Timestamp(ts) >= cutoff

        venue, engine = orch.venue, orch.engine
        self.start_run(run_id, mode, label, config={"risk": vars(orch.cfg.risk), "perps": vars(orch.cfg.perps)},
                       provenance=getattr(venue, "provenance", {}))
        targets: dict[str, dict[str, Any]] = {}
        last_state = {"halted": False, "cooldown": 0}

        def on_target(m):
            if live(m.timestamp):
                targets[m.payload["asset"]] = m.payload

        def on_fill(m):
            if not live(m.timestamp):
                return
            p = dict(m.payload)
            core = [p.pop(k, None) for k in ("asset", "side", "qty", "price", "notional", "fee")]
            self._exec("INSERT INTO fills VALUES (?,?,?,?,?,?,?,?,?)", (run_id, str(m.timestamp), *core,
                                                                        json.dumps(p, default=str)))

        def on_event(m):
            if not live(m.timestamp):
                return
            self._exec("INSERT INTO risk_events VALUES (?,?,?,?)",
                       (run_id, str(m.timestamp), m.topic, json.dumps(m.payload, default=str)))

        def on_status(m):
            if not live(m.timestamp):
                return
            ts, s, r = str(m.timestamp), m.payload, engine.risk
            ath = r.all_time_high or s["equity"]
            peak = r.peak_equity or s["equity"]
            self._exec("INSERT INTO equity VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                run_id, ts, s["equity"], s["exposure"], s["target"], 1 - s["equity"] / ath if ath else 0.0,
                1 - s["equity"] / peak if peak else 0.0, int(r.halted), int(r.cooldown), float(r.leverage_cap),
                float(getattr(venue, "funding_paid", 0.0)), float(getattr(venue, "fees_paid", 0.0)),
                float(getattr(venue, "slippage_paid", 0.0))))
            eq = s["equity"] or 0.0
            for a, px in engine.last_marks.items():
                units = venue.position(a)
                t = targets.get(a, {})
                self._exec("INSERT INTO positions VALUES (?,?,?,?,?,?,?,?)", (
                    run_id, ts, a, units, units * px / eq if eq else 0.0, t.get("exposure", 0.0), px,
                    t.get("realized_vol", 0.0)))
            # stop transitions become explicit events
            if r.halted and not last_state["halted"]:
                self._exec("INSERT INTO risk_events VALUES (?,?,?,?)", (run_id, ts, "hard_stop", json.dumps(
                    {"equity": eq, "all_time_high": ath})))
            if r.cooldown > last_state["cooldown"]:
                self._exec("INSERT INTO risk_events VALUES (?,?,?,?)", (run_id, ts, "circuit_breaker", json.dumps(
                    {"equity": eq, "cooldown_bars": r.cooldown})))
            last_state.update(halted=r.halted, cooldown=r.cooldown)
            targets.clear()
            if flush_every_bar:
                save_signals(ts)
                self.flush()

        latest_signals: dict[str, list] = {}

        def on_signal(m):  # live only: the latest signal of every agent per asset
            latest_signals[m.payload["asset"]] = m.payload["signals"]

        def save_signals(ts):
            if not latest_signals:
                return
            assets = sorted(latest_signals)
            fam = {s.label: s.category for s in orch.strategies}
            agents = sorted({x["strategy_id"] for a in assets for x in latest_signals[a]}, key=lambda n: (fam.get(n, ""), n))
            val = {(a, x["strategy_id"]): x["signal"] for a in assets for x in latest_signals[a]}
            self.save_snapshot(run_id, "signals", ts, {"asof": ts, "assets": assets, "agents": agents,
                                                       "families": [fam.get(n, "") for n in agents],
                                                       "values": [[val.get((a, n)) for a in assets] for n in agents]})

        bus = orch.bus
        if flush_every_bar:  # signals are published per bar only when someone listens: keep backtests fast
            bus.subscribe("signal", on_signal)
        bus.subscribe("target", on_target)
        bus.subscribe("fill", on_fill)
        bus.subscribe("status", on_status)
        for topic in ("rejected", "liquidation", "intrabar_stop"):
            bus.subscribe(topic, on_event)

    def save_snapshot(self, run_id: str, key: str, ts: str, data: dict) -> None:
        self.db.execute("INSERT OR REPLACE INTO snapshots VALUES (?,?,?,?)", (run_id, key, ts, json.dumps(data, default=str)))
        self.db.commit()

    def snapshot(self, run_id: str, key: str) -> dict | None:
        try:
            rows = self.query("SELECT data FROM snapshots WHERE run_id=? AND key=?", (run_id, key))
        except sqlite3.OperationalError:  # older store without the table
            return None
        return json.loads(rows[0]["data"]) if rows else None

    # ---- reading -----------------------------------------------------------------------------
    def query(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        cur = self.db.execute(sql, params)
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]

    def runs(self) -> list[dict[str, Any]]:
        return self.query("SELECT * FROM runs ORDER BY started")
