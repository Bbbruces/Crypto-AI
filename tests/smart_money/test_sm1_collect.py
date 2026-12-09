"""SM1.3: collectors (positions, fills + coverage, ledger, funding, market) and the runner (offline)."""

import json

from crypto_ai.smart_money.collect.common import get_state
from crypto_ai.smart_money.collect.fills import sync_fills
from crypto_ai.smart_money.collect.funding import sync_funding
from crypto_ai.smart_money.collect.ledger import sync_ledger
from crypto_ai.smart_money.collect.market import (archive_perp_dexs, market_coins, snapshot_market, sync_candles,
                                                  sync_funding_history)
from crypto_ai.smart_money.collect.positions import poll_positions
from crypto_ai.smart_money.collect.runner import Collector

from .hl_fakes import A1, A2, DAY, HOUR, NOW, lb_row, make_candles, make_fill, make_portfolio, make_state, setup


def screen_snapshot(store, address, account_start_ms, high_frequency=False, eligible=True, rank=1):
    data = {"account_start_ms": account_start_ms, "high_frequency": high_frequency, "eligible": eligible,
            "leaderboard_rank": rank, "reasons": []}
    store.db.execute("INSERT INTO trader_snapshots VALUES (?,?,?,?,?)",
                     (address, NOW - DAY, "screen", json.dumps(data), None))
    store.db.commit()


def coverage_rows(store, address):
    return store.db.execute("SELECT oldest_fill_ms, newest_fill_ms, n_fills, account_start_ms, complete, reason"
                            " FROM fill_coverage WHERE address=? ORDER BY checked_at_ms", (address,)).fetchall()


# ---- positions -------------------------------------------------------------------------------
def test_positions_poll_writes_explicit_zero_on_disappearance(tmp_path):
    cfg, store, client, fake, clock = setup(tmp_path)
    fake.states[A1] = make_state({"BTC": "0.5", "ETH": "-2.0"}, t=NOW - 5)
    r1 = poll_positions(client, store, A1)
    assert r1["open"] == 2 and r1["closed"] == []
    clock.ms += 120_000
    fake.states[A1] = make_state({"BTC": "0.5"}, t=clock.ms - 5)
    assert poll_positions(client, store, A1)["closed"] == ["ETH"]
    clock.ms += 120_000
    assert poll_positions(client, store, A1)["closed"] == []  # ETH already closed, no repeated zero row
    rows = store.db.execute("SELECT fetched_at_ms, exchange_time_ms, coin, szi, leverage_value, cum_funding_json"
                            " FROM raw_positions ORDER BY fetched_at_ms, coin").fetchall()
    assert [(r[0] - NOW, r[2], r[3]) for r in rows] == [
        (0, "BTC", "0.5"), (0, "ETH", "-2.0"), (120_000, "BTC", "0.5"), (120_000, "ETH", "0"),
        (240_000, "BTC", "0.5")]
    assert rows[0][1] == NOW - 5 and rows[0][4] == "10" and json.loads(rows[0][5])["sinceOpen"] == "0.5"
    acc = store.db.execute("SELECT COUNT(*), MIN(account_value), MIN(withdrawable) FROM account_snapshots").fetchone()
    assert acc == (3, "10000.0", "9900.0")


def test_positions_all_closed_then_reopened(tmp_path):
    cfg, store, client, fake, clock = setup(tmp_path)
    fake.states[A1] = make_state({"SOL": "10"})
    poll_positions(client, store, A1)
    clock.ms += 1000
    fake.states[A1] = make_state({})
    assert poll_positions(client, store, A1)["closed"] == ["SOL"]
    clock.ms += 1000
    assert poll_positions(client, store, A1)["closed"] == []
    assert store.db.execute("SELECT COUNT(*) FROM raw_positions WHERE szi='0'").fetchone()[0] == 1


