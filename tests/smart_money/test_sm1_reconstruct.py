"""SM1.4: position reconstruction from fills and reconciliation against position polls."""

import json
from decimal import Decimal

import pytest

from crypto_ai.smart_money.config import ReconstructConfig
from crypto_ai.smart_money.reconstruct import (
    DERIVATION_VERSION,
    dec_str,
    position_events_digest,
    rebuild_position_events,
)
from crypto_ai.smart_money.store import SmartMoneyStore

A = "0xabc"
CFG = ReconstructConfig()


@pytest.fixture
def store(tmp_path):
    s = SmartMoneyStore(tmp_path / "r.sqlite")
    yield s
    s.close()


def fill(store, tid, t, side, sz, start, coin="BTC", oid=None, dir_=None, extra=None, fetched=None, addr=A):
    dex = coin.split(":", 1)[0] if ":" in coin else ""
    with store.tx() as db:
        db.execute("INSERT INTO raw_fills (address, tid, hash, oid, time_ms, coin, dex, side, px, sz, start_position,"
                   " dir, extra_json, first_fetched_ms) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (addr, tid, f"0x{tid:x}", oid if oid is not None else tid * 10, t, coin, dex, side, "100", sz,
                    start, dir_, json.dumps(extra) if extra else None, fetched if fetched is not None else t + 5000))


def poll(store, fetched, szi, coin="BTC", exch=None, addr=A):
    with store.tx() as db:
        db.execute("INSERT INTO raw_positions (address, fetched_at_ms, exchange_time_ms, dex, coin, szi)"
                   " VALUES (?,?,?,?,?,?)", (addr, fetched, exch, "", coin, szi))


def coverage(store, complete, addr=A):
    with store.tx() as db:
        db.execute("INSERT INTO fill_coverage (address, checked_at_ms, n_fills, complete, reason) VALUES (?,?,?,?,?)",
                   (addr, 1, 0, complete, "test"))


def events(store, coin="BTC"):
    rows = store.db.execute("SELECT seq, event_type, prev_szi, new_szi, delta_szi, source, source_ref, detail_json,"
                            " time_ms, known_at_ms, derivation_version FROM position_events"
                            " WHERE coin=? ORDER BY seq", (coin,)).fetchall()
    keys = ("seq", "type", "prev", "new", "delta", "source", "ref", "detail", "time", "known", "ver")
    out = [dict(zip(keys, r, strict=True)) for r in rows]
    for e in out:
        e["detail"] = json.loads(e["detail"])
    return out


def types(store, coin="BTC"):
    return [e["type"] for e in events(store, coin)]


def test_dec_str_normalisation():
    assert dec_str(Decimal("1.500")) == "1.5"
    assert dec_str(Decimal(100)) == "100"
    assert dec_str(Decimal("1E+2")) == "100"
    assert dec_str(Decimal("-0.000")) == "0"
    assert dec_str(Decimal("0.00000001")) == "0.00000001"


def test_long_lifecycle(store):
    fill(store, 1, 1000, "B", "1", "0")
    fill(store, 2, 2000, "B", "2", "1")
    fill(store, 3, 3000, "A", "1.5", "3")
    fill(store, 4, 4000, "A", "1.5", "1.5")
    stats = rebuild_position_events(store, config=CFG)
    ev = events(store)
    assert [e["type"] for e in ev] == ["OPEN_LONG", "INCREASE_LONG", "REDUCE_LONG", "CLOSE_LONG"]
    assert [(e["prev"], e["new"], e["delta"]) for e in ev] == [
        ("0", "1", "1"), ("1", "3", "2"), ("3", "1.5", "-1.5"), ("1.5", "0", "-1.5")]
    assert [e["seq"] for e in ev] == [0, 1, 2, 3]
    assert all(e["source"] == "fill" and e["ver"] == DERIVATION_VERSION for e in ev)
    assert ev[0]["ref"] == "fill:1" and ev[0]["time"] == 1000 and ev[0]["known"] == 6000
    assert stats["traders"][A]["events"]["OPEN_LONG"] == 1
    assert stats["traders"][A]["reconciliation_rate"] is None


