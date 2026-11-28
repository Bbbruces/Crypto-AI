"""Dashboard phase 1: StateStore written from the bus, read-only builder, no secrets."""

import json
import sqlite3

import pytest

from crypto_ai.config import load_config
from crypto_ai.core.venue import SimSpotVenue
from crypto_ai.data import synthetic_ohlcv
from crypto_ai.monitoring.dashboard import build, latest_signals, mask_secrets
from crypto_ai.monitoring.store import StateStore
from crypto_ai.orchestrator import Orchestrator
from crypto_ai.strategies import build_strategy


def _run(tmp_path):
    cfg = load_config()
    cfg.risk.rebalance_threshold = 0.02
    strategies = [build_strategy(n) for n in ("momentum", "breakout", "mean_reversion")]
    o = Orchestrator(cfg, venue=SimSpotVenue(10_000, 10, 5), strategies=strategies)
    hist = {"A": synthetic_ohlcv(500, seed=1), "B": synthetic_ohlcv(500, seed=2)}
    o.asset = "A"
    store = StateStore(tmp_path / "state.sqlite")
    store.attach(o, "t1", "backtest", "test")
    states = o.run(hist, start=0)
    store.close()
    return o, states, hist, strategies


def test_store_mirrors_the_engine(tmp_path):
    o, states, _, _ = _run(tmp_path)
    s = StateStore.open_readonly(tmp_path / "state.sqlite")
    eq = s.query("SELECT equity FROM equity WHERE run_id='t1' ORDER BY ts")
    assert len(eq) == len(states)
    assert eq[-1]["equity"] == pytest.approx(states[-1]["equity"])
    fills = s.query("SELECT COUNT(*) AS n FROM fills")[0]["n"]
    assert fills == o.venue.trades and fills > 0
    pos = s.query("SELECT DISTINCT asset FROM positions")
    assert {p["asset"] for p in pos} == {"A", "B"}
    with pytest.raises(sqlite3.OperationalError):        # read only
        s.db.execute("INSERT INTO runs VALUES ('x','x','x','x','[]','{}','{}')")


def test_dashboard_builds_with_all_pages_and_no_secrets(tmp_path):
    _, _, hist, strategies = _run(tmp_path)
    sig = latest_signals(strategies, hist)
    assert sig["assets"] == ["A", "B"] and len(sig["values"]) == 3
    out = build(tmp_path / "state.sqlite", tmp_path / "dash.html", signals=sig)
    html = out.read_text()
    for page in ("p-portfolio", "p-agents", "p-execution", "p-research"):
        assert page in html
    blob = html.split('id="data">', 1)[1].split("</script>", 1)[0]
    data = json.loads(blob.replace("<\\/", "</"))
    assert data["run"]["run_id"] == "t1" and data["portfolio"]["rows"]
    assert data["agents"]["signals"]["agents"]
    assert "__DATA__" not in html and "discord.com/api/webhooks" not in html
    assert "<script src" not in html                      # self-contained, no external code


def test_build_without_store_still_works(tmp_path):
    html = build(None, tmp_path / "d.html").read_text()
    data = json.loads(html.split('id="data">', 1)[1].split("</script>", 1)[0].replace("<\\/", "</"))
    assert data["run"] is None and data["portfolio"] == {"empty": True}
    assert data["research"]["reports"]                     # research pages work without a run


def test_mask_secrets():
    s = "hook https://discord.com/api/webhooks/123/abc and https://x.io/rpc?api-key=SECRET&x=1"
    m = mask_secrets(s)
    assert "abc" not in m and "SECRET" not in m and "[verborgen]" in m


def test_live_mode_flushes_every_bar_and_keeps_latest_signals(tmp_path):
    cfg = load_config()
    strategies = [build_strategy(n) for n in ("momentum", "mean_reversion")]
    o = Orchestrator(cfg, venue=SimSpotVenue(10_000, 10, 5), strategies=strategies)
    o.asset = "A"
    store = StateStore(tmp_path / "live.sqlite")
    store.attach(o, "live1", "paper", flush_every_bar=True)
    o.run({"A": synthetic_ohlcv(120, seed=3)}, start=0)
    ro = StateStore.open_readonly(tmp_path / "live.sqlite")     # visible without close(): flushed per bar
    assert ro.query("SELECT COUNT(*) AS n FROM equity")[0]["n"] > 0
    snap = ro.snapshot("live1", "signals")
    assert snap["assets"] == ["A"] and set(snap["families"]) == {s.category for s in strategies}
    store.close()


def test_record_from_skips_warmup(tmp_path):
    cfg = load_config()
    o = Orchestrator(cfg, venue=SimSpotVenue(10_000, 10, 5), strategies=[build_strategy("momentum")])
    o.asset = "A"
    df = synthetic_ohlcv(200, seed=4)
    store = StateStore(tmp_path / "s.sqlite")
    store.attach(o, "r", "backtest", record_from=df.index[150])
    o.run({"A": df}, start=0)
    store.close()
    ro = StateStore.open_readonly(tmp_path / "s.sqlite")
    rows = ro.query("SELECT MIN(ts) AS a, COUNT(*) AS n FROM equity")[0]
    assert rows["n"] == 50 and rows["a"] == str(df.index[150])