# ---- fills -----------------------------------------------------------------------------------
def test_fill_backfill_in_slices_then_incremental_dedupes(tmp_path):
    cfg, store, client, fake, clock = setup(tmp_path, api={"page_size": {"userFillsByTime": 3}},
                                            collect={"slice_pages": 2})
    start = NOW - 30 * DAY
    screen_snapshot(store, A1, start)
    fake.fills[A1] = [make_fill(i, start + i * HOUR) for i in range(10)]
    first = sync_fills(client, store, cfg, A1)
    assert first["done"] is False and first["coverage"]["reason"] == "in_progress"
    while not sync_fills(client, store, cfg, A1)["done"]:
        pass
    assert store.db.execute("SELECT COUNT(*) FROM raw_fills").fetchone()[0] == 10
    assert fake.calls[0]["startTime"] == 0 and fake.calls[0]["aggregateByTime"] is False
    # incremental: starts at the newest stored fill (inclusive), stores only new fills
    fake.fills[A1] += [make_fill(10, start + 9 * HOUR), make_fill(11, start + 20 * HOUR)]
    n_calls = len(fake.calls)
    res = sync_fills(client, store, cfg, A1)
    assert fake.calls[n_calls]["startTime"] == start + 9 * HOUR
    assert res["new_fills"] == 2 and res["done"] is True
    assert store.db.execute("SELECT COUNT(*) FROM raw_fills").fetchone()[0] == 12
    assert res["coverage"]["complete"] == 1 and res["coverage"]["reason"] == "complete"
    rid = store.db.execute("SELECT response_id FROM raw_fills WHERE tid=11").fetchone()[0]
    assert any(f["tid"] == 11 for f in json.loads(store.body(rid)))  # per-page response id


def test_coverage_history_cap_when_oldest_fill_is_after_account_start(tmp_path):
    cfg, store, client, fake, _ = setup(tmp_path)
    start = NOW - 400 * DAY
    screen_snapshot(store, A1, start)
    fake.fills[A1] = [make_fill(i, NOW - 100 * DAY + i * HOUR) for i in range(20)]  # older fills not served
    cov = sync_fills(client, store, cfg, A1)["coverage"]
    assert cov["complete"] == 0 and cov["reason"] == "history_cap"
    assert cov["oldest_fill_ms"] == NOW - 100 * DAY and cov["account_start_ms"] == start
    screen_snapshot(store, A2, start, high_frequency=True)
    fake.fills[A2] = [make_fill(i, NOW - DAY + i) for i in range(20)]
    assert sync_fills(client, store, cfg, A2)["coverage"]["reason"] == "high_frequency"


def test_coverage_stalled_is_never_complete_and_does_not_loop(tmp_path):
    cfg, store, client, fake, _ = setup(tmp_path, api={"page_size": {"userFillsByTime": 3}})
    start = NOW - 10 * DAY
    screen_snapshot(store, A1, start)
    fake.fills[A1] = ([make_fill(0, start)] + [make_fill(i, start + HOUR) for i in range(1, 6)]
                      + [make_fill(9, start + 2 * HOUR)])
    res = sync_fills(client, store, cfg, A1)
    assert res["done"] is True
    assert res["coverage"]["complete"] == 0 and res["coverage"]["reason"] == "stalled"
    assert get_state(store, "fills", A1)[1]["gaps"] == [start + HOUR]
    assert store.db.execute("SELECT MAX(time_ms) FROM raw_fills").fetchone()[0] == start + 2 * HOUR
    assert sync_fills(client, store, cfg, A1)["coverage"]["reason"] == "stalled"  # sticky


def test_coverage_without_account_start(tmp_path):
    cfg, store, client, fake, _ = setup(tmp_path)
    fake.fills[A1] = [make_fill(1, NOW - DAY)]
    assert sync_fills(client, store, cfg, A1)["coverage"]["reason"] == "no_account_start"
    assert coverage_rows(store, A1)[-1][4] == 0


def test_coverage_backfill_started_after_account_start(tmp_path):
    cfg, store, client, fake, _ = setup(tmp_path, collect={"fills_backfill_start_ms": NOW - 5 * DAY})
    screen_snapshot(store, A1, NOW - 4 * DAY)  # would be "complete" if checked only by the oldest fill
    screen_snapshot(store, A2, NOW - 10 * DAY)
    fake.fills[A1] = [make_fill(1, NOW - 4 * DAY)]
    fake.fills[A2] = [make_fill(2, NOW - 4 * DAY)]
    assert sync_fills(client, store, cfg, A1)["coverage"]["complete"] == 1
    assert sync_fills(client, store, cfg, A2)["coverage"]["reason"] == "backfill_started_after_account_start"


