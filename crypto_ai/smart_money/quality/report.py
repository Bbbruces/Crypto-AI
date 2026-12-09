"""SM1.5 data-quality report: coverage, gaps, reconciliation and API errors, plus the SM1
acceptance checks that can be measured from the database.

Read-only over the store except for one row in ``quality_reports`` (and the position_events
rebuild, which is derived data). Gaps are reported, never filled.
"""

from __future__ import annotations

import json
import time
from collections import Counter, defaultdict
from pathlib import Path

from ..collect.common import tracked_traders
from ..config import SmartMoneyConfig
from ..reconstruct import position_events_digest, rebuild_position_events
from ..store import SmartMoneyStore

DAY_MS = 86_400_000


def _gaps(times: list[int], expected_s: float, factor: float = 2.0) -> list[tuple[int, int]]:
    """Intervals between consecutive observations longer than factor x expected."""
    lim = expected_s * 1000 * factor
    return [(a, b) for a, b in zip(times, times[1:]) if b - a > lim]


def _poll_stats(times: list[int], failures: int, poll_s: float, end_ms: int) -> dict:
    if not times:
        return {"polls_ok": 0, "polls_failed": failures, "first_ms": None, "last_ms": None, "days": 0.0,
                "expected_polls": 0, "success_rate": None, "gaps": 0, "longest_gap_h": 0.0}
    span = max(end_ms - times[0], 0)
    expected = int(span // (poll_s * 1000)) + 1
    gaps = _gaps(times + [end_ms], poll_s)
    return {"polls_ok": len(times), "polls_failed": failures, "first_ms": times[0], "last_ms": times[-1],
            "days": round(span / DAY_MS, 2), "expected_polls": expected,
            "success_rate": round(min(len(times) / expected, 1.0), 4),
            "gaps": len(gaps), "longest_gap_h": round(max((b - a for a, b in gaps), default=0) / 3.6e6, 2)}


def build_report(store: SmartMoneyStore, cfg: SmartMoneyConfig, *, now_ms: int | None = None,
                 rebuild: bool = True) -> dict:
    now = now_ms or int(time.time() * 1000)
    db = store.db
    c = cfg.collect
    tracked = tracked_traders(store, c.max_traders)

    # ---- discovery ------------------------------------------------------------------------
    cand_days = defaultdict(int)
    for day, n in db.execute("SELECT fetched_at_ms / ?, COUNT(*) FROM trader_snapshots WHERE source='leaderboard'"
                             " GROUP BY 1", (DAY_MS,)):
        cand_days[int(day)] = n
    screen = Counter()
    reasons = Counter()
    for (data,) in db.execute(
            "SELECT s.data_json FROM trader_snapshots s WHERE s.source='screen' AND s.fetched_at_ms ="
            " (SELECT MAX(fetched_at_ms) FROM trader_snapshots WHERE address=s.address AND source='screen')"):
        d = json.loads(data)
        screen["eligible" if d.get("eligible") else "rejected"] += 1
        reasons.update(d.get("reasons") or [])
    discovery = {"candidate_days": len(cand_days), "candidates_last_day": cand_days[max(cand_days)] if cand_days else 0,
                 "min_candidates_per_day": min(cand_days.values()) if cand_days else 0,
                 "screened": sum(screen.values()), "eligible": screen["eligible"],
                 "reject_reasons": dict(reasons), "tracked": len(tracked)}

    # ---- reconstruction -------------------------------------------------------------------
    recon = rebuild_position_events(store, None, cfg.reconstruct) if rebuild else {"traders": {}}
    digest = position_events_digest(store)

    # ---- per trader -----------------------------------------------------------------------
    traders = {}
    for a in tracked:
        times = [r[0] for r in db.execute("SELECT DISTINCT fetched_at_ms FROM account_snapshots WHERE address=?"
                                          " ORDER BY 1", (a,))]
        failed = db.execute("SELECT COUNT(*) FROM raw_responses WHERE user=? AND endpoint='info:clearinghouseState'"
                            " AND (http_status IS NULL OR http_status != 200)", (a,)).fetchone()[0]
        cov = db.execute("SELECT oldest_fill_ms, newest_fill_ms, n_fills, account_start_ms, complete, reason"
                         " FROM fill_coverage WHERE address=? ORDER BY checked_at_ms DESC LIMIT 1", (a,)).fetchone()
        r = recon["traders"].get(a, {})
        traders[a] = {
            "polls": _poll_stats(times, failed, c.position_poll_s, now),
            "fills": dict(zip(["oldest_ms", "newest_ms", "n", "account_start_ms", "complete", "reason"], cov))
            if cov else None,
            "events": r.get("events_by_type") or r.get("events") or {},
            "polls_checked": r.get("polls_checked"), "polls_matched": r.get("polls_matched"),
            "reconciliation_rate": r.get("reconciliation_rate"),
        }

    # ---- markets --------------------------------------------------------------------------
    snap_times = [r[0] for r in db.execute("SELECT DISTINCT fetched_at_ms FROM market_snapshots ORDER BY 1")]
    coins = list(c.market_coins) or [r[0] for r in db.execute(
        "SELECT DISTINCT coin FROM market_snapshots WHERE dex='' ORDER BY 1")]
    candle_gaps, funding_gaps = {}, {}
    step = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}.get(c.candle_interval, 3600)
    for coin in coins:
        ts = [r[0] for r in db.execute("SELECT open_ms FROM candles WHERE coin=? AND interval=? ORDER BY 1",
                                       (coin, c.candle_interval))]
        g = _gaps(ts, step, factor=1.0)
        if g or not ts:
            candle_gaps[coin] = {"candles": len(ts), "gaps": len(g)}
        fs = [r[0] for r in db.execute("SELECT time_ms FROM funding_history WHERE coin=? ORDER BY 1", (coin,))]
        g = _gaps(fs, 3600, factor=1.5)
        if g or not fs:
            funding_gaps[coin] = {"points": len(fs), "gaps": len(g)}
    markets = {"snapshot": _poll_stats(snap_times, 0, c.market_snapshot_s, now), "coins": len(coins),
               "coins_with_candle_gaps": len(candle_gaps), "coins_with_funding_gaps": len(funding_gaps),
               "candle_gaps": candle_gaps, "funding_gaps": funding_gaps}

    # ---- API --------------------------------------------------------------------------------
    api = {ep: {"requests": n, "failed": f} for ep, n, f in db.execute(
        "SELECT endpoint, COUNT(*), SUM(CASE WHEN http_status=200 THEN 0 ELSE 1 END) FROM raw_responses"
        " GROUP BY endpoint ORDER BY endpoint")}
    archive = store.verify_archive()

    # ---- acceptance checks (SM1 plan section 7) ----------------------------------------------
    rates = [t["polls"]["success_rate"] for t in traders.values() if t["polls"]["success_rate"] is not None]
    recs = [t["reconciliation_rate"] for t in traders.values() if t["reconciliation_rate"] is not None]
    days = min((t["polls"]["days"] for t in traders.values()), default=0.0)
    checks = {
        "AC1_candidates_per_day>=300": discovery["min_candidates_per_day"] >= 300,
        "AC1_eligible>=100": discovery["eligible"] >= 100,
        "AC2_days>=14": days >= 14,
        "AC2_poll_success>=99%_all_traders": bool(rates) and min(rates) >= 0.99,
        "AC4_reconciled>=95%_of_traders": bool(recs) and sum(r >= 0.999 for r in recs) / len(recs) >= 0.95,
        "AC5_coverage_flag_all_traders": bool(traders) and all(t["fills"] is not None for t in traders.values()),
        "AC6_market_snapshot_success>=99%": (markets["snapshot"]["success_rate"] or 0) >= 0.99,
        "archive_intact": not archive["corrupt"],
    }
    return {"created_ms": now, "config_digest": cfg.digest(), "position_events_digest": digest,
            "discovery": discovery, "traders": traders, "markets": markets, "api": api,
            "archive": {"blobs": archive["blobs"], "corrupt": len(archive["corrupt"])},
            "acceptance": checks, "acceptance_passed": all(checks.values())}


