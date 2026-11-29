"""Phase E: statistics conventions, frozen overlay, nulls, liquidation and buffer model (no real runs)."""

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from crypto_ai.research import stats_e as S
from crypto_ai.research.carry_e import CarryConfig, buffer_cut, carry_e, liq_price, timing_schedule
from crypto_ai.research.costs import CostModel

IDX = pd.date_range("2021-01-04", periods=728, freq="D", tz="UTC")     # starts on a Monday, 104 full weeks


# ---- Sharpe conventions ----------------------------------------------------------------------------
def test_daily_and_weekly_sharpe_conventions():
    r = pd.Series(np.random.default_rng(0).normal(0.001, 0.01, len(IDX)), index=IDX)
    assert S.sharpe_day(r) == pytest.approx(r.mean() / r.std(ddof=1) * math.sqrt(365))
    w = S.weekly_returns(r)
    assert len(w) == 104
    assert w.iloc[0] == pytest.approx(float(np.prod(1 + r.iloc[:7]) - 1))
    assert len(S.weekly_returns(r.iloc[3:])) == 103                    # incomplete first week dropped
    assert S.sharpe_week(r) == pytest.approx(w.mean() / w.std(ddof=1) * math.sqrt(52))


def test_lo_correction_formula_and_annualisation():
    eta0, _ = S.lo_eta(np.zeros(10))
    assert eta0 == pytest.approx(math.sqrt(365))                       # no autocorrelation: plain sqrt(365)
    phi = 0.3
    rho = np.array([phi ** k for k in range(1, 11)])
    eta, flag = S.lo_eta(rho)
    manual = 365 / math.sqrt(365 + 2 * sum((365 - k) * phi ** k for k in range(1, 11)))
    assert eta == pytest.approx(manual) and not flag and eta < math.sqrt(365)
    rng = np.random.default_rng(1)
    e = rng.normal(0, 0.01, 5000)
    x = np.zeros(5000)
    for t in range(1, 5000):
        x[t] = phi * x[t - 1] + e[t]
    r = pd.Series(x + 0.001, index=pd.date_range("2010-01-01", periods=5000, freq="D", tz="UTC"))
    lo, _ = S.sharpe_lo(r)
    assert lo < S.sharpe_day(r)                                         # positive autocorrelation lowers it
    assert lo == pytest.approx(r.mean() / r.std(ddof=1) * S.lo_eta(S.autocorr(r))[0])
    ss = S.sharpe_set(r)
    assert ss["sharpe_min"] == min(ss["sharpe_day"], ss["sharpe_week"], ss["sharpe_lo"])


def test_lo_negative_denominator_is_flagged():
    eta, flag = S.lo_eta(np.full(10, -0.2))
    assert flag and eta == pytest.approx(math.sqrt(365))


# ---- multiple testing, HAC, CIs -------------------------------------------------------------------------
def test_holm():
    h = S.holm({"a": 0.01, "b": 0.04, "c": 0.03, "d": 0.005, "e": 0.2})
    assert h["d"]["reject"] and h["a"]["reject"]                        # 0.005 <= .01, 0.01 <= .0125
    assert not h["c"]["reject"] and not h["b"]["reject"] and not h["e"]["reject"]   # 0.03 > .05/3 stops
    assert h["d"]["p_holm"] == pytest.approx(0.025) and h["a"]["p_holm"] == pytest.approx(0.04)
    assert h["e"]["p_holm"] == pytest.approx(0.2)


def test_newey_west_and_bootstrap_ci_reproducible():
    x = pd.Series(np.random.default_rng(2).normal(0.1, 1, 2000))
    t_nw = S.newey_west_t(x)
    t_ols = x.mean() / (x.std(ddof=0) / math.sqrt(len(x)))
    assert t_nw == pytest.approx(t_ols, rel=0.15)
    r = pd.Series(np.random.default_rng(3).normal(0.001, 0.01, 700), index=IDX[:700])
    a = S.block_bootstrap_ci(r, S.sharpe_day, reps=300)
    b = S.block_bootstrap_ci(r, S.sharpe_day, reps=300)
    assert a == b and a[0] < S.sharpe_day(r) < a[1]