# ---- ledger / funding ------------------------------------------------------------------------
def test_ledger_and_funding_are_idempotent(tmp_path):
    cfg, store, client, fake, clock = setup(tmp_path, api={"page_size": {"userFunding": 3}},
                                            collect={"slice_pages": 1})
    fake.ledger[A1] = [
        {"time": NOW - 3 * DAY, "hash": "0x01", "delta": {"type": "deposit", "usdc": "1000.0"}},
        {"time": NOW - 2 * DAY, "hash": "0x02", "delta": {"type": "withdraw", "usdc": "10.0", "nonce": 1, "fee": "1.0"}},
        {"time": NOW - 2 * DAY, "hash": "0x02", "delta": {"type": "spotTransfer", "token": "USDC", "amount": "5"}}]
    fake.funding[A1] = [{"time": NOW - k * HOUR, "hash": "0x" + "0" * 64,
                         "delta": {"type": "funding", "coin": c, "usdc": "-0.5", "szi": "1.0",
                                   "fundingRate": "0.0000125", "nSamples": None}}
                        for k in (3, 2, 1) for c in ("BTC", "ETH")]
    r = sync_ledger(client, store, cfg, A1)
    f = sync_funding(client, store, cfg, A1)
    assert (r["new"], r["done"]) == (3, True)
    assert f["new"] == 3 and f["done"] is False  # 3-item pages, one page per slice
    while not sync_funding(client, store, cfg, A1)["done"]:
        pass
    first = store.db.execute("SELECT MIN(first_fetched_ms), MAX(first_fetched_ms) FROM ledger_updates").fetchone()
    clock.ms += HOUR
    assert sync_ledger(client, store, cfg, A1)["new"] == 0
    assert sync_funding(client, store, cfg, A1)["new"] == 0
    assert store.db.execute("SELECT COUNT(*) FROM ledger_updates").fetchone()[0] == 3
    assert store.db.execute("SELECT COUNT(*) FROM funding_payments").fetchone()[0] == 6
    assert store.db.execute("SELECT MIN(first_fetched_ms), MAX(first_fetched_ms) FROM ledger_updates"
                            ).fetchone() == first  # first fetch time kept
    types = {r[0] for r in store.db.execute("SELECT delta_type FROM ledger_updates")}
    assert types == {"deposit", "withdraw", "spotTransfer"}
    row = store.db.execute("SELECT coin, usdc, n_samples, response_id FROM funding_payments ORDER BY time_ms, coin"
                           ).fetchone()
    assert row[:3] == ("BTC", "-0.5", None) and row[3] is not None


# ---- market ----------------------------------------------------------------------------------
def test_market_snapshot_joins_universe_and_ctx(tmp_path):
    cfg, store, client, fake, _ = setup(tmp_path)
    assert snapshot_market(client, store)["coins"] == 3
    rows = {r[0]: r[1:] for r in store.db.execute(
        "SELECT coin, mark_px, mid_px, premium, impact_bid_px, impact_ask_px, sz_decimals, max_leverage,"
        " is_delisted, fetched_at_ms FROM market_snapshots")}
    assert rows["BTC"] == ("97000.0", "97000.5", "0.0001", "96990.0", "97010.0", 5, 40, 0, NOW)
    assert rows["ETH"][:5] == ("3500.0", None, None, None, None)  # nulls preserved
    assert rows["OLD"][7] == 1
    assert market_coins(store, cfg) == ["BTC", "ETH"]  # delisted coin skipped
    assert archive_perp_dexs(client)["dexs"] == 1


def test_funding_history_incremental(tmp_path):
    cfg, store, client, fake, clock = setup(tmp_path, collect={"funding_history_backfill_days": 2})
    fake.funding_hist["BTC"] = [{"coin": "BTC", "fundingRate": "0.0000125", "premium": "0.0001", "time": NOW - k * HOUR}
                                for k in range(100, 0, -1)]
    assert sync_funding_history(client, store, cfg, "BTC")["new"] == 48  # only the configured backfill window
    fake.funding_hist["BTC"].append({"coin": "BTC", "fundingRate": "0.00001", "premium": "0.0", "time": NOW + HOUR})
    clock.ms += 2 * HOUR
    assert sync_funding_history(client, store, cfg, "BTC")["new"] == 1
    assert fake.calls[-1]["startTime"] == NOW - HOUR


