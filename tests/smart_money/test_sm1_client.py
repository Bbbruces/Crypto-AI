"""SM1.1: rate limiter, client retry/archiving, time pagination, store archive integrity."""

import json

import pytest

from crypto_ai.smart_money.config import load_config
from crypto_ai.smart_money.hyperliquid.client import (ApiError, InfoClient, WeightLimiter, fill_key, item_weight,
                                                     paginate_by_time, request_weight)
from crypto_ai.smart_money.store import SmartMoneyStore


class FakeClock:
    def __init__(self):
        self.t = 1000.0
        self.slept = []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


def make_fill(tid, t, coin="BTC", side="B", sz="1", start="0"):
    return {"tid": tid, "hash": f"0x{tid:x}", "oid": tid * 10, "time": t, "coin": coin, "side": side,
            "px": "100", "sz": sz, "startPosition": start, "dir": "Open Long", "closedPnl": "0",
            "fee": "0.01", "feeToken": "USDC", "crossed": True, "twapId": None}


class FakeExchange:
    """Serves userFillsByTime like Hyperliquid: oldest-first from startTime (inclusive), capped pages."""

    def __init__(self, fills, page=3, fail_first=0, status=429):
        self.fills = sorted(fills, key=lambda f: f["time"])
        self.page = page
        self.calls = []
        self.fail_first = fail_first
        self.status = status

    def __call__(self, url, data, timeout):
        body = json.loads(data) if data else {}
        self.calls.append(body)
        if self.fail_first > 0:
            self.fail_first -= 1
            return self.status, b"rate limited"
        if body.get("type") == "userFillsByTime":
            out = [f for f in self.fills if f["time"] >= body["startTime"]
                   and ("endTime" not in body or f["time"] <= body["endTime"])][: self.page]
            return 200, json.dumps(out).encode()
        return 200, json.dumps({"ok": True}).encode()


def test_weights_follow_docs():
    assert request_weight("clearinghouseState") == 2
    assert request_weight("userRole") == 60
    assert request_weight("userFillsByTime") == 20
    assert request_weight("portfolio") == 20
    assert item_weight("userFillsByTime", 2000) == 100
    assert item_weight("candleSnapshot", 5000) == 83
    assert item_weight("metaAndAssetCtxs", 2) == 0


def test_limiter_blocks_until_window_frees():
    clk = FakeClock()
    lim = WeightLimiter(100, clock=clk, sleep=clk.sleep)
    for _ in range(5):
        lim.acquire(20)
    assert clk.slept == []
    lim.acquire(20)  # budget full -> waits until the first charge leaves the 60 s window
    assert clk.slept and 59.9 < clk.slept[0] <= 60.1
    assert lim.used() <= 100


def test_limiter_charge_and_saturate():
    clk = FakeClock()
    lim = WeightLimiter(100, clock=clk, sleep=clk.sleep)
    lim.acquire(20)
    lim.charge(70)
    assert lim.used() == 90
    lim.saturate()
    assert lim.used() == 100
    lim.acquire(2)
    assert clk.slept  # had to wait


def test_client_retries_429_and_archives_every_attempt(tmp_path):
    store = SmartMoneyStore(tmp_path / "a.sqlite")
    clk = FakeClock()
    ex = FakeExchange([], fail_first=2)
    c = InfoClient("https://x/info", store, limiter=WeightLimiter(1200, clock=clk, sleep=clk.sleep),
                   transport=ex, sleep=clk.sleep, backoff_s=1.0)
    data, rid = c.info({"type": "metaAndAssetCtxs"})
    assert data == {"ok": True}
    assert c.stats["http_429"] == 2
    rows = store.responses()
    assert [r[4] for r in rows] == [429, 429, 200]  # failures are archived too
    assert json.loads(store.body(rid)) == {"ok": True}