def test_spread_is_sensitivity_only_and_keeps_total():
    r = pd.Series(np.random.default_rng(4).normal(0, 0.02, 100), index=IDX[:100])
    blk = IDX[40:44]
    x = S.spread_blocks(r, [blk])
    assert np.prod(1 + x) == pytest.approx(np.prod(1 + r)) and x.loc[blk].nunique() == 1
    assert (x.drop(blk) == r.drop(blk)).all()


def test_calendar_rule_periods():
    r = pd.Series(0.001, index=pd.date_range("2023-01-01", "2024-06-30", freq="D", tz="UTC"))
    cal = S.period_returns(r, {"2023H1": ("2023-01-01", "2023-07-01"), "2023H2": ("2023-07-01", "2024-01-01"),
                                "2024H1": ("2024-01-01", "2024-07-01")})
    assert set(cal) == {"2023H1", "2023H2", "2024H1"} and all(v > 0 for v in cal.values())


# ---- frozen overlay (adjustment 1) -----------------------------------------------------------------------
def test_overlay_factors_frozen_on_development_and_reused():
    rng = np.random.default_rng(5)
    sys_dev = pd.Series(rng.normal(0.0005, 0.008, 900), index=pd.date_range("2020-07-01", periods=900, freq="D", tz="UTC"))
    slv_dev = pd.Series(rng.normal(0.0008, 0.02, 900), index=sys_dev.index)
    f = S.overlay_factors(sys_dev, slv_dev, 0.25)
    assert (f["k"] * slv_dev).std(ddof=1) == pytest.approx(0.25 * sys_dev.std(ddof=1))     # sleeve = 25% of benchmark vol
    assert S.apply_overlay(sys_dev, slv_dev, f).std(ddof=1) == pytest.approx(sys_dev.std(ddof=1))
    sys_val = pd.Series(rng.normal(0.001, 0.02, 500), index=pd.date_range("2023-01-01", periods=500, freq="D", tz="UTC"))
    slv_val = pd.Series(rng.normal(0.0, 0.05, 500), index=sys_val.index)
    combo = S.apply_overlay(sys_val, slv_val, f)
    assert combo.to_numpy() == pytest.approx((f["c"] * (sys_val + f["k"] * slv_val)).to_numpy())   # same k and c
    assert S.overlay_factors(sys_val, slv_val)["k"] != pytest.approx(f["k"])                        # would differ: not used


# ---- nulls (adjustment 3) ---------------------------------------------------------------------------
def test_permutation_only_among_members_and_seeded():
    sc = pd.DataFrame(np.arange(40, dtype=float).reshape(4, 10), index=IDX[:4], columns=list("abcdefghij"))
    mem = pd.DataFrame(True, index=sc.index, columns=sc.columns)
    mem.iloc[:, 7:] = False
    a = S.permute_scores(sc, mem, np.random.default_rng(S.seed_for(1, 0)))
    b = S.permute_scores(sc, mem, np.random.default_rng(S.seed_for(1, 0)))
    pd.testing.assert_frame_equal(a, b)
    assert (a.iloc[:, 7:] == sc.iloc[:, 7:]).all().all()                 # non-members untouched
    for t in range(4):
        assert sorted(a.iloc[t, :7]) == sorted(sc.iloc[t, :7])           # same scores, shuffled
    assert not a.equals(sc) and S.seed_for(2, 5) == 200_005