def test_candles_exclude_the_open_candle(tmp_path):
    cfg, store, client, fake, clock = setup(tmp_path)
    clock.ms = NOW + 30 * 60_000  # half-way through the NOW candle
    fake.candles["BTC"] = make_candles("BTC", NOW - 10 * HOUR, clock.ms)
    res = sync_candles(client, store, cfg, "BTC")
    assert res["skipped_open"] == 1 and res["new"] == 10
    assert store.db.execute("SELECT MAX(open_ms), MAX(close_ms) FROM candles").fetchone() == (NOW - HOUR, NOW - 1)
    req = fake.calls[-1]["req"]
    assert req["interval"] == "1h" and req["startTime"] == clock.ms - 5000 * HOUR
    clock.ms = NOW + HOUR + 60_000  # NOW candle closed, next one open
    fake.candles["BTC"] = make_candles("BTC", NOW - 10 * HOUR, clock.ms)
    res = sync_candles(client, store, cfg, "BTC")
    assert res["new"] == 1 and res["skipped_open"] == 1
    assert fake.calls[-1]["req"]["startTime"] == NOW - HOUR
    assert store.db.execute("SELECT COUNT(*), MAX(open_ms) FROM candles").fetchone() == (11, NOW)


# ---- runner ----------------------------------------------------------------------------------
def test_runner_once_end_to_end_survives_a_failing_trader(tmp_path):
    cfg, store, client, fake, clock = setup(tmp_path)
    bad = "0x" + "bd" * 20
    fake.leaderboard = {"leaderboardRows": [lb_row(A1, 1e6, "500000"), lb_row(A2, 1e6, "400000")]}
    fake.portfolio[A1] = make_portfolio(NOW - 400 * DAY)
    fake.portfolio[A2] = make_portfolio(NOW - 30 * DAY)            # too short -> not tracked
    fake.portfolio[bad] = make_portfolio(NOW - 400 * DAY)
    fake.fills[A1] = [make_fill(i, NOW - 50 * DAY + i * HOUR) for i in range(5)]
    fake.states[A1] = make_state({"BTC": "1.0"})
    fake.funding_hist["BTC"] = [{"coin": "BTC", "fundingRate": "0.00001", "premium": "0", "time": NOW - HOUR}]
    fake.candles["BTC"] = make_candles("BTC", NOW - 3 * HOUR, NOW)
    for t in ("clearinghouseState", "userFillsByTime", "userNonFundingLedgerUpdates", "userFunding"):
        fake.fail[(t, bad)] = 422
    fake.fail[("candleSnapshot", "ETH")] = 500
    store.add_trader(bad, "manual")

    res = Collector(cfg, store, client).run(once=True)
    assert res["status"] == "ok"
    assert set(res["jobs_done"]) == {"positions", "market_snapshot", "perp_dexs", "discovery", "traders",
                                     "market_history"}
    failed = {(e["job"], e["key"]) for e in res["error_list"]}
    # 'bad' passes the screen (fill probe failed -> not eligible) but is manual, so it is tracked
    assert ("positions", bad) in failed and ("traders", f"fills:{bad}") in failed
    assert ("market_history", "candles:ETH") in failed
    assert all(e["response_id"] for e in res["error_list"])  # each failure points at its archived response
    # the healthy trader and coins were still collected
    assert store.db.execute("SELECT COUNT(*) FROM raw_fills WHERE address=?", (A1,)).fetchone()[0] == 5
    assert store.db.execute("SELECT COUNT(*) FROM funding_history").fetchone()[0] == 1
    assert store.db.execute("SELECT COUNT(*) FROM candles WHERE coin='BTC'").fetchone()[0] >= 3
    screened = {r[0] for r in store.db.execute("SELECT address FROM trader_snapshots WHERE source='screen'")}
    assert screened == {A1, A2, bad}
    run = store.db.execute("SELECT command, status, stats_json FROM collection_runs").fetchone()
    assert run[0] == "collect --once" and run[1] == "ok"
    assert json.loads(run[2])["errors"] == res["errors"] > 0

    # nothing is due right after: a second --once only re-checks the schedule
    n_calls = len(fake.calls)
    res2 = Collector(cfg, store, client).run(once=True)
    assert res2["units"] == 0 and len(fake.calls) == n_calls
    # --once polls positions at the END, so traders tracked by this run's discovery are polled too
    assert res["position_polls"] >= 1
    assert store.db.execute("SELECT coin, szi FROM raw_positions WHERE address=?", (A1,)).fetchall() == [("BTC", "1.0")]
    # positions are due again after position_poll_s
    clock.ms += cfg.collect.position_poll_s * 1000
    res3 = Collector(cfg, store, client).run(once=True)
    assert res3["position_polls"] == 1 and set(res3["jobs_done"]) == {"positions"}
    assert store.db.execute("SELECT COUNT(*) FROM raw_positions WHERE address=?", (A1,)).fetchone()[0] == 2


