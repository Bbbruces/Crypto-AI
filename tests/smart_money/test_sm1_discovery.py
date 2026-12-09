"""SM1.2: leaderboard candidate selection and the data-availability screen (offline)."""

import json

from crypto_ai.smart_money.collect.common import tracked_traders
from crypto_ai.smart_money.discovery.leaderboard import discover, latest_candidates, parse_rows, select_candidates
from crypto_ai.smart_money.discovery.screen import screen_all, screen_trader, window_pnl

from .hl_fakes import A1, A2, DAY, HOUR, MM, NOW, lb_row, make_fill, make_portfolio, setup

B1 = "0x" + "b1" * 20
SMALL = "0x" + "c1" * 20
LOSER = "0x" + "d1" * 20


def leaderboard():
    return {"leaderboardRows": [
        lb_row(MM, 5e6, pnl_all="50000", vlm_all="9000000000"),       # top volume, modest pnl
        lb_row(A1.upper().replace("0X", "0x"), 2e6, pnl_all="3000000", vlm_all="1000000"),
        lb_row(A2, 1e6, pnl_all="900000", pnl_month="-5000", vlm_all="500000"),
        lb_row(SMALL, 500, pnl_all="5000000", vlm_all="1"),            # below min account value
        lb_row(LOSER, 1e6, pnl_all="-100", pnl_month="800000"),
        lb_row(B1, 3e5, pnl_all="100000", pnl_month="10"),
        {"ethAddress": "not-an-address", "accountValue": "1", "windowPerformances": []},
    ]}


def test_parse_rows_keeps_strings_and_windows():
    rows = parse_rows(leaderboard())
    assert len(rows) == 6
    r = next(r for r in rows if r["address"] == A1)  # lower-cased
    assert r["windows"]["allTime"]["pnl"] == "3000000" and r["account_value"] == "2000000.0"


def test_selection_ranks_by_pnl_not_volume(tmp_path):
    cfg, store, client, fake, _ = setup(tmp_path, discovery={"max_candidates": 3, "min_account_value": 10_000.0})
    fake.leaderboard = leaderboard()
    res = discover(client, store, cfg)
    assert res["rows"] == 6
    assert res["addresses"] == [A1, A2, B1]  # MM has by far the most volume but is not selected
    rows = store.db.execute("SELECT address, data_json, response_id FROM trader_snapshots"
                            " WHERE source='leaderboard' ORDER BY address").fetchall()
    assert len(rows) == 3
    data = json.loads(rows[0][1])
    assert data["rule"] == {"name": "top_pnl", "rank_window": "allTime", "min_account_value": 10_000.0,
                            "min_rank_pnl": 0.0, "max_candidates": 3}
    assert json.loads(store.body(rows[0][2]))["leaderboardRows"]  # raw leaderboard archived
    assert {r[0] for r in store.db.execute("SELECT address FROM traders WHERE source='leaderboard'")} == {A1, A2, B1}
    assert latest_candidates(store) == [(A1, 1), (A2, 2), (B1, 3)]


def test_selection_by_month_window():
    rows = parse_rows(leaderboard())
    rule = {"name": "top_pnl", "rank_window": "month", "min_account_value": 10_000.0, "min_rank_pnl": 0.0,
            "max_candidates": 10}
    assert [r["address"] for r in select_candidates(rows, rule)] == [LOSER, B1]


def test_window_pnl_never_extrapolates():
    hist = [[NOW - 100 * DAY, "0"], [NOW - 50 * DAY, "10"], [NOW, "30"]]
    assert window_pnl(hist, NOW, 90) == (30.0, NOW - 100 * DAY)
    assert window_pnl(hist, NOW, 30) == (20.0, NOW - 50 * DAY)
    assert window_pnl(hist, NOW, 180) == (None, None)
    assert window_pnl([], NOW, 90) == (None, None)


