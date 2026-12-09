"""Read-only Hyperliquid info client with a weight-based rate limiter and raw archiving.

Rate limits (official docs, "Rate limits and user limits", checked 9 Dec 2026):
* REST requests share 1200 weight per minute per IP.
* ``l2Book, allMids, clearinghouseState, orderStatus, spotClearinghouseState, exchangeStatus``
  have weight 2, ``userRole`` 60, all other documented info requests 20.
* Fill/funding/ledger style endpoints add 1 weight per 20 items returned; ``candleSnapshot``
  adds 1 per 60 items.
The SM1.0 probe hit HTTP 429 after ~60 calls when paging 2000-fill pages, which matches that model
(20 + 100 per full page). The limiter therefore charges the base weight before a call and the
item weight after it, so a backfill slows down instead of tripping 429s.

Every response (including errors) goes to the archive before it is parsed, so derived data can
always be rebuilt from exactly what the exchange returned.
"""

from __future__ import annotations

import json
import logging
import math
import time
import urllib.error
import urllib.request
from collections import deque
from typing import Any, Callable, Protocol

log = logging.getLogger(__name__)

USER_AGENT = "crypto-ai-smart-money/0.1"

LIGHT_REQUESTS = {"l2Book", "allMids", "clearinghouseState", "orderStatus",
                  "spotClearinghouseState", "exchangeStatus"}
PER_20_ITEMS = {"recentTrades", "historicalOrders", "userFills", "userFillsByTime", "fundingHistory",
                "userFunding", "userNonFundingLedgerUpdates", "userTwapSliceFills"}
PER_60_ITEMS = {"candleSnapshot"}


def request_weight(req_type: str) -> int:
    if req_type in LIGHT_REQUESTS:
        return 2
    if req_type == "userRole":
        return 60
    return 20


def item_weight(req_type: str, n_items: int) -> int:
    if req_type in PER_20_ITEMS:
        return n_items // 20
    if req_type in PER_60_ITEMS:
        return n_items // 60
    return 0


class WeightLimiter:
    """Sliding 60-second window of spent weight. Clock and sleep are injectable for tests."""

    def __init__(self, budget_per_min: int, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep, window_s: float = 60.0):
        if budget_per_min <= 0:
            raise ValueError("budget_per_min must be positive")
        self.budget = budget_per_min
        self.window = window_s
        self.clock = clock
        self.sleep = sleep
        self._spent: deque[tuple[float, int]] = deque()
        self.total_slept = 0.0

    def _expire(self, now: float) -> None:
        while self._spent and self._spent[0][0] <= now - self.window:
            self._spent.popleft()

    def used(self) -> int:
        self._expire(self.clock())
        return sum(w for _, w in self._spent)

    def acquire(self, weight: int) -> None:
        weight = min(weight, self.budget)  # a single huge charge must not block forever
        while True:
            now = self.clock()
            self._expire(now)
            if sum(w for _, w in self._spent) + weight <= self.budget:
                self._spent.append((now, weight))
                return
            wait = self._spent[0][0] + self.window - now + 0.01
            self.total_slept += wait
            self.sleep(max(wait, 0.01))

    def charge(self, weight: int) -> None:
        """Record weight that is only known after the response (item weight). Never blocks."""
        if weight > 0:
            self._spent.append((self.clock(), weight))

    def saturate(self) -> None:
        """After an HTTP 429: treat the current window as full."""
        deficit = self.budget - self.used()
        if deficit > 0:
            self._spent.append((self.clock(), deficit))


class Archive(Protocol):
    def record(self, *, endpoint: str, request: Any, status: int | None, body: bytes | None,
               fetched_at_ms: int, error: str | None = None) -> int: ...


Transport = Callable[[str, bytes | None, float], tuple[int, bytes]]


def urllib_transport(url: str, data: bytes | None, timeout: float) -> tuple[int, bytes]:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


class ApiError(RuntimeError):
    def __init__(self, message: str, status: int | None = None, response_id: int | None = None):
        super().__init__(message)
        self.status = status
        self.response_id = response_id


