"""Static, read-only dashboard (phase 1): one self-contained HTML file.

Sources (all read only): the StateStore (SQLite) written by the bus subscriber, plus the research
files that already exist (experiment registry, forward-league leaderboard, dataset status, Q2
diversification results, Jupiter custody snapshots). No network, no keys, no order buttons.
"""

from __future__ import annotations

import csv
import json
import re
import tomllib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .store import StateStore

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = Path(__file__).with_name("dashboard_template.html")
MAX_POINTS = 1500
SECRET_PATTERNS = [re.compile(p, re.I) for p in (r"discord(app)?\.com/api/webhooks/\S+", r"api[-_]?key=\S+",
                                                 r"[?&](token|key|secret)=[^&\s\"']+")]


def mask_secrets(text: str) -> str:
    for p in SECRET_PATTERNS:
        text = p.sub("[verborgen]", text)
    return text


def _downsample(rows: list[dict], n: int = MAX_POINTS) -> list[dict]:
    if len(rows) <= n:
        return rows
    step = len(rows) / n
    out = [rows[int(i * step)] for i in range(n)]
    if out[-1] is not rows[-1]:
        out.append(rows[-1])
    return out


# ---- sections --------------------------------------------------------------------------------
def portfolio_section(store: StateStore, run_id: str, risk_cfg: dict) -> dict[str, Any]:
    eq = store.query("SELECT ts, equity, gross, target, drawdown_ath, drawdown_peak, halted, cooldown, leverage_cap, "
                     "funding_paid, fees_paid FROM equity WHERE run_id=? ORDER BY ts", (run_id,))
    if not eq:
        return {"empty": True}
    pos = store.query("SELECT ts, asset, exposure, price FROM positions WHERE run_id=? ORDER BY ts", (run_id,))
    assets = sorted({p["asset"] for p in pos})
    by_ts: dict[str, dict[str, dict]] = {}
    for p in pos:
        by_ts.setdefault(p["ts"], {})[p["asset"]] = p
    # buy & hold benchmark from the same marks: equal weight, bought at the first bar with all prices
    first = next((t for t in sorted(by_ts) if len(by_ts[t]) == len(assets)), None)
    base = {a: by_ts[first][a]["price"] for a in assets} if first else {}
    e0 = eq[0]["equity"]
    rows = []
    for r in _downsample(eq):
        marks = by_ts.get(r["ts"], {})
        bh = None
        if base and len(marks) == len(assets) and r["ts"] >= first:
            bh = e0 * sum(marks[a]["price"] / base[a] for a in assets) / len(assets)
        rows.append({"t": r["ts"], "equity": r["equity"], "bh": bh, "dd": r["drawdown_ath"],
                     **{f"x_{a}": marks.get(a, {}).get("exposure") for a in assets}})
    last = eq[-1]
    years = max((datetime.fromisoformat(last["ts"]) - datetime.fromisoformat(eq[0]["ts"])).days / 365.25, 1e-9)
    halt, breaker = float(risk_cfg.get("halt_drawdown", 0.25)), float(risk_cfg.get("max_drawdown", 0.15))
    status = "stilgezet (harde stop)" if last["halted"] else ("afkoelperiode" if last["cooldown"] else "actief")
    return {
        "assets": assets, "rows": rows, "halt": halt, "breaker": breaker,
        "tiles": [
            {"label": "Equity", "value": last["equity"], "fmt": "usd"},
            {"label": "Rendement", "value": last["equity"] / e0 - 1, "fmt": "pct"},
            {"label": "CAGR", "value": (last["equity"] / e0) ** (1 / years) - 1 if last["equity"] > 0 else -1, "fmt": "pct"},
            {"label": "Drawdown nu (vanaf hoogste stand)", "value": last["drawdown_ath"], "fmt": "pct"},
            {"label": "Afstand tot harde stop", "value": halt - last["drawdown_ath"], "fmt": "pp"},
            {"label": "Bruto blootstelling", "value": last["gross"], "fmt": "x"},
            {"label": "Leverage-plafond (ladder)", "value": last["leverage_cap"], "fmt": "x"},
            {"label": "Status", "value": status, "fmt": "text",
             "status": "critical" if last["halted"] else ("warning" if last["cooldown"] else "good")},
        ],
        "max_drawdown": max(r["drawdown_ath"] for r in eq),
    }


