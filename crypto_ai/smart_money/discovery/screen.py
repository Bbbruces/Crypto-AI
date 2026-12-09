"""SM1.2 data-availability screen per candidate (portfolio + one cheap fill probe).

Eligibility here means only "SM1 can collect useful data for this account":
* portfolio reachable and has an allTime history,
* history_days >= discovery.min_history_days,
* not high frequency (fills/day <= discovery.max_fills_per_day).
Performance ranking belongs to SM2 and is deliberately not done here.

Window pnl (90/180 days) is the difference of the cumulative pnlHistory between its last point and
the newest point at or before ``now - N days``. If the history starts after that cutoff the value
is null: it is never extrapolated. The base point's timestamp is stored, because allTime histories
are sparse (~60-110 points) and the effective window can be somewhat longer than N days.

Fill-rate probe: one ``userFillsByTime`` page from ``now - fill_probe_hours``. A page costs 20
weight plus 1 per 20 fills (max 120 for a full 2000-fill page). If the page is full the rate is a
lower bound, which is enough to flag a market maker, so no further pages are requested.
"""

from __future__ import annotations

import json
import logging

from ..collect.common import DAY_MS, HOUR_MS, to_float
from ..config import SmartMoneyConfig
from ..hyperliquid.client import ApiError, InfoClient
from ..store import SmartMoneyStore

log = logging.getLogger(__name__)

PNL_WINDOWS_DAYS = (90, 180)


def window_pnl(history: list, now_ms: int, days: int) -> tuple[float | None, int | None]:
    """(pnl over the last ``days``, base timestamp) from a cumulative [[ms, "pnl"], ...] series."""
    pts = [(int(t), to_float(v)) for t, v in history or [] if to_float(v) is not None]
    if not pts:
        return None, None
    cutoff = now_ms - days * DAY_MS
    base = None
    for t, v in pts:
        if t <= cutoff:
            base = (t, v)
        else:
            break
    if base is None:  # history does not reach back far enough: null, never extrapolated
        return None, None
    return pts[-1][1] - base[1], base[0]


def portfolio_metrics(portfolio: list, now_ms: int) -> dict:
    periods = {p[0]: p[1] for p in portfolio if isinstance(p, (list, tuple)) and len(p) == 2}
    all_time = periods.get("allTime") or {}
    avh = all_time.get("accountValueHistory") or []
    pnlh = all_time.get("pnlHistory") or []
    first = avh[0][0] if avh else (pnlh[0][0] if pnlh else None)
    m: dict = {"periods": sorted(periods), "account_start_ms": first,
               "history_days": None if first is None else round((now_ms - first) / DAY_MS, 3),
               "account_value": to_float(avh[-1][1]) if avh else None,
               "n_history_points": len(avh)}
    for src, prefix in (("allTime", ""), ("perpAllTime", "perp_")):
        hist = (periods.get(src) or {}).get("pnlHistory") or []
        for days in PNL_WINDOWS_DAYS:
            val, base = window_pnl(hist, now_ms, days)
            m[f"{prefix}pnl_{days}d"] = val
            m[f"{prefix}pnl_{days}d_base_ms"] = base
        m[f"{prefix}pnl_all_time"] = to_float(hist[-1][1]) if hist else None
    for period in ("day", "week", "month", "allTime", "perpMonth", "perpAllTime"):
        m[f"vlm_{period}"] = to_float((periods.get(period) or {}).get("vlm"))
    return m


def screen_trader(client: InfoClient, store: SmartMoneyStore, cfg: SmartMoneyConfig, address: str,
                  leaderboard_rank: int | None = None) -> dict:
    """Screen one address and write a ``screen`` trader_snapshots row. Returns the data written."""
    d = cfg.discovery
    address = address.lower()
    now = client.now_ms()
    data: dict = {"leaderboard_rank": leaderboard_rank,
                  "params": {"min_history_days": d.min_history_days, "max_fills_per_day": d.max_fills_per_day,
                             "fill_probe_hours": d.fill_probe_hours,
                             "min_perp_vlm_month": d.min_perp_vlm_month}}
    reasons: list[str] = []
    rid = None
    try:
        portfolio, rid = client.info({"type": "portfolio", "user": address})
        if not isinstance(portfolio, list):
            raise ValueError(f"portfolio: expected a list, got {type(portfolio).__name__}")
        data.update(portfolio_metrics(portfolio, now))
    except (ApiError, ValueError, TypeError, KeyError, IndexError) as exc:
        reasons.append("portfolio_unreachable")
        data["portfolio_error"] = str(exc)[:300]
        rid = getattr(exc, "response_id", rid)
    if not reasons:
        if data.get("account_start_ms") is None:
            reasons.append("no_history")
        elif data["history_days"] < d.min_history_days:
            reasons.append("history_too_short")
        # vault / treasury accounts top the pnl leaderboard without trading perps (smoke test 9 Dec 2026)
        if not (data.get("vlm_perpAllTime") or 0) > 0:
            reasons.append("no_perp_activity")
        elif not (data.get("vlm_perpMonth") or 0) > d.min_perp_vlm_month:
            reasons.append("inactive_last_month")
    data["high_frequency"] = None
    if not reasons:  # the probe costs weight: only spend it on otherwise eligible accounts
        page_size = cfg.api.page_size["userFillsByTime"]
        try:
            page, prid = client.info({"type": "userFillsByTime", "user": address,
                                      "startTime": now - d.fill_probe_hours * HOUR_MS, "aggregateByTime": False})
            if not isinstance(page, list):
                raise ValueError("userFillsByTime: expected a list")
            n = len(page)
            per_day = n * 24.0 / d.fill_probe_hours
            data.update({"probe_response_id": prid, "probe_fills": n, "fills_per_day": per_day,
                         "fills_per_day_is_lower_bound": n >= page_size,
                         "high_frequency": per_day > d.max_fills_per_day})
            if data["high_frequency"]:
                reasons.append("high_frequency")
        except (ApiError, ValueError) as exc:
            reasons.append("fill_probe_failed")
            data["probe_error"] = str(exc)[:300]
    data["eligible"] = not reasons
    data["reasons"] = reasons
    with store.tx() as db:
        db.execute("INSERT OR IGNORE INTO trader_snapshots VALUES (?,?,?,?,?)",
                   (address, now, "screen", json.dumps(data, sort_keys=True), rid))
    return data


def screen_all(client: InfoClient, store: SmartMoneyStore, cfg: SmartMoneyConfig,
               candidates: list[tuple[str, int | None]]) -> dict:
    """Screen a list of (address, rank). Per-trader failures are recorded in their snapshot."""
    counts: dict[str, int] = {"screened": 0, "eligible": 0}
    for addr, rank in candidates:
        res = screen_trader(client, store, cfg, addr, rank)
        counts["screened"] += 1
        counts["eligible"] += int(res["eligible"])
        for r in res["reasons"]:
            counts[r] = counts.get(r, 0) + 1
    log.info("screen: %s", counts)
    return counts