class InfoClient:
    """POST /info requests (and the leaderboard GET), rate limited, every response archived."""

    def __init__(self, info_url: str, archive: Archive | None = None, *, limiter: WeightLimiter | None = None,
                 transport: Transport = urllib_transport, timeout_s: float = 60.0, max_retries: int = 5,
                 backoff_s: float = 2.0, sleep: Callable[[float], None] = time.sleep,
                 now_ms: Callable[[], int] = lambda: int(time.time() * 1000)):
        self.info_url = info_url
        self.archive = archive
        self.limiter = limiter or WeightLimiter(900)
        self.transport = transport
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.backoff_s = backoff_s
        self.sleep = sleep
        self.now_ms = now_ms
        self.stats = {"requests": 0, "http_429": 0, "errors": 0, "weight": 0}

    @classmethod
    def from_config(cls, api_cfg, archive: Archive | None = None, **kw) -> "InfoClient":
        return cls(api_cfg.info_url, archive, limiter=WeightLimiter(api_cfg.weight_budget_per_min),
                   timeout_s=api_cfg.timeout_s, max_retries=api_cfg.max_retries, backoff_s=api_cfg.backoff_s, **kw)

    # ---------------------------------------------------------------------------------------
    def info(self, body: dict) -> tuple[Any, int | None]:
        """POST ``body`` to /info. Returns (parsed JSON, archive response id)."""
        req_type = body.get("type", "")
        return self._request(self.info_url, body, endpoint=f"info:{req_type}",
                             base_weight=request_weight(req_type), req_type=req_type)

    def get(self, url: str, endpoint: str) -> tuple[Any, int | None]:
        """GET a non-info URL (leaderboard). Not part of the info weight budget."""
        return self._request(url, None, endpoint=endpoint, base_weight=0, req_type="")

    def _request(self, url: str, body: dict | None, *, endpoint: str, base_weight: int,
                 req_type: str) -> tuple[Any, int | None]:
        data = json.dumps(body, separators=(",", ":"), sort_keys=True).encode() if body is not None else None
        last_err = ""
        for attempt in range(self.max_retries + 1):
            if base_weight:
                self.limiter.acquire(base_weight)
                self.stats["weight"] += base_weight
            fetched = self.now_ms()
            self.stats["requests"] += 1
            try:
                status, raw = self.transport(url, data, self.timeout_s)
                err = None
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                status, raw, err = None, None, repr(exc)[:500]
            rid = self._archive(endpoint, body if body is not None else {"url": url}, status, raw, fetched, err)
            if status == 200 and raw is not None:
                try:
                    parsed = json.loads(raw)
                except json.JSONDecodeError as exc:
                    self.stats["errors"] += 1
                    raise ApiError(f"invalid JSON from {endpoint}: {exc}", status, rid) from exc
                if isinstance(parsed, list):
                    extra = item_weight(req_type, len(parsed))
                    self.limiter.charge(extra)
                    self.stats["weight"] += extra
                return parsed, rid
            retryable = status is None or status == 429 or status >= 500
            if status == 429:
                self.stats["http_429"] += 1
                self.limiter.saturate()
            self.stats["errors"] += 1
            last_err = err or f"HTTP {status}: {(raw or b'')[:200]!r}"
            if not retryable or attempt == self.max_retries:
                raise ApiError(f"{endpoint} failed: {last_err}", status, rid)
            wait = self.backoff_s * (2 ** attempt)
            log.info("%s: %s, retry %d in %.0fs", endpoint, last_err, attempt + 1, wait)
            self.sleep(wait)
        raise ApiError(f"{endpoint} failed: {last_err}")  # pragma: no cover

    def _archive(self, endpoint, request, status, raw, fetched, err) -> int | None:
        if self.archive is None:
            return None
        return self.archive.record(endpoint=endpoint, request=request, status=status, body=raw,
                                   fetched_at_ms=fetched, error=err)


# ---------------------------------------------------------------------------------------------
def paginate_by_time(client: InfoClient, body: dict, *, page_size: int, time_key: str = "time",
                     key: Callable[[dict], Any], start_ms: int, end_ms: int | None = None,
                     max_pages: int = 10_000) -> dict:
    """Page an oldest-first, inclusive time-range endpoint from ``start_ms`` forward.

    The next page starts at the last item's time (inclusive), so boundary items repeat and are
    removed by ``key``. Stops on a short page, on a page without new items, or at ``end_ms``.
    Returns ``{"items", "pages", "response_ids", "stopped", "oldest_ms", "newest_ms"}``.
    ``stopped == "stalled"`` means more than one page of items share one timestamp: data may be
    missing and the caller must flag it rather than treat the range as complete.
    """
    seen: dict[Any, dict] = {}
    rids: list[int] = []
    start = start_ms
    stopped = "max_pages"
    pages = 0
    for _ in range(max_pages):
        req = dict(body, startTime=start)
        if end_ms is not None:
            req["endTime"] = end_ms
        page, rid = client.info(req)
        pages += 1
        if rid is not None:
            rids.append(rid)
        if not isinstance(page, list):
            raise ApiError(f"expected a list from {body.get('type')}, got {type(page).__name__}", 200, rid)
        new = 0
        for item in page:
            k = key(item)
            if k not in seen:
                seen[k] = item
                new += 1
        if len(page) < page_size:
            stopped = "complete"
            break
        last = page[-1][time_key]
        if new == 0 or last <= start:  # nothing new, or a full page inside one millisecond
            stopped = "stalled"
            break
        if end_ms is not None and last >= end_ms:
            stopped = "complete"
            break
        start = last
    items = sorted(seen.values(), key=lambda x: (x[time_key], str(key(x))))
    return {"items": items, "pages": pages, "response_ids": rids, "stopped": stopped,
            "oldest_ms": items[0][time_key] if items else None,
            "newest_ms": items[-1][time_key] if items else None}


def fill_key(f: dict) -> tuple:
    return (f.get("tid"), f.get("hash"), f.get("oid"))


def ledger_key(x: dict) -> tuple:
    return (x.get("hash"), x.get("time"), json.dumps(x.get("delta"), sort_keys=True))


def funding_key(x: dict) -> tuple:
    d = x.get("delta") or {}
    return (x.get("hash"), x.get("time"), d.get("coin"))


def funding_history_key(x: dict) -> tuple:
    return (x.get("coin"), x.get("time"))
