"""Pure position-event derivation for one (address, dex, coin) timeline.

No database access here: ``replay_coin`` takes fills and position polls already loaded from the
raw tables and returns position events plus reconciliation counters. All size math uses
``Decimal``; sizes are stored as normalised decimal strings (see ``dec_str``).

Core rule: a position that already exists when our data begins is a ``BASELINE``, never an
``OPEN_*``. Only a fill that takes the replayed size from exactly zero to non-zero opens a position.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, localcontext
from typing import Any

DERIVATION_VERSION = "sm1.4.0"

EVENT_TYPES = ("OPEN_LONG", "INCREASE_LONG", "REDUCE_LONG", "CLOSE_LONG",
               "OPEN_SHORT", "INCREASE_SHORT", "REDUCE_SHORT", "CLOSE_SHORT",
               "REVERSE", "STATE_CORRECTION", "BASELINE")

ZERO = Decimal(0)
_PREC = 60  # generous precision; Hyperliquid sizes have at most a handful of decimals


# ---- decimal helpers ------------------------------------------------------------------------
def to_dec(value: Any) -> Decimal:
    """Parse a decimal string exactly (never via float)."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        raise TypeError("refusing float input for size math; pass decimal strings")
    return Decimal(str(value).strip())


def dec_str(d: Decimal) -> str:
    """Deterministic plain-decimal string: no exponent, no trailing zeros, '0' for any zero."""
    if d == 0:
        return "0"
    s = format(d.normalize(), "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


def sizes_match(a: Decimal, b: Decimal, rel_tol: Decimal, abs_tol: Decimal) -> bool:
    diff = abs(a - b)
    return diff <= max(abs_tol, rel_tol * max(abs(a), abs(b)))


def classify(prev: Decimal, new: Decimal) -> str | None:
    """Event type for a size change caused by a fill; None when nothing changed."""
    if prev == new:
        return None
    if prev == 0:
        return "OPEN_LONG" if new > 0 else "OPEN_SHORT"
    if prev > 0:
        if new > prev:
            return "INCREASE_LONG"
        if new > 0:
            return "REDUCE_LONG"
        return "CLOSE_LONG" if new == 0 else "REVERSE"
    # prev < 0
    if new < prev:
        return "INCREASE_SHORT"
    if new < 0:
        return "REDUCE_SHORT"
    return "CLOSE_SHORT" if new == 0 else "REVERSE"


def _side_name(d: Decimal) -> str:
    return "long" if d > 0 else "short" if d < 0 else "flat"


def detail_json(detail: dict) -> str:
    return json.dumps(detail, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


# ---- inputs / outputs -----------------------------------------------------------------------
@dataclass(frozen=True)
class Fill:
    tid: int
    hash: str | None
    oid: int | None
    time_ms: int
    side: str                 # 'B' buy | 'A' sell
    px: str
    sz: str
    start_position: str | None
    dir: str | None
    extra_json: str | None
    first_fetched_ms: int

    def is_liquidation(self) -> bool:
        if self.extra_json:
            try:
                extra = json.loads(self.extra_json)
            except ValueError:
                extra = {}
            if isinstance(extra, dict) and extra.get("liquidation"):
                return True
        return bool(self.dir) and "liquidat" in self.dir.lower()


@dataclass(frozen=True)
class Poll:
    fetched_at_ms: int
    exchange_time_ms: int | None
    szi: str
    entry_px: str | None = None

    @property
    def cutoff_ms(self) -> int:
        """Fills with time_ms <= cutoff are considered reflected in this observation."""
        return self.exchange_time_ms if self.exchange_time_ms is not None else self.fetched_at_ms


@dataclass
class Event:
    time_ms: int
    known_at_ms: int
    event_type: str
    prev: Decimal
    new: Decimal
    px: str | None
    source: str               # fill | poll | baseline
    source_ref: str
    detail: dict

    def row(self, address: str, dex: str, coin: str, seq: int) -> tuple:
        return (address, dex, coin, seq, self.time_ms, self.known_at_ms, self.event_type,
                dec_str(self.prev), dec_str(self.new), dec_str(self.new - self.prev), self.px,
                self.source, self.source_ref, detail_json(self.detail), DERIVATION_VERSION)


@dataclass
class CoinResult:
    events: list[Event] = field(default_factory=list)
    fills: int = 0
    polls_checked: int = 0
    polls_matched: int = 0
    mismatches: int = 0
    baseline_polls: int = 0   # polls that established the initial state (nothing to compare with)
    fill_gaps: int = 0


# ---- replay ---------------------------------------------------------------------------------
def replay_coin(fills: list[Fill], polls: list[Poll], *, rel_tol: Decimal, abs_tol: Decimal,
                coverage: str = "unknown") -> CoinResult:
    """Replay one coin's fills, reconciling against position polls along the way.

    ``coverage`` is the trader's fill-coverage status ('complete' | 'incomplete' | 'unknown')
    and is recorded on poll corrections.

    Timeline order: fills by (time_ms, tid, hash, oid); a poll sits after every fill with
    time_ms <= its cutoff (exchange_time_ms, else fetched_at_ms); ties between polls by
    fetched_at_ms.
    """
    with localcontext() as ctx:
        ctx.prec = _PREC
        return _replay(fills, polls, rel_tol, abs_tol, coverage)


def _replay(fills, polls, rel_tol, abs_tol, coverage) -> CoinResult:
    res = CoinResult()
    groups: dict[int, list[Fill]] = defaultdict(list)
    for f in fills:
        groups[f.time_ms].append(f)
    items: list[tuple] = []
    for t, group in groups.items():
        group.sort(key=lambda f: (f.tid, f.hash or "", f.oid if f.oid is not None else -1))
        items.append(((t, 0, 0), "fills", group))
    for p in polls:
        items.append(((p.cutoff_ms, 1, p.fetched_at_ms), "poll", p))
    items.sort(key=lambda it: it[0])

    first_fill_ms = min((f.time_ms for f in fills), default=None)
    state: Decimal | None = None   # None: nothing known yet about this position

    for _, kind, obj in items:
        if kind == "fills":
            for f in _chain_order(obj, state, rel_tol, abs_tol):
                state = _apply_fill(res, f, state, rel_tol, abs_tol)
        else:
            state = _apply_poll(res, obj, state, rel_tol, abs_tol, first_fill_ms, coverage)
    return res


def _fill_end(f: Fill) -> Decimal | None:
    if f.start_position is None:
        return None
    sz = to_dec(f.sz)
    return to_dec(f.start_position) + (sz if f.side == "B" else -sz)


def _chain_order(group: list[Fill], state: Decimal | None, rel_tol, abs_tol) -> list[Fill]:
    """Order fills that share one millisecond by chaining startPosition.

    ``tid`` is not chronological within a millisecond (live smoke test, 9 Dec 2026), but each fill's
    startPosition must equal the previous fill's end. Greedy and deterministic: at each step take the
    first fill (tid order) whose startPosition matches the current size; without a known size, start
    with the fill whose startPosition is no other fill's end. Falls back to tid order if nothing fits.
    """
    if len(group) == 1:
        return group
    remaining = list(group)
    out: list[Fill] = []
    cur = state
    if cur is None:
        ends = [_fill_end(f) for f in remaining]
        for i, f in enumerate(remaining):
            if f.start_position is None:
                continue
            sp = to_dec(f.start_position)
            if not any(j != i and e is not None and sizes_match(sp, e, rel_tol, abs_tol) for j, e in enumerate(ends)):
                cur = sp
                break
    while remaining:
        pick = None
        if cur is not None:
            for f in remaining:
                if f.start_position is not None and sizes_match(to_dec(f.start_position), cur, rel_tol, abs_tol):
                    pick = f
                    break
        if pick is None:
            pick = remaining[0]
        remaining.remove(pick)
        out.append(pick)
        cur = _fill_end(pick)
    return out


def _apply_fill(res: CoinResult, f: Fill, state: Decimal | None, rel_tol, abs_tol) -> Decimal:
    res.fills += 1
    ref = f"fill:{f.tid}"
    start = to_dec(f.start_position) if f.start_position not in (None, "") else None

    if state is None:
        # First knowledge of this position comes from a fill.
        base = start if start is not None else ZERO
        if base != 0:
            res.events.append(Event(
                f.time_ms, f.first_fetched_ms, "BASELINE", ZERO, base, None, "baseline", ref,
                {"note": "pre-existing position of unknown open time (before stored fill history)",
                 "start_position": dec_str(base), "tid": f.tid}))
        state = base
    elif start is not None:
        if not sizes_match(state, start, rel_tol, abs_tol):
            res.fill_gaps += 1
            res.events.append(Event(
                f.time_ms, f.first_fetched_ms, "STATE_CORRECTION", state, start, None, "fill", ref,
                {"cause": "fill_gap", "replayed_szi": dec_str(state), "fill_start_position": dec_str(start),
                 "tid": f.tid}))
        state = start  # within tolerance: adopt the exchange's own value

    sz = to_dec(f.sz)
    if f.side == "B":
        new = state + sz
    elif f.side == "A":
        new = state - sz
    else:
        raise ValueError(f"unknown fill side {f.side!r} (tid {f.tid})")

    etype = classify(state, new)
    if etype is not None:
        detail: dict = {"tid": f.tid, "oid": f.oid, "dir": f.dir, "side": f.side, "sz": dec_str(sz)}
        if f.hash:
            detail["hash"] = f.hash
        if etype == "REVERSE":
            detail["from_side"] = _side_name(state)
            detail["to_side"] = _side_name(new)
        if f.is_liquidation():
            detail["liquidation"] = True
        res.events.append(Event(f.time_ms, f.first_fetched_ms, etype, state, new, f.px, "fill", ref, detail))
    return new


def _apply_poll(res: CoinResult, p: Poll, state: Decimal | None, rel_tol, abs_tol,
                first_fill_ms: int | None, coverage: str) -> Decimal:
    observed = to_dec(p.szi)
    ref = f"poll:{p.fetched_at_ms}"
    if state is None:
        res.baseline_polls += 1
        if observed != 0:
            res.events.append(Event(
                p.cutoff_ms, p.fetched_at_ms, "BASELINE", ZERO, observed, None, "poll", ref,
                {"note": "position already open at first observation (unknown open time)",
                 "entry_px": p.entry_px, "fill_coverage": coverage}))
        return observed

    res.polls_checked += 1
    if sizes_match(state, observed, rel_tol, abs_tol):
        res.polls_matched += 1
        return state

    res.mismatches += 1
    if first_fill_ms is None:
        cause = "no_fills"
    elif p.cutoff_ms < first_fill_ms:
        cause = "before_fill_history"
    else:
        cause = "missing_fills"
    detail = {"cause": cause, "replayed_szi": dec_str(state), "observed_szi": dec_str(observed),
              "entry_px": p.entry_px, "fill_coverage": coverage}
    if coverage != "complete":
        detail["note"] = "fill coverage not proven complete"
    res.events.append(Event(p.cutoff_ms, p.fetched_at_ms, "STATE_CORRECTION", state, observed, None,
                            "poll", ref, detail))
    return observed
