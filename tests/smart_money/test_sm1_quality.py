"""SM1.5: data-quality report over a database filled by an offline collect run."""

import json

from crypto_ai.smart_money.collect.runner import Collector
from crypto_ai.smart_money.quality import build_report, render_markdown, write_report
from crypto_ai.smart_money.quality.report import _gaps, _poll_stats

from .hl_fakes import A1, DAY, HOUR, NOW, lb_row, make_candles, make_fill, make_portfolio, make_state, setup


def _filled(tmp_path):
    cfg, store, client, fake, clock = setup(tmp_path)
    fake.leaderboard = {"leaderboardRows": [lb_row(A1, 1e6, "500000")]}
    fake.portfolio[A1] = make_portfolio(NOW - 400 * DAY)
    fills = [make_fill(i, NOW - 50 * DAY + i * HOUR) for i in range(5)]
    for i, f in enumerate(fills):
        f["startPosition"] = f"{i / 10:.1f}"  # consistent chain 0 -> 0.5
    fake.fills[A1] = fills
    fake.states[A1] = make_state({"BTC": "0.5"})
    fake.funding_hist["BTC"] = [{"coin": "BTC", "fundingRate": "0.00001", "premium": "0", "time": NOW - HOUR}]
    fake.candles["BTC"] = make_candles("BTC", NOW - 3 * HOUR, NOW)
    Collector(cfg, store, client).run(once=True)
    return cfg, store, clock


def test_gap_helpers():
    assert _gaps([0, 1000, 5000], 1.0) == [(1000, 5000)]
    s = _poll_stats([0, 120_000, 240_000], 1, 120, 240_000)
    assert s["expected_polls"] == 3 and s["success_rate"] == 1.0 and s["gaps"] == 0
    s = _poll_stats([0], 0, 120, 1_200_000)  # one poll then silence: success low, a gap reported
    assert s["success_rate"] < 0.2 and s["gaps"] == 1
    assert _poll_stats([], 2, 120, 0)["success_rate"] is None


def test_report_end_to_end(tmp_path):
    cfg, store, clock = _filled(tmp_path)
    rep = build_report(store, cfg, now_ms=clock.ms)
    t = rep["traders"][A1]
    assert t["polls"]["polls_ok"] >= 1
    assert t["fills"]["n"] == 5 and t["fills"]["complete"] in (0, 1)
    # 5 buys of 0.1 from 0 -> 0.5 observed: reconciled, first fill is an OPEN (history complete from 0)
    assert t["reconciliation_rate"] == 1.0
    assert t["events"] == {"OPEN_LONG": 1, "INCREASE_LONG": 4}
    assert rep["archive"]["corrupt"] == 0
    assert rep["acceptance"]["archive_intact"] is True
    assert rep["acceptance"]["AC2_days>=14"] is False and rep["acceptance_passed"] is False  # one run only
    md = render_markdown(rep)
    assert "Acceptance checks" in md and "FAIL" in md


def test_report_is_reproducible_and_written(tmp_path):
    cfg, store, clock = _filled(tmp_path)
    a = build_report(store, cfg, now_ms=clock.ms)
    b = build_report(store, cfg, now_ms=clock.ms)
    assert a["position_events_digest"] == b["position_events_digest"]
    assert json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)
    md, js, rep = write_report(store, cfg, tmp_path / "reports")
    assert md.exists() and js.exists()
    assert store.db.execute("SELECT COUNT(*) FROM quality_reports").fetchone()[0] == 1
