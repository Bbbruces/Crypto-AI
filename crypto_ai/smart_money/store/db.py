"""SQLite store for SM1: raw response archive plus typed raw tables.

The archive implements the ``Archive`` protocol of the info client: every HTTP response is
recorded (content-addressed, gzip-compressed) before it is parsed. ``body(response_id)`` returns
the exact bytes, so derived tables can be rebuilt from the archive alone.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import sqlite3
import subprocess
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .schema import SCHEMA, SCHEMA_VERSION


def now_ms() -> int:
    return int(time.time() * 1000)


def code_version() -> str:
    """Git commit of the running code, or 'unknown' (recorded with every run)."""
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5,
                             cwd=Path(__file__).resolve().parent)
        if out.returncode == 0:
            dirty = subprocess.run(["git", "status", "--porcelain", "--", "crypto_ai/smart_money"],
                                   capture_output=True, text=True, timeout=5,
                                   cwd=Path(__file__).resolve().parents[3]).stdout.strip()
            return out.stdout.strip() + ("+dirty" if dirty else "")
    except (OSError, subprocess.SubprocessError):
        pass
    return "unknown"


class SmartMoneyStore:
    def __init__(self, path: str | Path, readonly: bool = False):
        self.path = Path(path)
        if readonly:
            self.db = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True)
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(self.path)
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA foreign_keys=ON")
            self.db.executescript(SCHEMA)
            self.db.execute("INSERT OR IGNORE INTO schema_meta VALUES ('schema_version', ?)", (SCHEMA_VERSION,))
            self.db.commit()
        self.readonly = readonly
        self.run_id: str | None = None

    def close(self) -> None:
        self.db.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        try:
            yield self.db
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    # ---- runs ----------------------------------------------------------------------------
    def start_run(self, command: str, config_digest: str = "", config: dict | None = None) -> str:
        self.run_id = f"{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-{uuid.uuid4().hex[:8]}"
        with self.tx() as db:
            db.execute("INSERT INTO collection_runs (run_id, started_ms, command, code_version, config_digest,"
                       " config_json, status) VALUES (?,?,?,?,?,?,?)",
                       (self.run_id, now_ms(), command, code_version(), config_digest,
                        json.dumps(config or {}, sort_keys=True, default=str), "running"))
        return self.run_id

    def end_run(self, status: str = "ok", stats: dict | None = None) -> None:
        if not self.run_id:
            return
        with self.tx() as db:
            db.execute("UPDATE collection_runs SET ended_ms=?, status=?, stats_json=? WHERE run_id=?",
                       (now_ms(), status, json.dumps(stats or {}, sort_keys=True, default=str), self.run_id))

    # ---- archive (Archive protocol) --------------------------------------------------------
    def record(self, *, endpoint: str, request: Any, status: int | None, body: bytes | None,
               fetched_at_ms: int, error: str | None = None) -> int:
        sha = None
        with self.tx() as db:
            if body is not None:
                sha = hashlib.sha256(body).hexdigest()
                exists = db.execute("SELECT 1 FROM blobs WHERE sha256=?", (sha,)).fetchone()
                if not exists:
                    db.execute("INSERT INTO blobs VALUES (?,?,?)",
                               (sha, len(body), gzip.compress(body, compresslevel=6, mtime=0)))
            req = request if isinstance(request, dict) else {"request": request}
            cur = db.execute(
                "INSERT INTO raw_responses (run_id, endpoint, request_json, user, coin, fetched_at_ms,"
                " http_status, body_sha256, error) VALUES (?,?,?,?,?,?,?,?,?)",
                (self.run_id, endpoint, json.dumps(req, sort_keys=True, separators=(",", ":")),
                 (req.get("user") or "").lower() or None, req.get("coin") or (req.get("req") or {}).get("coin"),
                 fetched_at_ms, status, sha, error))
            return int(cur.lastrowid)

    def body(self, response_id: int) -> bytes | None:
        row = self.db.execute("SELECT b.gz, b.sha256 FROM raw_responses r JOIN blobs b ON b.sha256=r.body_sha256"
                              " WHERE r.response_id=?", (response_id,)).fetchone()
        if row is None:
            return None
        raw = gzip.decompress(row[0])
        if hashlib.sha256(raw).hexdigest() != row[1]:
            raise ValueError(f"archive corruption: response {response_id} does not match its sha256")
        return raw

    def responses(self, endpoint: str | None = None, user: str | None = None) -> list[tuple]:
        """(response_id, endpoint, request_json, fetched_at_ms, http_status) in fetch order."""
        q = "SELECT response_id, endpoint, request_json, fetched_at_ms, http_status FROM raw_responses WHERE 1=1"
        args: list = []
        if endpoint:
            q += " AND endpoint=?"
            args.append(endpoint)
        if user:
            q += " AND user=?"
            args.append(user.lower())
        return self.db.execute(q + " ORDER BY response_id", args).fetchall()

    def verify_archive(self) -> dict:
        """Re-hash every blob. Returns counts; any mismatch is listed."""
        bad, n = [], 0
        for sha, gz in self.db.execute("SELECT sha256, gz FROM blobs"):
            n += 1
            if hashlib.sha256(gzip.decompress(gz)).hexdigest() != sha:
                bad.append(sha)
        return {"blobs": n, "corrupt": bad}

    # ---- simple typed writers (idempotent inserts) ----------------------------------------
    def add_trader(self, address: str, source: str, seen_ms: int | None = None) -> bool:
        with self.tx() as db:
            cur = db.execute("INSERT OR IGNORE INTO traders VALUES (?,?,?)",
                             (address.lower(), seen_ms or now_ms(), source))
            return cur.rowcount == 1

    def add_fills(self, address: str, fills: list[dict], fetched_ms: int, response_id: int | None) -> int:
        """Insert fills; existing (address, tid, hash, oid) rows are left untouched. Returns # new."""
        known = {"tid", "hash", "oid", "time", "coin", "side", "px", "sz", "startPosition", "dir",
                 "closedPnl", "fee", "feeToken", "crossed", "cloid", "twapId"}
        rows = []
        for f in fills:
            coin = f["coin"]
            dex = coin.split(":", 1)[0] if ":" in coin else ""
            extra = {k: v for k, v in f.items() if k not in known}
            rows.append((address.lower(), f["tid"], f.get("hash"), f.get("oid"), f["time"], coin, dex, f["side"],
                         f["px"], f["sz"], f.get("startPosition"), f.get("dir"), f.get("closedPnl"), f.get("fee"),
                         f.get("feeToken"), None if f.get("crossed") is None else int(bool(f["crossed"])),
                         f.get("cloid"), f.get("twapId"), json.dumps(extra, sort_keys=True) if extra else None,
                         fetched_ms, response_id))
        with self.tx() as db:
            before = db.total_changes
            db.executemany("INSERT OR IGNORE INTO raw_fills VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            return db.total_changes - before