def _fmt_ms(ms) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime(ms / 1000)) if ms else "-"


def render_markdown(rep: dict) -> str:
    d, m = rep["discovery"], rep["markets"]
    out = [f"# SM1 data-quality report, {_fmt_ms(rep['created_ms'])} UTC", "",
           f"Config `{rep['config_digest']}`, position_events digest `{rep['position_events_digest'][:16]}`.", "",
           "## Acceptance checks", "", "| Check | Result |", "|---|---|"]
    out += [f"| {k} | {'pass' if v else 'FAIL'} |" for k, v in rep["acceptance"].items()]
    out += ["", "## Discovery", "",
            f"Candidate days {d['candidate_days']}, candidates on the last day {d['candidates_last_day']}, "
            f"screened {d['screened']}, eligible {d['eligible']}, tracked {d['tracked']}.",
            f"Reject reasons: {json.dumps(d['reject_reasons'])}.", "",
            "## Traders", "",
            "| Trader | Days | Poll success | Gaps | Longest gap h | Fills | Complete | Reason | Reconciled |",
            "|---|---|---|---|---|---|---|---|---|"]
    for a, t in rep["traders"].items():
        p, f = t["polls"], t["fills"] or {}
        rr = t["reconciliation_rate"]
        out.append(f"| `{a[:10]}…` | {p['days']} | {p['success_rate'] if p['success_rate'] is not None else '-'} | "
                   f"{p['gaps']} | {p['longest_gap_h']} | {f.get('n', '-')} | {f.get('complete', '-')} | "
                   f"{f.get('reason', '-')} | {rr if rr is not None else '-'} |")
    s = m["snapshot"]
    out += ["", "## Markets", "",
            f"{m['coins']} coins; snapshots {s['polls_ok']} over {s['days']} days, success {s['success_rate']}, "
            f"gaps {s['gaps']}. Coins with candle gaps: {m['coins_with_candle_gaps']}; "
            f"with funding gaps: {m['coins_with_funding_gaps']}.", "",
            "## API", "", "| Endpoint | Requests | Failed |", "|---|---|---|"]
    out += [f"| {ep} | {v['requests']} | {v['failed']} |" for ep, v in rep["api"].items()]
    out += ["", f"Archive: {rep['archive']['blobs']} blobs, {rep['archive']['corrupt']} corrupt.", ""]
    return "\n".join(out)


def write_report(store: SmartMoneyStore, cfg: SmartMoneyConfig, out_dir: str | Path) -> tuple[Path, Path, dict]:
    rep = build_report(store, cfg)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(rep["created_ms"] / 1000))
    js, md = out / f"sm1_quality_{stamp}.json", out / f"sm1_quality_{stamp}.md"
    js.write_text(json.dumps(rep, indent=2, default=str), encoding="utf-8")
    md.write_text(render_markdown(rep), encoding="utf-8")
    with store.tx() as db:
        db.execute("INSERT OR REPLACE INTO quality_reports VALUES (?,?,?,?)",
                   (f"sm1-{stamp}", rep["created_ms"], "sm1", json.dumps(rep, default=str)))
    return md, js, rep
