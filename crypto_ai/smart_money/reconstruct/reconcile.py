"""Rebuild ``position_events`` from raw tables and reconcile replayed sizes with polls.

Inputs are only ``raw_fills``, ``raw_positions`` and ``fill_coverage``. The output is fully
deterministic: rebuilding twice yields byte-identical rows (check with ``position_events_digest``).
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict

from ..config import ReconstructConfig, load_config
from .events import DERIVATION_VERSION, EVENT_TYPES, Fill, Poll, replay_coin, to_dec


def _addresses(db, address: str | None) -> list[str]:
    if address is not None:
        return [address.lower()]
    rows = db.execute("SELECT address FROM raw_fills UNION SELECT address FROM raw_positions"
                      " ORDER BY address").fetchall()
    return [r[0] for r in rows]


def _coverage(db, address: str) -> str:
    """'complete' | 'incomplete' | 'unknown' from the latest fill_coverage check."""
    row = db.execute("SELECT complete FROM fill_coverage WHERE address=? ORDER BY checked_at_ms DESC LIMIT 1",
                     (address,)).fetchone()
    if row is None:
        return "unknown"
    return "complete" if row[0] == 1 else "incomplete"


# Spot fills (coins '@<index>' or 'BASE/QUOTE') are excluded: SM1 reconstructs perp positions only. Spot fees
# are paid in the base token, so their startPosition chain drifts by the fee on every fill (smoke test 9 Dec 2026).
def _load(db, address: str) -> dict[tuple[str, str], tuple[list[Fill], list[Poll]]]:
    by_coin: dict[tuple[str, str], tuple[list[Fill], list[Poll]]] = defaultdict(lambda: ([], []))
    for r in db.execute("SELECT dex, coin, tid, hash, oid, time_ms, side, px, sz, start_position, dir, extra_json,"
                        " first_fetched_ms FROM raw_fills WHERE address=? AND coin NOT LIKE '@%' AND coin NOT LIKE '%/%'"
                        " ORDER BY dex, coin, time_ms, tid, hash, oid", (address,)):
        by_coin[(r[0], r[1])][0].append(Fill(*r[2:]))
    for r in db.execute("SELECT dex, coin, fetched_at_ms, exchange_time_ms, szi, entry_px FROM raw_positions"
                        " WHERE address=? ORDER BY dex, coin, fetched_at_ms", (address,)):
        by_coin[(r[0], r[1])][1].append(Poll(*r[2:]))
    return dict(sorted(by_coin.items()))


def rebuild_position_events(store, address: str | None = None, config: ReconstructConfig | None = None) -> dict:
    """Delete and rebuild ``position_events`` for one trader (or all traders) from raw tables.

    Returns stats: ``{"derivation_version", "traders": {address: {...}}, "totals": {...}}`` where each
    trader entry has ``events`` (count by type), ``fills``, ``coins``, ``polls_checked``,
    ``polls_matched``, ``mismatches``, ``baseline_polls``, ``fill_gaps``, ``fill_coverage`` and
    ``reconciliation_rate`` (matched / checked, None when nothing was checked).
    """
    cfg = config or load_config().reconstruct
    rel_tol, abs_tol = to_dec(cfg.rel_tol), to_dec(cfg.abs_tol)
    db = store.db
    traders: dict[str, dict] = {}
    totals: Counter = Counter()

    with store.tx():
        if address is None:
            db.execute("DELETE FROM position_events")
        else:
            db.execute("DELETE FROM position_events WHERE address=?", (address.lower(),))
        for addr in _addresses(db, address):
            coverage = _coverage(db, addr)
            counts: Counter = Counter()
            st = Counter()
            rows = []
            for (dex, coin), (fills, polls) in _load(db, addr).items():
                res = replay_coin(fills, polls, rel_tol=rel_tol, abs_tol=abs_tol, coverage=coverage)
                for seq, ev in enumerate(res.events):
                    rows.append(ev.row(addr, dex, coin, seq))
                    counts[ev.event_type] += 1
                st.update(fills=res.fills, polls_checked=res.polls_checked, polls_matched=res.polls_matched,
                          mismatches=res.mismatches, baseline_polls=res.baseline_polls, fill_gaps=res.fill_gaps,
                          coins=1)
            db.executemany("INSERT INTO position_events VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            checked = st["polls_checked"]
            traders[addr] = {
                "events": {t: counts[t] for t in EVENT_TYPES if counts[t]},
                **{k: st[k] for k in ("coins", "fills", "polls_checked", "polls_matched", "mismatches",
                                      "baseline_polls", "fill_gaps")},
                "fill_coverage": coverage,
                "reconciliation_rate": (st["polls_matched"] / checked) if checked else None,
            }
            totals.update(st)
            totals["events"] += len(rows)

    checked = totals["polls_checked"]
    return {"derivation_version": DERIVATION_VERSION, "traders": traders,
            "totals": {**{k: totals[k] for k in ("events", "coins", "fills", "polls_checked", "polls_matched",
                                                  "mismatches", "baseline_polls", "fill_gaps")},
                       "traders": len(traders),
                       "reconciliation_rate": (totals["polls_matched"] / checked) if checked else None}}


def position_events_digest(store, address: str | None = None) -> str:
    """sha256 over position_events rows (all columns) ordered by primary key."""
    q = "SELECT * FROM position_events"
    args: tuple = ()
    if address is not None:
        q += " WHERE address=?"
        args = (address.lower(),)
    h = hashlib.sha256()
    for row in store.db.execute(q + " ORDER BY address, dex, coin, seq", args):
        h.update(json.dumps(list(row), separators=(",", ":"), ensure_ascii=True).encode())
        h.update(b"\n")
    return h.hexdigest()


__all__ = ["position_events_digest", "rebuild_position_events"]