def agents_section(signals: dict | None) -> dict[str, Any]:
    out: dict[str, Any] = {"signals": signals}
    div = ROOT / "research_log" / "diversification_dev.json"
    if div.exists():
        d = json.loads(div.read_text())
        fc = d["correlation"]["family_corr"]
        names = list(fc)
        out["family_corr"] = {"names": names, "values": [[fc[c][r] for c in names] for r in names],
                              "source": "development 2018–2022, sleeves per familie (Q2)"}
    loo = ROOT / "research_log" / "engine_family_loo_dev.json"
    if loo.exists():
        d = json.loads(loo.read_text())
        out["family_loo"] = [{"variant": k, "agents": v.get("agents"), "sharpe": v["sharpe"], "max_drawdown": v["max_drawdown"],
                              "calmar": v["calmar"], "cagr": v["cagr"], "exposure": v["avg_exposure"],
                              "turnover": v["turnover_per_year"]} for k, v in d.items()]
    return out


def execution_section(store: StateStore, run_id: str, provenance: dict) -> dict[str, Any]:
    eq = store.query("SELECT ts, equity, fees_paid, funding_paid, slippage_paid FROM equity WHERE run_id=? ORDER BY ts", (run_id,))
    fills = store.query("SELECT ts, asset, side, qty, price, notional, fee FROM fills WHERE run_id=? ORDER BY ts", (run_id,))
    events = store.query("SELECT ts, type, details FROM risk_events WHERE run_id=? ORDER BY ts", (run_id,))
    out: dict[str, Any] = {"provenance": provenance}
    if eq:
        years = max((datetime.fromisoformat(eq[-1]["ts"]) - datetime.fromisoformat(eq[0]["ts"])).days / 365.25, 1e-9)
        e0 = eq[0]["equity"]
        traded = sum(abs(f["notional"] or 0) for f in fills)
        avg_eq = sum(r["equity"] for r in eq) / len(eq)
        last = eq[-1]
        slip = last["slippage_paid"] or 0.0
        out["tiles"] = [
            {"label": "Fills", "value": len(fills), "fmt": "int"},
            {"label": "Turnover per jaar (op gem. equity)", "value": traded / avg_eq / years, "fmt": "x"},
            {"label": "Fees (venue)", "value": last["fees_paid"], "fmt": "usd"},
            {"label": "Slippage (model)", "value": slip, "fmt": "usd"},
            {"label": "Funding / borrow", "value": last["funding_paid"], "fmt": "usd"},
            {"label": "Kosten in % van start", "value": (last["fees_paid"] + slip + max(last["funding_paid"], 0)) / e0, "fmt": "pct"},
            {"label": "Afwijzingen", "value": sum(1 for e in events if e["type"] == "rejected"), "fmt": "int"},
        ]
        out["costs"] = [{"t": r["ts"], "fees": r["fees_paid"], "slippage": r["slippage_paid"] or 0.0,
                         "funding": r["funding_paid"]} for r in _downsample(eq)]
    out["fills"] = fills[-40:][::-1]
    out["events"] = [{"ts": e["ts"], "type": e["type"], "details": mask_secrets(e["details"])[:240]} for e in events[-40:][::-1]]
    snap = ROOT / "data" / "jupiter_perps" / "custody_snapshots.jsonl"
    if snap.exists():
        latest: dict[str, dict] = {}
        for line in snap.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                if r.get("max_position_size_usd", 0) > 0 or r.get("asset") == "USDC":
                    latest[r["asset"]] = r
        out["jupiter"] = [{"asset": a, "ts": datetime.fromtimestamp(r["ts"], timezone.utc).isoformat(timespec="minutes"),
                           "utilisation": r["utilisation"], "borrow_model": r["borrow_rate_annual_model"],
                           "max_position_usd": r["max_position_size_usd"], "impact_usd_per_bp": r.get("impact_usd_per_bp")}
                          for a, r in sorted(latest.items())]
        out["jupiter_assumption"] = 0.14
    return out


def research_section() -> dict[str, Any]:
    out: dict[str, Any] = {}
    reg = ROOT / "research_log" / "experiments.jsonl"
    if reg.exists():
        rows = [json.loads(line) for line in reg.read_text().splitlines() if line.strip()]
        cum, series = 0, []
        for r in rows:
            if not r.get("null"):
                cum += int(r.get("n_trials", 0))
            series.append({"t": r["recorded"], "trials": cum})
        out["trials"] = series
        out["experiments"] = [{"recorded": r["recorded"][:16], "run": r["run"], "kind": r["kind"], "n_trials": r["n_trials"],
                               "null": r.get("null", False), "note": mask_secrets(str(r.get("note", "")))[:160]}
                              for r in rows[-25:][::-1]]
        out["cumulative_trials"] = cum
    lb = ROOT / "forward" / "leaderboard.csv"
    if lb.exists():
        with lb.open() as fh:
            out["league"] = list(csv.DictReader(fh))
        out["league_updated"] = datetime.fromtimestamp(lb.stat().st_mtime, timezone.utc).isoformat(timespec="minutes")
    lj = ROOT / "forward" / "league.json"
    if lj.exists():
        out["league_entries"] = [{"name": e["name"], "kind": e["kind"], "engine": e.get("engine_version", 1),
                                  "registered": e["registered_at"], "note": e.get("note", "")}
                                 for e in json.loads(lj.read_text())]
    ds = ROOT / "config" / "datasets.toml"
    if ds.exists():
        d = tomllib.loads(ds.read_text())
        items = []
        for sect, vals in d.items():
            if isinstance(vals, list):
                for v in vals:
                    if isinstance(v, dict):
                        items.append({"section": sect, **{k: str(x) for k, x in v.items()}})
        out["datasets"] = items
    reports = []
    for p in sorted((ROOT / "research_log").glob("*.md")):
        first = next((ln for ln in p.read_text().splitlines() if ln.startswith("# ")), p.stem)
        reports.append({"file": f"research_log/{p.name}", "title": first.lstrip("# ").strip()})
    out["reports"] = reports
    return out