def test_screen_metrics_and_eligibility(tmp_path):
    cfg, store, client, fake, _ = setup(tmp_path)
    start = NOW - 400 * DAY
    fake.portfolio[A1] = make_portfolio(start, pnl_per_day=100.0)
    fake.fills[A1] = [make_fill(i, NOW - 20 * HOUR + i * 1000) for i in range(30)]
    d = screen_trader(client, store, cfg, A1, leaderboard_rank=1)
    assert d["account_start_ms"] == start
    assert abs(d["history_days"] - 400) < 1e-6
    assert d["pnl_90d"] is not None and 9_000 <= d["pnl_90d"] <= 9_700  # base point at or before cutoff
    assert d["pnl_90d_base_ms"] <= NOW - 90 * DAY
    assert d["perp_pnl_180d"] is not None
    assert d["vlm_month"] == 123456.7
    assert d["probe_fills"] == 30 and d["fills_per_day"] == 30.0
    assert d["high_frequency"] is False and d["fills_per_day_is_lower_bound"] is False
    assert d["eligible"] is True and d["reasons"] == []
    probe = next(c for c in fake.calls if c["type"] == "userFillsByTime")
    assert probe["startTime"] == NOW - 24 * HOUR and probe["aggregateByTime"] is False
    row = store.db.execute("SELECT data_json, response_id FROM trader_snapshots WHERE source='screen'").fetchone()
    assert json.loads(row[0])["leaderboard_rank"] == 1
    assert isinstance(json.loads(store.body(row[1])), list)  # snapshot points at the archived portfolio


def test_screen_flags_high_frequency_from_one_full_page(tmp_path):
    cfg, store, client, fake, _ = setup(tmp_path, api={"page_size": {"userFillsByTime": 50}})
    fake.portfolio[MM] = make_portfolio(NOW - 300 * DAY)
    fake.fills[MM] = [make_fill(i, NOW - 23 * HOUR + i * 10) for i in range(5000)]
    cfg.discovery.max_fills_per_day = 40
    d = screen_trader(client, store, cfg, MM)
    assert d["probe_fills"] == 50 and d["fills_per_day_is_lower_bound"] is True
    assert d["high_frequency"] is True
    assert d["eligible"] is False and d["reasons"] == ["high_frequency"]
    assert sum(c["type"] == "userFillsByTime" for c in fake.calls) == 1  # one page only


def test_screen_short_history_gives_null_180d_and_skips_probe(tmp_path):
    cfg, store, client, fake, _ = setup(tmp_path)
    fake.portfolio[A2] = make_portfolio(NOW - 120 * DAY)
    d = screen_trader(client, store, cfg, A2)
    assert d["pnl_90d"] is not None
    assert d["pnl_180d"] is None and d["pnl_180d_base_ms"] is None  # not extrapolated
    assert d["reasons"] == ["history_too_short"] and d["eligible"] is False
    assert d["high_frequency"] is None
    assert not any(c["type"] == "userFillsByTime" for c in fake.calls)


def test_screen_records_unreachable_portfolio(tmp_path):
    cfg, store, client, fake, _ = setup(tmp_path)
    fake.portfolio[A1] = make_portfolio(NOW - 400 * DAY)
    fake.fail[("portfolio", A2)] = 422
    counts = screen_all(client, store, cfg, [(A1, 1), (A2, 2)])
    assert counts == {"screened": 2, "eligible": 1, "portfolio_unreachable": 1}
    d = json.loads(store.db.execute("SELECT data_json FROM trader_snapshots WHERE address=?", (A2,)).fetchone()[0])
    assert d["reasons"] == ["portfolio_unreachable"] and "422" in d["portfolio_error"]
    assert [r[4] for r in store.responses(user=A2)] == [422]  # the failure is archived
    assert tracked_traders(store, 10) == [A1]


def test_screen_rejects_accounts_without_perp_volume(tmp_path):
    """Smoke-test finding: vault/treasury accounts rank high on pnl but never trade perps."""
    from crypto_ai.smart_money.discovery.screen import screen_trader

    from .hl_fakes import A1, DAY, NOW, make_portfolio, setup

    cfg, store, client, fake, clock = setup(tmp_path)
    fake.portfolio[A1] = make_portfolio(NOW - 400 * DAY, vlm="0.0")
    data = screen_trader(client, store, cfg, A1)
    assert data["eligible"] is False and "no_perp_activity" in data["reasons"]