def test_runner_loop_polls_between_slices_and_stops_on_ctrl_c(tmp_path):
    cfg, store, client, fake, clock = setup(tmp_path, api={"page_size": {"userFillsByTime": 2}},
                                            collect={"slice_pages": 1, "market_coins": ["BTC"]})
    store.add_trader(A1, "manual")
    fake.fills[A1] = [make_fill(i, NOW - DAY + i * HOUR) for i in range(8)]
    fake.portfolio[A1] = make_portfolio(NOW - 400 * DAY)
    fake.leaderboard = {"leaderboardRows": []}

    polls = []
    real_poll = Collector.poll_all_positions

    def advancing_poll(self):
        polls.append(clock.ms)
        real_poll(self)

    class Stop:
        def __call__(self, s):
            raise KeyboardInterrupt

    col = Collector(cfg, store, client, sleep=Stop())
    col.poll_all_positions = advancing_poll.__get__(col)
    original = col.run_unit

    def slow_unit(unit):  # every unit "takes" 60 s, so polls become due during the fill backfill
        original(unit)
        clock.ms += 60_000

    col.run_unit = slow_unit
    res = col.run(once=False)
    assert res["status"] == "interrupted"
    assert len(polls) >= 3  # polls interleaved with the backfill slices
    assert store.db.execute("SELECT COUNT(*) FROM raw_fills").fetchone()[0] == 8
    assert store.db.execute("SELECT status FROM collection_runs").fetchone()[0] == "interrupted"


def test_failed_job_is_retried_sooner_and_positions_wait_for_traders(tmp_path):
    """Review fix: a job with errors is due again after retry_after_error_s; an empty poll is not 'done'."""
    from crypto_ai.smart_money.collect.runner import Collector
    from crypto_ai.smart_money.config import load_config
    from crypto_ai.smart_money.hyperliquid.client import InfoClient
    from crypto_ai.smart_money.store import SmartMoneyStore

    cfg = load_config()
    store = SmartMoneyStore(tmp_path / "r.sqlite")
    t = [10_000_000_000]
    client = InfoClient("https://x/info", store, transport=lambda u, d, to: (500, b"down"),
                        sleep=lambda s: None, max_retries=0, now_ms=lambda: t[0])
    col = Collector(cfg, store, client, sleep=lambda s: None)
    col.poll_all_positions()
    assert col.last_done["positions"] is None  # nothing tracked: not marked done
    col._record_error("discovery", "leaderboard", RuntimeError("x"))
    col.mark_done("discovery")
    assert not col.is_due("discovery", t[0] + (cfg.collect.retry_after_error_s - 1) * 1000)
    assert col.is_due("discovery", t[0] + cfg.collect.retry_after_error_s * 1000)
    col.mark_done("discovery")  # clean run: full interval again
    assert not col.is_due("discovery", t[0] + cfg.collect.retry_after_error_s * 1000)


def test_first_ledger_sync_starts_at_backfill_window(tmp_path):
    from crypto_ai.smart_money.collect.ledger import sync_ledger

    from .hl_fakes import A1, DAY, NOW, setup

    cfg, store, client, fake, clock = setup(tmp_path)
    sync_ledger(client, store, cfg, A1)
    reqs = [json.loads(r[2]) for r in store.responses(endpoint="info:userNonFundingLedgerUpdates")]
    assert reqs and reqs[0]["startTime"] >= NOW - cfg.collect.account_history_backfill_days * DAY - DAY