def test_client_raises_on_non_retryable(tmp_path):
    store = SmartMoneyStore(tmp_path / "a.sqlite")
    ex = FakeExchange([], fail_first=1, status=422)
    c = InfoClient("https://x/info", store, transport=ex, sleep=lambda s: None)
    with pytest.raises(ApiError) as e:
        c.info({"type": "portfolio", "user": "0xAB"})
    assert e.value.status == 422
    assert store.responses(user="0xab")  # stored lower-case, still archived


def test_pagination_dedupes_boundary_and_completes():
    fills = [make_fill(i, 1000 + i * 10) for i in range(10)]
    ex = FakeExchange(fills, page=3)
    c = InfoClient("https://x/info", None, transport=ex, sleep=lambda s: None)
    res = paginate_by_time(c, {"type": "userFillsByTime", "user": "0x1"}, page_size=3, key=fill_key, start_ms=0)
    assert [f["tid"] for f in res["items"]] == list(range(10))
    assert res["stopped"] == "complete"
    assert res["oldest_ms"] == 1000 and res["newest_ms"] == 1090
    # next page starts at the previous page's last time (inclusive)
    assert [b["startTime"] for b in ex.calls[:3]] == [0, 1020, 1040]


def test_pagination_flags_stall_when_one_ms_exceeds_a_page():
    fills = [make_fill(i, 5000) for i in range(5)] + [make_fill(99, 6000)]
    ex = FakeExchange(fills, page=3)
    c = InfoClient("https://x/info", None, transport=ex, sleep=lambda s: None)
    res = paginate_by_time(c, {"type": "userFillsByTime", "user": "0x1"}, page_size=3, key=fill_key, start_ms=0)
    assert res["stopped"] == "stalled"  # caller must not treat this range as complete


def test_archive_dedupes_identical_bodies_and_verifies(tmp_path):
    store = SmartMoneyStore(tmp_path / "a.sqlite")
    r1 = store.record(endpoint="leaderboard", request={"url": "u"}, status=200, body=b"[1,2]", fetched_at_ms=1)
    r2 = store.record(endpoint="leaderboard", request={"url": "u"}, status=200, body=b"[1,2]", fetched_at_ms=2)
    assert r1 != r2
    assert store.db.execute("SELECT COUNT(*) FROM blobs").fetchone()[0] == 1
    assert store.verify_archive() == {"blobs": 1, "corrupt": []}
    import gzip
    store.db.execute("UPDATE blobs SET gz=?", (gzip.compress(b"[1,3]"),))
    assert len(store.verify_archive()["corrupt"]) == 1
    with pytest.raises(ValueError):
        store.body(r1)


def test_add_fills_is_idempotent_and_keeps_extra_fields(tmp_path):
    store = SmartMoneyStore(tmp_path / "a.sqlite")
    f = make_fill(1, 1000)
    f["liquidation"] = {"method": "market"}
    assert store.add_fills("0xAB", [f, make_fill(2, 1001, coin="xyz:TSLA")], 5, None) == 2
    assert store.add_fills("0xab", [f], 6, None) == 0
    rows = store.db.execute("SELECT coin, dex, extra_json, first_fetched_ms FROM raw_fills ORDER BY tid").fetchall()
    assert rows[0] == ("BTC", "", json.dumps({"liquidation": {"method": "market"}}), 5)
    assert rows[1][1] == "xyz"


def test_config_loads_and_rejects_unknown_keys(tmp_path):
    cfg = load_config()
    assert cfg.api.page_size["userFillsByTime"] == 2000
    assert cfg.api.weight_budget_per_min <= 1200
    bad = tmp_path / "bad.toml"
    bad.write_text("[api]\nnope = 1\n")
    with pytest.raises(ValueError):
        load_config(bad)
    assert len(cfg.digest()) == 16


def test_run_bookkeeping(tmp_path):
    store = SmartMoneyStore(tmp_path / "a.sqlite")
    rid = store.start_run("test", "abc")
    store.end_run(stats={"requests": 1})
    row = store.db.execute("SELECT command, status, stats_json FROM collection_runs WHERE run_id=?", (rid,)).fetchone()
    assert row == ("test", "ok", '{"requests": 1}')