def test_timing_schedule_keeps_count_and_durations():
    mem = pd.DataFrame(True, index=IDX[:300], columns=list("abcde"))
    spot = pd.DataFrame(1.0, index=mem.index, columns=mem.columns)
    eps = [{"entry": 10, "exit": 30}, {"entry": 50, "exit": 52}, {"entry": 100, "exit": 160}]
    s1 = timing_schedule(eps, mem, spot, 0, 299, np.random.default_rng(7))
    s2 = timing_schedule(eps, mem, spot, 0, 299, np.random.default_rng(7))
    assert s1 == s2 and len(s1) == 3
    assert sorted(te - ti for _, ti, te in s1) == [2, 20, 60]


# ---- liquidation and buffer model (H-B) -------------------------------------------------------------------
def _carry_inputs(n=120, path=None, high=None, f=0.004):
    idx = IDX[:n]
    p = pd.DataFrame({"A": path if path is not None else np.full(n, 100.0)}, index=idx)
    h = pd.DataFrame({"A": high if high is not None else p["A"].to_numpy()}, index=idx)
    fund = pd.DataFrame({"A": f}, index=idx)
    one = pd.DataFrame(True, index=idx, columns=["A"])
    big = pd.DataFrame(1e10, index=idx, columns=["A"])
    sig = pd.DataFrame(0.03, index=idx, columns=["A"])
    return p, h, p.copy(), fund, one, big, big, sig


def test_liquidation_price_formulas():
    assert liq_price(100, 1.0, 1.0, 0.025, "protocol") == pytest.approx(197.5)
    assert liq_price(100, 1.0, 1.0, 0.025, "exact") == pytest.approx(200 / 1.025)
    assert liq_price(100, 0.5, 1.0, 0.025, "exact") < liq_price(100, 0.5, 1.0, 0.025, "protocol")
    assert CarryConfig().liq_formula == "exact" and liq_price(100, 1.0, 1.0, 0.025) == pytest.approx(200 / 1.025)


@pytest.mark.parametrize("lev, mm, expected", [
    (1.0, 0.025, 100 * 2.0 / 1.025),     # M/N = 1   -> 195.1220 (+95.1%)
    (2.0, 0.025, 100 * 1.5 / 1.025),     # M/N = 1/2 -> 146.3415 (+46.3%)
    (1.0, 0.05, 100 * 2.0 / 1.05),       # 190.4762
    (2.0, 0.05, 100 * 1.5 / 1.05),       # 142.8571
])
def test_hand_calculation_exact_liquidation_1x_2x(lev, mm, expected):
    """Amendment 1, by hand: margin equity at P_liq equals mm x notional at P_liq."""
    n = 0.5 if lev == 1.0 else 2 / 3                     # slot = 1, n = slot / (1 + 1/lev)
    M = n / lev
    pl = liq_price(100.0, M, n, mm, "exact")
    assert pl == pytest.approx(expected, rel=1e-12)
    assert M + n * (1 - pl / 100) == pytest.approx(mm * n * pl / 100, rel=1e-12)   # E = mm x N(P_liq)
    # and inside the simulator, zero costs, zero funding, flat price: the first traced P_liq is the same number
    args = _carry_inputs(10, f=0.0)
    tr = []
    carry_e(*args, start=IDX[0], cfg=CarryConfig(leverage=lev, mm=mm, max_positions=1, buffer=None),
            costs=CostModel(0, 0, 0, 0), schedule=[("A", 0, 9)], trace=tr)
    assert tr[0]["N0"] == pytest.approx(n) and tr[0]["M"] == pytest.approx(M)
    assert tr[0]["p_liq"] == pytest.approx(expected, rel=1e-12)