def test_short_lifecycle(store):
    fill(store, 1, 1000, "A", "2", "0")
    fill(store, 2, 2000, "A", "1", "-2")
    fill(store, 3, 3000, "B", "2", "-3")
    fill(store, 4, 4000, "B", "1", "-1")
    rebuild_position_events(store, config=CFG)
    assert types(store) == ["OPEN_SHORT", "INCREASE_SHORT", "REDUCE_SHORT", "CLOSE_SHORT"]
    assert events(store)[-1]["new"] == "0"


def test_reversal_in_one_fill(store):
    fill(store, 1, 1000, "B", "1", "0")
    fill(store, 2, 2000, "A", "3", "1", dir_="Long > Short")
    rebuild_position_events(store, config=CFG)
    ev = events(store)
    assert [e["type"] for e in ev] == ["OPEN_LONG", "REVERSE"]
    assert (ev[1]["prev"], ev[1]["new"]) == ("1", "-2")
    assert ev[1]["detail"]["from_side"] == "long" and ev[1]["detail"]["to_side"] == "short"
    assert ev[1]["detail"]["dir"] == "Long > Short"


def test_partial_fills_of_one_order_are_separate_events(store):
    fill(store, 1, 1000, "B", "0.4", "0", oid=77)
    fill(store, 2, 1000, "B", "0.6", "0.4", oid=77)
    rebuild_position_events(store, config=CFG)
    ev = events(store)
    assert [e["type"] for e in ev] == ["OPEN_LONG", "INCREASE_LONG"]
    assert [e["detail"]["oid"] for e in ev] == [77, 77]


def test_baseline_for_pre_existing_position_never_open(store):
    fill(store, 1, 1000, "B", "1", "5")   # trader already long 5 before our fill history
    fill(store, 2, 2000, "A", "6", "6")
    rebuild_position_events(store, config=CFG)
    ev = events(store)
    assert [e["type"] for e in ev] == ["BASELINE", "INCREASE_LONG", "CLOSE_LONG"]
    assert ev[0]["source"] == "baseline" and (ev[0]["prev"], ev[0]["new"]) == ("0", "5")
    assert ev[0]["time"] == 1000 and "unknown open time" in ev[0]["detail"]["note"]
    assert not any(t.startswith("OPEN_") for t in types(store))


def test_fill_gap_state_correction(store):
    fill(store, 1, 1000, "B", "1", "0")
    fill(store, 2, 2000, "B", "1", "3")   # we expected 1: fills are missing in between
    stats = rebuild_position_events(store, config=CFG)
    ev = events(store)
    assert [e["type"] for e in ev] == ["OPEN_LONG", "STATE_CORRECTION", "INCREASE_LONG"]
    sc = ev[1]
    assert sc["detail"]["cause"] == "fill_gap" and (sc["prev"], sc["new"]) == ("1", "3")
    assert sc["detail"]["replayed_szi"] == "1" and sc["detail"]["fill_start_position"] == "3"
    assert (ev[2]["prev"], ev[2]["new"]) == ("3", "4")
    assert stats["traders"][A]["fill_gaps"] == 1


def test_start_position_within_tolerance_is_not_a_gap(store):
    fill(store, 1, 1000, "B", "1", "0")
    fill(store, 2, 2000, "B", "1", "1.0000000000001")
    rebuild_position_events(store, config=CFG)
    assert types(store) == ["OPEN_LONG", "INCREASE_LONG"]


def test_poll_match_counted(store):
    fill(store, 1, 1000, "B", "2", "0")
    poll(store, 1500, "2.0")
    poll(store, 2500, "2", exch=2400)
    stats = rebuild_position_events(store, config=CFG)
    t = stats["traders"][A]
    assert (t["polls_checked"], t["polls_matched"], t["mismatches"]) == (2, 2, 0)
    assert t["reconciliation_rate"] == 1.0
    assert types(store) == ["OPEN_LONG"]