def alerts(portfolio: dict, execution: dict, research: dict) -> list[dict[str, str]]:
    out = []
    if not portfolio.get("empty"):
        t = {x["label"]: x["value"] for x in portfolio["tiles"]}
        dist = t["Afstand tot harde stop"]
        if portfolio["tiles"][-1]["value"].startswith("stilgezet"):
            out.append({"level": "critical", "title": "Harde stop actief",
                        "text": "Het systeem staat stil tot een mens `reset_halt` uitvoert (alleen via de CLI)."})
        elif dist < 0.05:
            out.append({"level": "serious", "title": "Dicht bij de harde stop",
                        "text": f"Nog {dist * 100:.1f} procentpunt tot de harde stop."})
    for j in execution.get("jupiter", []):
        if j["asset"] in ("SOL", "ETH", "BTC") and j["borrow_model"] > 1.5 * execution.get("jupiter_assumption", 0.14):
            out.append({"level": "warning", "title": f"Jupiter-borrow {j['asset']} hoog",
                        "text": f"{j['borrow_model']:.1%} per jaar, aanname in backtests 14%."})
    for row in research.get("league", []):
        try:
            if float(row["days"]) > 30 and row["kind"] != "benchmark" and float(row["return"]) < 0:
                out.append({"level": "warning", "title": f"League: {row['name']}",
                            "text": f"Na {float(row['days']):.0f} dagen onder cash ({float(row['return']):+.1%})."})
        except (KeyError, ValueError):
            pass
    return out


def latest_signals(strategies: list, histories: dict, timeframe: str = "4h") -> dict[str, Any]:
    """Signal of every agent on every asset at the latest bar all assets share (read only)."""
    from ..core.signals import SignalBook
    book = SignalBook(strategies, histories, timeframe)
    ts = min(df.index[-1] for df in histories.values())
    assets = list(histories)
    rows = {a: book.row(a, ts) for a in assets}
    order = sorted(strategies, key=lambda s: (s.category, s.label))
    return {"asof": str(ts), "assets": assets, "agents": [s.label for s in order],
            "families": [s.category for s in order],
            "values": [[float(rows[a].get(s.label, 0.0)) for a in assets] for s in order]}


def build(store_path: str | Path | None, out_path: str | Path, run_id: str | None = None,
          signals: dict | None = None) -> Path:
    """Write the dashboard. `signals` (optional): {"assets": [...], "agents": [...], "families": [...],
    "values": [[...]], "asof": ts} with the latest agent signals, computed by the caller."""
    run, portfolio, execution, provenance, risk_cfg = None, {"empty": True}, {}, {}, {}
    if store_path and Path(store_path).exists():
        store = StateStore.open_readonly(store_path)
        runs = store.runs()
        run = next((r for r in runs if r["run_id"] == run_id), runs[-1] if runs else None)
        if run:
            provenance = json.loads(run["provenance"] or "{}")
            risk_cfg = json.loads(run["config"] or "{}").get("risk", {})
            portfolio = portfolio_section(store, run["run_id"], risk_cfg)
            execution = execution_section(store, run["run_id"], provenance)
            if signals is None:
                signals = store.snapshot(run["run_id"], "signals")
        store.close()
    research = research_section()
    data = {
        "built": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "run": {k: run[k] for k in ("run_id", "mode", "started", "label")} if run else None,
        "portfolio": portfolio, "agents": agents_section(signals), "execution": execution, "research": research,
        "alerts": alerts(portfolio, execution, research),
    }
    blob = mask_secrets(json.dumps(data, default=str)).replace("</", "<\\/")
    html = TEMPLATE.read_text().replace("__DATA__", blob)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html)
    return out