@pytest.mark.parametrize("lev", [1.0, 2.0])
def test_margin_M_includes_funding_and_costs(lev):
    """M = initial margin - entry costs charged to the margin leg + sum of funding received;
    P_liq is then recomputed every day from that M."""
    n_days = 40
    path = np.linspace(100, 112, n_days)                 # price drifts up: funding uses N0 x P/pe
    args = _carry_inputs(n_days, path, path.copy(), f=0.004)
    tr = []
    r, _ = carry_e(*args, start=IDX[0], cfg=CarryConfig(leverage=lev, max_positions=1, buffer=None),
                   costs=CostModel(), trace=tr, schedule=[("A", 0, n_days - 1)])
    n = 1 / (1 + 1 / lev)
    entry_cost = -r["costs"].iloc[0]
    assert entry_cost > 0
    M = n / lev - entry_cost / 2                         # half of the entry cost is charged to the margin leg
    for row in tr:
        assert row["funding_today"] == pytest.approx(n * path[row["t"]] / 100 * 0.004, rel=1e-12)
        M += row["funding_today"]
        assert row["M"] == pytest.approx(M, rel=1e-12)
        assert row["p_liq"] == pytest.approx(100 * (1 + M / n) / (1 + 0.025), rel=1e-12)
    assert r["funding"].sum() == pytest.approx(sum(x["funding_today"] for x in tr), rel=1e-12)


def test_margin_M_after_buffer_cut_is_rebased():
    """After a cut: M' = Me + phi*S - cut costs, N0' = (1 - phi) N, pe' = P; then M grows with funding again."""
    n_days = 80
    path = np.concatenate([np.full(20, 100.0), np.linspace(100, 148, 60)])
    args = _carry_inputs(n_days, path, path.copy(), f=0.0012)
    tr = []
    r, _ = carry_e(*args, start=IDX[0], cfg=CarryConfig(leverage=2.0, max_positions=1, buffer=(3, 6)),
                   costs=CostModel(), trace=tr)
    cut_days = list(np.where(r["topups"].to_numpy() > 0)[0])
    assert cut_days
    td = int(cut_days[0])
    by_t = {x["t"]: x for x in tr}
    before, after = by_t[td], by_t[td + 1]
    P = path[td]
    N = before["N0"] * P / before["pe"]
    Me = before["M"] + before["N0"] * (1 - P / before["pe"])
    entry_t = min(by_t) - 1
    n = 1 / 1.5
    S_ = (n + r["costs"].iloc[entry_t] / 2) * P / path[entry_t]          # spot leg, no earlier cut
    phi = 1 - after["N0"] / N
    cut_cost = -r["costs"].iloc[td]
    assert 0 < phi < 1 and after["pe"] == pytest.approx(P)
    assert phi == pytest.approx(buffer_cut(S_, Me, N, 0.025, 6 * 0.03, "exact"), rel=1e-9)
    assert after["M"] - after["funding_today"] == pytest.approx(Me + phi * S_ - cut_cost, rel=1e-9)
    # the restored distance under the exact formula (before costs) is 6 sigma
    M_nocost = Me + phi * S_
    assert (1 + M_nocost / after["N0"]) / 1.025 - 1 == pytest.approx(6 * 0.03, rel=1e-9)


def test_protocol_formula_still_reproducible_but_not_default():
    path = np.full(60, 100.0)
    high = path.copy()
    high[30] = 147.0                                    # between exact (146.34) and protocol (147.5) for 2x
    args = _carry_inputs(60, path, high, f=0.0)
    ex, _ = carry_e(*args, start=IDX[0], cfg=CarryConfig(leverage=2.0, max_positions=1), costs=CostModel(0, 0, 0, 0),
                    schedule=[("A", 0, 59)])
    pr, _ = carry_e(*args, start=IDX[0], cfg=CarryConfig(leverage=2.0, max_positions=1, liq_formula="protocol"),
                    costs=CostModel(0, 0, 0, 0), schedule=[("A", 0, 59)])
    assert ex["liquidations"].sum() == 1 and pr["liquidations"].sum() == 0