def test_poll_mismatch_corrects_and_replay_continues(store):
    coverage(store, 0)
    fill(store, 1, 1000, "B", "2", "0")
    poll(store, 1500, "5")                # we miss fills: exchange says 5
    fill(store, 2, 2000, "A", "1", "5")   # consistent with observed value -> no fill_gap
    poll(store, 2500, "4")
    stats = rebuild_position_events(store, config=CFG)
    ev = events(store)
    assert [e["type"] for e in ev] == ["OPEN_LONG", "STATE_CORRECTION", "REDUCE_LONG"]
    sc = ev[1]
    assert sc["source"] == "poll" and sc["ref"] == "poll:1500" and sc["known"] == 1500
    assert sc["detail"]["cause"] == "missing_fills" and sc["detail"]["fill_coverage"] == "incomplete"
    assert (sc["prev"], sc["new"]) == ("2", "5")
    assert (ev[2]["prev"], ev[2]["new"]) == ("5", "4")
    t = stats["traders"][A]
    assert (t["polls_checked"], t["polls_matched"], t["mismatches"]) == (2, 1, 1)
    assert t["reconciliation_rate"] == 0.5


def test_poll_cutoff_uses_exchange_time(store):
    poll(store, 900, "0")
    fill(store, 1, 1000, "B", "1", "0")
    poll(store, 1200, "0", exch=999)      # exchange snapshot predates the fill: matches 0
    poll(store, 1300, "1", exch=1000)     # fill at time_ms == cutoff is applied
    stats = rebuild_position_events(store, config=CFG)
    assert types(store) == ["OPEN_LONG"]
    assert stats["traders"][A]["mismatches"] == 0


def test_poll_before_fill_history(store):
    poll(store, 500, "0")
    poll(store, 800, "3")
    fill(store, 1, 1000, "A", "3", "3")
    rebuild_position_events(store, config=CFG)
    ev = events(store)
    assert [e["type"] for e in ev] == ["STATE_CORRECTION", "CLOSE_LONG"]
    assert ev[0]["detail"]["cause"] == "before_fill_history"


def test_polls_only_coin(store):
    poll(store, 1000, "2", coin="ETH")
    poll(store, 2000, "2", coin="ETH")
    poll(store, 3000, "-1", coin="ETH")
    poll(store, 4000, "0", coin="ETH")
    stats = rebuild_position_events(store, config=CFG)
    ev = events(store, "ETH")
    assert [e["type"] for e in ev] == ["BASELINE", "STATE_CORRECTION", "STATE_CORRECTION"]
    assert ev[0]["source"] == "poll" and (ev[0]["prev"], ev[0]["new"]) == ("0", "2")
    assert all(e["detail"]["cause"] == "no_fills" for e in ev[1:])
    assert [(e["prev"], e["new"]) for e in ev[1:]] == [("2", "-1"), ("-1", "0")]
    t = stats["traders"][A]
    assert (t["baseline_polls"], t["polls_checked"], t["polls_matched"]) == (1, 3, 1)


def test_liquidation_flag(store):
    fill(store, 1, 1000, "B", "1", "0")
    fill(store, 2, 2000, "A", "1", "1", extra={"liquidation": {"liquidatedUser": A, "method": "market"}})
    rebuild_position_events(store, config=CFG)
    ev = events(store)
    assert ev[1]["type"] == "CLOSE_LONG" and ev[1]["detail"]["liquidation"] is True
    assert "liquidation" not in ev[0]["detail"]


def test_same_ms_fills_ordered_by_tid(store):
    fill(store, 20, 1000, "B", "1", "1")  # inserted first, but tid 20 comes after tid 10
    fill(store, 10, 1000, "B", "1", "0")
    rebuild_position_events(store, config=CFG)
    ev = events(store)
    assert [e["ref"] for e in ev] == ["fill:10", "fill:20"]
    assert [e["type"] for e in ev] == ["OPEN_LONG", "INCREASE_LONG"]