def test_one_x_survives_a_move_that_liquidates_two_x():
    n = 60
    path = np.full(n, 100.0)
    high = path.copy()
    high[30] = 160.0                                                     # +60% wick on day 30
    args = _carry_inputs(n, path, high)
    r1, _ = carry_e(*args, start=IDX[0], cfg=CarryConfig(leverage=1.0, max_positions=1), costs=CostModel())
    r2, _ = carry_e(*args, start=IDX[0], cfg=CarryConfig(leverage=2.0, max_positions=1), costs=CostModel())
    assert r1["liquidations"].sum() == 0 and r2["liquidations"].sum() == 1
    assert r2.loc[IDX[30], "liquidations"] == 1                          # triggered on the high


def test_unhedged_spot_day_after_liquidation():
    n = 60
    path = np.full(n, 100.0)
    high = path.copy()
    high[30] = 160.0
    path[31] = 80.0                                                      # spot falls the day after
    args = _carry_inputs(n, path, high)
    r, eps = carry_e(*args, start=IDX[0], cfg=CarryConfig(leverage=2.0, max_positions=1), costs=CostModel(0, 0, 0, 0))
    assert eps[0]["reason"] == "liquidated"
    assert r.loc[IDX[31], "ret"] < -0.05                                 # the unhedged spot loss is booked


def test_buffer_cuts_both_legs_and_restores_distance():
    S_, Me, N, mm, target = 0.33, 0.03, 0.33, 0.025, 0.18          # margin too thin for the target
    phi = buffer_cut(S_, Me, N, mm, target, "protocol")
    M2, N2 = Me + phi * S_, (1 - phi) * N
    assert 0 < phi < 1 and (M2 / N2 - mm) == pytest.approx(target)       # distance restored exactly
    phi = buffer_cut(S_, Me, N, mm, target)                               # default: exact (amendment 1)
    M2, N2 = Me + phi * S_, (1 - phi) * N
    assert 0 < phi < 1 and (1 + M2 / N2) / (1 + mm) - 1 == pytest.approx(target)
    n = 80
    path = np.concatenate([np.full(20, 100.0), np.linspace(100, 148, 60)])   # slow grind up, no wick
    args = _carry_inputs(n, path, path.copy(), f=0.0012)                     # funding just above the entry hurdle
    r, _ = carry_e(*args, start=IDX[0], cfg=CarryConfig(leverage=2.0, max_positions=1, buffer=(3, 6)), costs=CostModel())
    assert r["topups"].sum() >= 1 and r["liquidations"].sum() == 0
    assert np.nanmin(r["min_dist_sigma"].iloc[25:]) > 2.5


def test_funding_received_also_on_gap_days_and_reproducible():
    args = list(_carry_inputs(60, f=0.003))
    args[0] = args[0].copy()
    args[0].iloc[30:32] = np.nan                                          # perp candles missing 2 days
    a, _ = carry_e(*args, start=IDX[0], cfg=CarryConfig(max_positions=1), costs=CostModel())
    b, _ = carry_e(*args, start=IDX[0], cfg=CarryConfig(max_positions=1), costs=CostModel())
    pd.testing.assert_frame_equal(a, b)
    assert a.loc[IDX[30], "funding"] > 0 and a.loc[IDX[30], "stale"]


# ---- T7 reproduction: carry_v2 is untouched ---------------------------------------------------------------
def test_t7_reproduces_with_the_old_function():
    cache = Path(__file__).resolve().parents[1] / "runs" / "fase_d_panels.pkl"
    saved = Path(__file__).resolve().parents[1] / "runs" / "fase_d_returns_dev.csv"
    if not (cache.exists() and saved.exists()):
        pytest.skip("phase D panel cache not available")
    from crypto_ai.research.fase_d_study import load_panels, trial_returns
    r, _ = trial_returns("T7 cash-and-carry v2", load_panels())
    old = pd.read_csv(saved, index_col=0)["T7 cash-and-carry v2"]
    old.index = pd.to_datetime(old.index, utc=True)
    assert np.allclose(r.reindex(old.index).to_numpy(), old.to_numpy(), atol=1e-12, equal_nan=True)


def test_validation_is_locked_to_dev_survivors_and_runs_once(tmp_path, monkeypatch):
    import crypto_ai.research.fase_e_study as E
    monkeypatch.setattr(E, "LOG", tmp_path)
    monkeypatch.setattr(E, "FROZEN", tmp_path / "frozen.json")
    monkeypatch.setattr(E, "LEDGER", tmp_path / "ledger.json")
    (tmp_path / "fase_e_resultaten_dev.json").write_text(json.dumps({"trials": {"E1": {"passed": False}, "E4": {"passed": True}}}))
    (tmp_path / "frozen.json").write_text(json.dumps({"factors": {}}))
    with pytest.raises(PermissionError, match="rejected on development"):
        E.validation(["E1"])
    (tmp_path / "ledger.json").write_text(json.dumps({"E4": "2027-01-01T00:00:00+00:00"}))
    with pytest.raises(PermissionError, match="one test only"):
        E.validation(["E4"])


def test_protocol_hash_is_registered():
    import hashlib
    root = Path(__file__).resolve().parents[1]
    h = hashlib.sha256((root / "research_log" / "fase_e_protocol.md").read_bytes()).hexdigest()
    reg = [json.loads(l) for l in (root / "research_log" / "experiments.jsonl").read_text().splitlines() if l.strip()]
    assert any(e["run"] == "fase-e-protocol-final-20261129" and h in e["note"] for e in reg)


# ---- amendment 2: criterion 5 only on development ----------------------------------------------------------
def _eval(period, monkeypatch):
    import crypto_ai.research.fase_d_study as D
    import crypto_ai.research.fase_e_study as E
    a, b = (pd.Timestamp(x, tz="UTC") for x in E.PERIODS[period])
    idx = pd.date_range(a, b - pd.Timedelta(days=1), freq="D")
    rng = np.random.default_rng(1)
    sys_r = pd.Series(rng.normal(0.001, 0.02, len(idx)), index=idx)
    r = pd.Series(rng.normal(0.0005, 0.005, len(idx)), index=idx)
    monkeypatch.setattr(D, "regimes_daily", lambda: pd.Series("bull", index=idx))
    fac = {str(k): S.overlay_factors(sys_r, r, k) for k in (0.10, 0.25, 0.50)}
    diag = {"gross_return_sum": 1.0, "costs_sum": -0.1, "capped_share": 0.0, "liquidations": 0, "min_dist_sigma": 5}
    return E.evaluate("E1", r, diag, period, sys_r, fac, [1.0, 1.0, 1.0], 0.5, 0.1)


def test_criterion_5_rejects_on_development_only(monkeypatch):
    dev = _eval("development", monkeypatch)
    assert "5_null_dsr" in dev["criteria"] and dev["criteria"]["5_null_dsr"] is False and not dev["passed"]
    assert dev["dsr_role"] == "criterion"
    val = _eval("validation", monkeypatch)
    assert "5_null_dsr" not in val["criteria"]                     # no significance test on validation
    assert val["dsr_role"].startswith("informative only")
    assert set(val["criteria"]) == {"1_sharpe_min", "2_robust_cells", "3_regimes", "3b_calendar", "4_independent",
                                    "6_overlay_25", "7_executable_proxy"}


def test_amendment_hash_is_registered():
    import hashlib
    root = Path(__file__).resolve().parents[1]
    prot = (root / "research_log" / "fase_e_protocol.md").read_bytes()
    amd = (root / "research_log" / "fase_e_amendement_1.md").read_bytes()
    h, hc = hashlib.sha256(amd).hexdigest(), hashlib.sha256(prot + amd).hexdigest()
    reg = [json.loads(l) for l in (root / "research_log" / "experiments.jsonl").read_text().splitlines() if l.strip()]
    assert any(e["run"] == "fase-e-amendement-1-20261129" and h in e["note"] and hc in e["note"] for e in reg)