def test_decimal_precision_exact(store):
    fill(store, 1, 1000, "B", "0.1", "0")
    fill(store, 2, 2000, "B", "0.2", "0.1")
    fill(store, 3, 3000, "A", "0.3", "0.3")
    poll(store, 2500, "0.3")
    stats = rebuild_position_events(store, config=ReconstructConfig(rel_tol="0", abs_tol="0"))
    ev = events(store)
    assert [e["type"] for e in ev] == ["OPEN_LONG", "INCREASE_LONG", "CLOSE_LONG"]
    assert ev[1]["new"] == "0.3" and ev[2]["new"] == "0"
    assert stats["traders"][A]["polls_matched"] == 1


def test_rebuild_single_trader_leaves_others(store):
    fill(store, 1, 1000, "B", "1", "0")
    fill(store, 1, 1000, "B", "1", "0", addr="0xdef")
    rebuild_position_events(store, config=CFG)
    stats = rebuild_position_events(store, address="0xABC", config=CFG)
    assert list(stats["traders"]) == [A]
    n = store.db.execute("SELECT COUNT(*) FROM position_events").fetchone()[0]
    assert n == 2


def test_digest_deterministic_and_sensitive(store):
    fill(store, 1, 1000, "B", "1", "5")
    fill(store, 2, 2000, "A", "2", "6")
    poll(store, 2500, "3")
    poll(store, 1000, "1", coin="ETH")
    rebuild_position_events(store, config=CFG)
    d1 = position_events_digest(store)
    rows1 = store.db.execute("SELECT * FROM position_events ORDER BY address, dex, coin, seq").fetchall()
    rebuild_position_events(store, config=CFG)
    assert position_events_digest(store) == d1
    assert store.db.execute("SELECT * FROM position_events ORDER BY address, dex, coin, seq").fetchall() == rows1
    with store.tx() as db:
        db.execute("UPDATE raw_fills SET sz='2.5' WHERE tid=2")
    rebuild_position_events(store, config=CFG)
    assert position_events_digest(store) != d1


def test_same_ms_fills_are_chained_by_start_position_not_tid(tmp_path):
    """Smoke-test finding: tid is not chronological within one millisecond."""
    from crypto_ai.smart_money.reconstruct import rebuild_position_events
    from crypto_ai.smart_money.store import SmartMoneyStore

    store = SmartMoneyStore(tmp_path / "c.sqlite")
    a = "0x" + "c1" * 20
    # real order: 0 -> 0.00462 (tid 30) -> 0.00474 (tid 10) -> -0.00338 (tid 20)
    fills = [
        {"tid": 10, "time": 1000, "side": "B", "sz": "0.00012", "startPosition": "0.00462"},
        {"tid": 20, "time": 1000, "side": "A", "sz": "0.00812", "startPosition": "0.00474"},
        {"tid": 30, "time": 1000, "side": "B", "sz": "0.00462", "startPosition": "0"},
        {"tid": 40, "time": 1000, "side": "A", "sz": "1", "startPosition": "5", "coin": "@107"},  # spot: ignored
    ]
    store.add_fills(a, [dict(hash=f"0x{f['tid']}", oid=f["tid"], coin=f.get("coin", "BTC"), px="100", dir="x",
                             closedPnl="0", fee="0", feeToken="USDC", crossed=True, **{k: v for k, v in f.items()
                                                                                         if k != "coin"})
                        for f in fills], 2000, None)
    stats = rebuild_position_events(store, a)
    rows = store.db.execute("SELECT coin, event_type, prev_szi, new_szi FROM position_events ORDER BY seq").fetchall()
    assert rows == [("BTC", "OPEN_LONG", "0", "0.00462"), ("BTC", "INCREASE_LONG", "0.00462", "0.00474"),
                    ("BTC", "REVERSE", "0.00474", "-0.00338")]
    assert "STATE_CORRECTION" not in stats["traders"][a]["events"]
